#!/usr/bin/env python3
"""Polier write guard: asks before Claude changes sensitive files with Edit or Write.

PreToolUse hook for Edit, Write, MultiEdit and NotebookEdit. These rules only ask, they never block:
- Geheimnisse (secrets):  .env and key files
- Abnahme (acceptance):   committed .polier/abnahme.yaml and umfang.txt, so that criteria and scope are not
                          quietly weakened
- Migration:              migration files that are already committed, because they may already have run elsewhere
- Umfang (scope):         files in the project that match no pattern in .polier/umfang.txt. Without that file the
                          rule is off. It stops work that the plan does not include.
- Prüfungen (checks):     a change that skips a test (skip, xfail, only) or weakens a CI check
                          (continue-on-error, || true). Otherwise the fastest way to green is not to check.
                          The rule deliberately does not ask about fewer assertions and new noqa comments: in the
                          author's own history (11,448 edits) that was 40 cases, almost all ordinary refactoring.
- Schalter (settings):    a change to Polier settings in a Claude Code settings.json

If Claude writes the same files through the shell (echo > .env), this hook does not apply.
Python standard library only.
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


# The German names go into the Polier log, the English ones only into the question
REGEL_EN = {
    "Geheimnisse": "secrets",
    "Abnahme": "acceptance",
    "Migration": "migration",
    "Umfang": "scope",
    "Prüfungen": "checks",
    "Schalter": "settings",
}


def pruefe(pfad):
    """Returns (regel, grund) if writing to pfad needs a question."""
    name = pfad.replace("\\", "/")
    kurz = name.rsplit("/", 1)[-1].lower()
    # compared in lower case: Windows and macOS open .polier/Abnahme.yaml as the same file
    abnahme = name.lower().endswith((".polier/abnahme.yaml", ".polier/umfang.txt"))
    migration = MIGRATION.search(name)
    if not (abnahme or migration or kurz.startswith((".env", "id_", ".netrc", ".pypirc")) or SCHLUESSEL.search(kurz)):
        return None  # the normal case: done at once, without loading the gates or git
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

    if abnahme:  # git compares exactly: look the file up under its real, lower-case name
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
    """The patterns from .polier/umfang.txt, empty without the file."""
    try:
        with open(os.path.join(projekt, ".polier", "umfang.txt"), encoding="utf-8") as f:
            zeilen = [z.strip() for z in f]
    except OSError:
        return []
    # as in .gitignore, ./src and /README.md mean the path from the project folder
    return [re.sub(r"^\.?/", "", z) for z in zeilen if z and not z.startswith("#")]


def ausserhalb_umfang(pfad, projekt):
    """Returns (regel, grund) if pfad is in the project but matches no pattern from .polier/umfang.txt.

    Patterns as in .gitignore, one per line: src/**, tests/, *.md, README.md. Files outside the project and
    everything under .polier/ are not covered by this rule.
    """
    muster = umfangsmuster(projekt)
    try:
        rel = os.path.relpath(pfad, projekt).replace("\\", "/")
    except ValueError:
        return None  # the file is on another drive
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
    """Old and new text of the change: the whole file for Write, otherwise only the replaced parts."""
    if isinstance(eingabe.get("content"), str):
        try:
            with open(pfad, encoding="utf-8", errors="replace") as f:
                alt = f.read(MAX_DATEI)
        except OSError:
            alt = ""  # the file is new
        return alt, eingabe["content"]
    paare = eingabe["edits"] if isinstance(eingabe.get("edits"), list) else [eingabe]
    paare = [p for p in paare if isinstance(p, dict)]
    return tuple("\n".join(str(p.get(feld) or "") for p in paare) for feld in ("old_string", "new_string"))


def weniger_pruefung(pfad, eingabe):
    """Returns (regel, grund) if the change skips a test or weakens a CI check."""
    name = pfad.replace("\\", "/")
    muster = UEBERSPRINGT if TESTDATEI.search(name) else DARF_SCHEITERN if PRUEFKONFIG.search(name) else None
    if muster is None:
        return None  # the normal case: neither a test nor a check configuration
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
    """Returns (regel, grund) if the change alters Polier settings in the Claude Code settings.

    The setup writes loosening settings only in a terminal. Without this rule Claude could simply write the same
    line into the project's settings.json itself, and Polier would be silent in the next session.
    shortcut: covers Edit and Write, not the shell and not a CLAUDE_CONFIG_DIR in another place.
    """
    if not EINSTELLUNGEN.search(pfad.replace("\\", "/")):
        return None  # the normal case
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            alt = f.read(MAX_DATEI)
    except OSError:
        alt = ""  # the file is new
    if isinstance(eingabe.get("content"), str):
        neu = eingabe["content"]
    else:  # apply the replacements to the whole file: an edit may change only the value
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
    print(json.dumps(antwort))  # ASCII JSON, whatever the console
    sys.exit(0)


if __name__ == "__main__":
    main()
