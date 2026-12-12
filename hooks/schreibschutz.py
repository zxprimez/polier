#!/usr/bin/env python3
"""Polier-Schreibschutz: fragt nach, bevor Claude heikle Dateien mit Edit oder Write verändert.

PreToolUse-Hook für Edit, Write, MultiEdit und NotebookEdit. Fünf Regeln, alle fragen nur nach:
- Geheimnisse: .env und Schlüsseldateien
- Abnahme:     committete .polier/abnahme.yaml und umfang.txt, damit Kriterien und Umfang nicht still weicher werden
- Migration:   bereits committete Migrationsdateien, denn die laufen woanders vielleicht schon
- Umfang:      Dateien im Projekt, die nicht zu den Mustern in .polier/umfang.txt passen. Ohne die Datei ist die
               Regel aus. Sie hält Arbeit auf, die der Bauplan nicht vorsieht.
- Prüfungen:   eine Änderung, die einen Test überspringen lässt (skip, xfail, only) oder eine Prüfung der CI
               aufweicht (continue-on-error, || true). Der schnellste Weg zu Grün ist sonst, nicht zu prüfen.
               Weniger Assertions und neue noqa-Kommentare fragt die Regel bewusst nicht ab: In der eigenen
               Historie (11.448 Edits) waren das 40 Fälle und fast alle gewöhnliches Umbauen.

Schreibt Claude dieselben Dateien per Shell (echo > .env), greift dieser Hook nicht.
Nur Python-Standardbibliothek.
"""

import json
import os
import re
import sys
import time

from sprache import t
from tagebuch import ins_bautagebuch

SCHLUESSEL = re.compile(r"\.(key|p12|pfx|jks|keystore)$")
MIGRATION = re.compile(r"(^|/)(migrations?|migrate|db/migrate|alembic/versions)/[^/]+$", re.I)
TESTDATEI = re.compile(
    r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*\.py$|[._-](test|spec)\.[a-z]+$|_test\.(py|go)$", re.I
)
UEBERSPRINGT = re.compile(
    r"@pytest\.mark\.(skip|xfail)|@unittest\.skip|pytest\.skip\(|raise unittest\.SkipTest"
    r"|\b(it|test|describe)\.(skip|only)\b|\bx(it|describe)\s*\(|@Disabled\b|@Ignore\b|\bt\.Skip\("
)
PRUEFKONFIG = re.compile(
    r"(^|/)(\.github/workflows/[^/]+\.ya?ml|\.pre-commit-config\.ya?ml|lefthook\.ya?ml|\.husky/[^/]+)$", re.I
)
DARF_SCHEITERN = re.compile(r"continue-on-error:\s*true|\|\|\s*true\b|--no-verify\b")
MAX_DATEI = 512 * 1024
EINSTELLUNGEN = re.compile(r"(^|/)\.claude/settings(\.local)?\.json$", re.I)
SCHALTER = re.compile(r'"(POLIER_\w+)"\s*:\s*("[^"]*"|[^\s,}]+)')


# Die deutschen Namen stehen im Bautagebuch, die englischen nur in der Rückfrage
REGEL_EN = {
    "Geheimnisse": "secrets",
    "Abnahme": "acceptance",
    "Migration": "migration",
    "Umfang": "scope",
    "Prüfungen": "checks",
    "Schalter": "settings",
}


def pruefe(pfad):
    """Gibt (regel, grund) zurück, wenn das Schreiben nach pfad eine Rückfrage braucht."""
    name = pfad.replace("\\", "/")
    kurz = name.rsplit("/", 1)[-1].lower()
    # klein verglichen: Windows und macOS öffnen .polier/Abnahme.yaml als dieselbe Datei
    abnahme = name.lower().endswith((".polier/abnahme.yaml", ".polier/umfang.txt"))
    migration = MIGRATION.search(name)
    if not (abnahme or migration or kurz.startswith((".env", "id_", ".netrc", ".pypirc")) or SCHLUESSEL.search(kurz)):
        return None  # der Normalfall: sofort fertig, ohne die Schranken oder git zu laden
    from schranke_geheimnisse import heikle_datei

    art = heikle_datei(name)
    if art:
        return "Geheimnisse", t(
            f"{os.path.basename(name)} ist eine {art} und enthält meist Zugangsdaten",
            f"{os.path.basename(name)} is a {art} and usually holds credentials",
        )
    if not (abnahme or migration) or not os.path.isfile(pfad):
        return None
    from befehl import versioniert_und_unveraendert

    if abnahme:  # git vergleicht genau: die Datei unter ihrem echten, kleingeschriebenen Namen nachschlagen
        kopf, datei = os.path.split(pfad)
        pfad = os.path.join(os.path.dirname(kopf), ".polier", datei.lower())
    if not versioniert_und_unveraendert(pfad):
        return None
    if abnahme:
        if name.lower().endswith("umfang.txt"):
            return "Abnahme", t("der committete Umfang würde geändert", "the committed scope would be changed")
        return "Abnahme", t(
            "die committeten Abnahmekriterien würden geändert", "the committed acceptance criteria would be changed"
        )
    return "Migration", t(
        "eine bereits committete Migration würde geändert; üblich ist eine neue Migration",
        "an already committed migration would be changed; the usual way is a new migration",
    )


def umfangsmuster(projekt):
    """Die Muster aus .polier/umfang.txt, leer ohne die Datei."""
    try:
        with open(os.path.join(projekt, ".polier", "umfang.txt"), encoding="utf-8") as f:
            zeilen = [z.strip() for z in f]
    except OSError:
        return []
    # ./src und /README.md meinen wie in .gitignore den Pfad ab dem Projektordner
    return [re.sub(r"^\.?/", "", z) for z in zeilen if z and not z.startswith("#")]


def ausserhalb_umfang(pfad, projekt):
    """Gibt (regel, grund) zurück, wenn pfad im Projekt liegt, aber zu keinem Muster aus .polier/umfang.txt passt.

    Muster wie in .gitignore, eines je Zeile: src/**, tests/, *.md, README.md. Dateien außerhalb des Projekts und
    alles unter .polier/ sind nicht Sache dieser Regel.
    """
    muster = umfangsmuster(projekt)
    try:
        rel = os.path.relpath(pfad, projekt).replace("\\", "/")
    except ValueError:
        return None  # die Datei liegt auf einem anderen Laufwerk
    if not muster or rel.startswith(("../", ".polier/")):
        return None
    from fnmatch import fnmatch

    for m in muster:
        m = m.rstrip("/")
        if fnmatch(rel, m) or fnmatch(rel, m + "/*") or fnmatch(rel.rsplit("/", 1)[-1], m):
            return None
    return "Umfang", t(
        f"{rel} passt zu keinem Muster in .polier/umfang.txt, der Bauplan sieht dort keine Änderung vor",
        f"{rel} matches no pattern in .polier/umfang.txt, the plan does not provide for a change there",
    )


def _alt_und_neu(pfad, eingabe):
    """Alter und neuer Text der Änderung: bei Write die ganze Datei, sonst nur die ersetzten Stellen."""
    if isinstance(eingabe.get("content"), str):
        try:
            with open(pfad, encoding="utf-8", errors="replace") as f:
                alt = f.read(MAX_DATEI)
        except OSError:
            alt = ""  # die Datei ist neu
        return alt, eingabe["content"]
    paare = eingabe["edits"] if isinstance(eingabe.get("edits"), list) else [eingabe]
    paare = [p for p in paare if isinstance(p, dict)]
    return tuple("\n".join(str(p.get(feld) or "") for p in paare) for feld in ("old_string", "new_string"))


def weniger_pruefung(pfad, eingabe):
    """Gibt (regel, grund) zurück, wenn die Änderung einen Test überspringt oder eine Prüfung der CI aufweicht."""
    name = pfad.replace("\\", "/")
    muster = UEBERSPRINGT if TESTDATEI.search(name) else DARF_SCHEITERN if PRUEFKONFIG.search(name) else None
    if muster is None:
        return None  # der Normalfall: weder Test noch Prüfkonfiguration
    alt, neu = _alt_und_neu(pfad, eingabe)
    if len(muster.findall(neu)) <= len(muster.findall(alt)):
        return None
    if muster is UEBERSPRINGT:
        return "Prüfungen", t(
            "die Änderung lässt einen Test überspringen (skip, xfail oder only). Ist der Test falsch, gehört "
            "er berichtigt; ist der Code falsch, der Code",
            "the change makes a test skip (skip, xfail or only). If the test is wrong, fix the test; if the "
            "code is wrong, fix the code",
        )
    return "Prüfungen", t(
        "die Änderung lässt eine Prüfung fehlschlagen, ohne dass es auffällt (continue-on-error, || true oder "
        "--no-verify)",
        "the change lets a check fail without anyone noticing (continue-on-error, || true or --no-verify)",
    )


def polier_schalter(pfad, eingabe):
    """Gibt (regel, grund) zurück, wenn die Änderung Polier-Schalter in den Einstellungen von Claude Code umstellt.

    Die Einrichtung trägt lockernde Schalter nur im Terminal ein. Ohne diese Regel könnte Claude dieselbe Zeile
    einfach selbst in die settings.json des Projekts schreiben, und in der nächsten Sitzung wäre Polier still.
    shortcut: gilt für Edit und Write, nicht für die Shell und nicht für CLAUDE_CONFIG_DIR an anderem Ort.
    """
    if not EINSTELLUNGEN.search(pfad.replace("\\", "/")):
        return None  # der Normalfall
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            alt = f.read(MAX_DATEI)
    except OSError:
        alt = ""  # die Datei ist neu
    if isinstance(eingabe.get("content"), str):
        neu = eingabe["content"]
    else:  # die Ersetzungen auf die ganze Datei anwenden: Ein Edit kann auch nur den Wert tauschen
        neu = alt
        for paar in eingabe["edits"] if isinstance(eingabe.get("edits"), list) else [eingabe]:
            if isinstance(paar, dict) and paar.get("old_string"):
                wie_oft = -1 if paar.get("replace_all") else 1
                neu = neu.replace(str(paar["old_string"]), str(paar.get("new_string") or ""), wie_oft)
    anders = sorted({name for name, _ in set(SCHALTER.findall(alt)) ^ set(SCHALTER.findall(neu))})
    if not anders:
        return None
    return "Schalter", t(
        f"die Änderung stellt Polier-Schalter um ({', '.join(anders)}). Das entscheidest du: bestätigen, "
        "oder mit /polier:einrichtung eintragen",
        f"the change alters Polier settings ({', '.join(anders)}). That is your decision: confirm, "
        "or enter them with /polier:einrichtung",
    )


def main():
    try:
        daten = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        eingabe = daten.get("tool_input") or {}
        pfad = eingabe.get("file_path") or eingabe.get("notebook_path")
    except (ValueError, AttributeError):
        print(
            t(
                "Polier: Hook-Eingabe unlesbar, Schreiben wird angehalten.",
                "Polier: hook input unreadable, write halted.",
            ),
            file=sys.stderr,
        )
        sys.exit(2)
    if not isinstance(pfad, str) or not pfad:
        sys.exit(0)
    cwd = daten.get("cwd") or os.getcwd()
    ziel = os.path.normpath(os.path.join(cwd, pfad))
    befund = pruefe(ziel) or ausserhalb_umfang(ziel, os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
    befund = befund or weniger_pruefung(ziel, eingabe) or polier_schalter(ziel, eingabe)
    if not befund:
        sys.exit(0)
    modus = os.environ.get("POLIER_MODUS", "scharf").lower()
    regel, grund = befund
    ins_bautagebuch(
        {
            "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "schranke": f"Schreibschutz {regel}",
            "urteil": "ask",
            "modus": modus,
            "datei": pfad,
            "grund": grund,
        },
        cwd,
        daten,
    )
    if modus == "schatten":
        sys.exit(0)
    antwort = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": t(
                f"Polier-Schreibschutz {regel}: {grund}.", f"Polier write guard {REGEL_EN.get(regel, regel)}: {grund}."
            ),
        }
    }
    print(json.dumps(antwort))  # ASCII-JSON, egal welche Konsole
    sys.exit(0)


if __name__ == "__main__":
    main()
