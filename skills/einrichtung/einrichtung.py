#!/usr/bin/env python3
"""Polier-Einrichtung: zeigt die Schalter und trägt sie in die settings.json ein, mit Vorschau und Sicherung.

Ohne Angabe zeigt das Skript jeden Schalter mit dem Wert in der Datei und dem Wert, der gerade wirkt.
Mit NAME=wert zeigt es, was sich ändern würde, und schreibt nichts. Erst mit --schreiben legt es eine Sicherung
neben die Datei und trägt den Schalter unter "env" ein. NAME= entfernt ihn. Alles andere in der Datei bleibt.
Ein Schalter, der eine Prüfung lockert oder abschaltet, wird nur in einem Terminal nach einer Rückfrage
geschrieben: So kann ihn nur ein Mensch setzen, nicht das Modell über seine Shell.

Aufruf: python einrichtung.py [NAME=wert ...] [--schreiben] [--datei ~/.claude/settings.json]
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))

from sprache import t  # noqa: E402

ZAHL, TEXT = "zahl", "text"
# (Name, Standard, erlaubte Werte, lockernde Werte, deutsch, english). Der Test hält die Liste mit den Hooks gleich.
# Lockernd: bei Zahlen 0 und alles über dem Standard, bei Text jeder Wert, sonst die genannten Werte.
SCHALTER = [
    (
        "POLIER_MODUS",
        "scharf",
        ("scharf", "fragen", "schatten"),
        ("fragen", "schatten"),
        "fragen: fragt, statt zu sperren. schatten: lässt alles durch und schreibt nur ins Bautagebuch",
        "fragen: asks instead of blocking. schatten: lets everything pass and only writes to the log",
    ),
    (
        "POLIER_VERTRAUTE_HOSTS",
        "",
        TEXT,
        (),
        "Komma-Liste eigener Rechner, für die ssh, scp und rsync ohne Rückfrage laufen",
        "comma list of own machines for which ssh, scp and rsync run without a question",
    ),
    (
        "POLIER_FREIGEGEBEN",
        "",
        TEXT,
        (),
        "Komma-Liste von Deploy-Befehlen ohne Rückfrage, je Programm und Unterbefehl, z. B. gh release create",
        "comma list of deploy commands without a question, program plus subcommand, e.g. gh release create",
    ),
    (
        "POLIER_BELEGE",
        "melden",
        ("melden", "sperren", "aus"),
        ("aus",),
        "Aussagen ohne Beleg: melden, sperren (Claude muss nachliefern) oder aus",
        "claims without evidence: melden (report), sperren (Claude must follow up) or aus (off)",
    ),
    (
        "POLIER_GUTACHTER_AB",
        "150",
        ZAHL,
        (),
        "ab wie vielen geänderten Zeilen der Gutachter prüft, 0 schaltet ihn ab",
        "from how many changed lines the reviewer checks, 0 switches it off",
    ),
    (
        "POLIER_AGENTEN_MAX",
        "10",
        ZAHL,
        (),
        "nach wie vielen Subagenten je Sitzung Polier nachfragt, 0 schaltet das Budget ab",
        "after how many subagents per session Polier asks, 0 switches the budget off",
    ),
    (
        "POLIER_KONTEXT_AB",
        "300000",
        ZAHL,
        None,  # ein Hinweis an die Person, keine Prüfung
        "ab wie vielen Tokens im Kontext Polier am Ende eines Zugs zum Neuanfang rät, 0 schaltet den Hinweis ab",
        "from how many tokens of context Polier suggests a fresh start at the end of a turn, 0 switches it off",
    ),
    (
        "POLIER_STAND",
        "an",
        ("aus",),
        (),
        "aus: kein Stand aus Notizen beim Sitzungsstart",
        "aus: no project status from notes at session start",
    ),
    (
        "POLIER_LAGEPLAN",
        "an",
        ("aus",),
        (),
        "aus: kein Lageplan, auch keiner zum Auftrag",
        "aus: no code map, including the one for the task",
    ),
    (
        "POLIER_SUBAGENTEN",
        "an",
        ("aus",),
        (),
        "aus: Subagenten bekommen beim Start nichts von Polier mit",
        "aus: subagents get nothing from Polier at their start",
    ),
    (
        "POLIER_SUBAGENTEN_MODELL",
        "",
        ("haiku", "sonnet", "opus"),
        (),
        "Subagenten ohne Modellangabe starten auf diesem Modell, wenn die Sitzung teurer läuft",
        "subagents without a model start on this model when the session runs on a costlier one",
    ),
    (
        "POLIER_HANDWERKER",
        "aus",
        ("an",),
        (),
        "an: Subagenten ohne eigene Rolle starten als Handwerker, mit fester Werkzeugliste und weniger Kontext",
        "an: subagents without a role start as the builder, with a fixed tool list and less context",
    ),
    (
        "POLIER_SPRACHE",
        "",
        ("de", "en"),
        (),
        "Sprache der Meldungen, sonst die Sprache des Systems",
        "language of the messages, otherwise the system language",
    ),
]
NAMEN = {eintrag[0]: eintrag for eintrag in SCHALTER}


class Unlesbar(Exception):
    pass


def standarddatei():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


def lies(datei):
    """(Inhalt als dict, Text der Datei). Eine fehlende Datei ist leer, eine kaputte wird nicht angefasst."""
    try:
        text = datei.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, ""
    except OSError as fehler:
        raise Unlesbar(str(fehler)) from fehler
    try:
        daten = json.loads(text) if text.strip() else {}
    except ValueError as fehler:
        raise Unlesbar(t(f"kein gültiges JSON ({fehler})", f"not valid JSON ({fehler})")) from fehler
    if not isinstance(daten, dict) or not isinstance(daten.get("env", {}), dict):
        raise Unlesbar(t('"env" ist kein Objekt', '"env" is not an object'))
    return daten, text


def geprueft(angabe):
    """NAME=wert -> (Name, Wert) mit bereinigtem Wert, sonst ValueError mit einer Meldung für die Person."""
    name, trenner, wert = angabe.partition("=")
    name, wert = name.strip().upper(), wert.strip()
    if not trenner or name not in NAMEN:
        raise ValueError(
            t(f"Unbekannt: {angabe}. Erwartet wird NAME=wert mit ", f"Unknown: {angabe}. Expected NAME=value with ")
            + ", ".join(NAMEN)
        )
    erlaubt = NAMEN[name][2]
    if not wert:
        return name, ""
    if erlaubt == ZAHL:
        if not wert.isdigit():
            raise ValueError(t(f"{name} braucht eine Zahl, nicht {wert}", f"{name} needs a number, not {wert}"))
    elif erlaubt != TEXT:
        wert = wert.lower()
        if wert not in erlaubt:
            raise ValueError(
                t(
                    f"{name} kennt {' | '.join(erlaubt)}, nicht {wert}",
                    f"{name} takes {' | '.join(erlaubt)}, not {wert}",
                )
            )
    return name, wert


def lockert(name, wert):
    """Ob dieser Wert eine Prüfung lockert oder abschaltet. Entfernen stellt den Standard wieder her und lockert nie."""
    _, standard, erlaubt, lockernd, _, _ = NAMEN[name]
    if not wert or lockernd is None:
        return False
    if erlaubt == ZAHL:
        return int(wert) == 0 or int(wert) > int(standard)
    return erlaubt == TEXT or wert in lockernd


def neu_gefasst(daten, text, aenderungen):
    """Der neue Inhalt als dict und als Text. Nur POLIER-Schalter unter "env" ändern sich."""
    env = {k: v for k, v in (daten.get("env") or {}).items() if aenderungen.get(k, "x")}
    env = {**{k: v for k, v in aenderungen.items() if v}, **{k: v for k, v in env.items() if k not in aenderungen}}
    neu = (
        {"env": env, **{k: v for k, v in daten.items() if k != "env"}} if "env" not in daten else {**daten, "env": env}
    )
    if not env:
        neu.pop("env")
    einzug = re.search(r"^([ \t]+)\"", text, re.MULTILINE)
    einzug = einzug.group(1) if einzug else "  "
    return neu, json.dumps(neu, indent=einzug, ensure_ascii=False) + "\n"


def uebersicht(datei, daten):
    env = daten.get("env") or {}
    leer = "–"
    zeilen = [
        t(f"Polier-Schalter in {datei}", f"Polier settings in {datei}"),
        t(
            "Was in der Datei steht, wirkt ab der nächsten Sitzung. * = lockert eine Prüfung.",
            "What is in the file takes effect from the next session. * = loosens a check.",
        ),
        "",
        f"  {t('Schalter', 'Setting'):26} {t('in Datei', 'in file'):14} {t('wirkt jetzt', 'active now'):14} "
        f"{t('Standard', 'default')}",
    ]
    for name, standard, erlaubt, _, de, en in SCHALTER:
        in_datei, wirkt = str(env.get(name, "")), os.environ.get(name, "")
        marke = "*" if lockert(name, in_datei) else " "
        zeilen.append(f"{marke} {name:26} {in_datei or leer:14} {wirkt or leer:14} {standard or leer}")
        werte = "" if erlaubt in (ZAHL, TEXT) else f"[{' | '.join(erlaubt)}] "
        zeilen.append(f"      {werte}{t(de, en)}")
    zeilen += [
        "",
        t(
            "Ändern: /polier:einrichtung NAME=wert zeigt die Vorschau. NAME= entfernt einen Schalter.",
            "Change: /polier:einrichtung NAME=value shows the preview. NAME= removes a setting.",
        ),
    ]
    return "\n".join(zeilen)


def schreibe(datei, text, neuer_text):
    """Sicherung neben die Datei, dann den neuen Text über eine Zwischendatei. Gibt den Pfad der Sicherung zurück."""
    sicherung = None
    datei.parent.mkdir(parents=True, exist_ok=True)
    if text:
        sicherung = datei.with_name(f"{datei.name}.{time.strftime('%Y%m%d-%H%M%S')}.polier.bak")
        shutil.copy2(datei, sicherung)
    zwischen = datei.with_name(datei.name + ".polier.tmp")
    zwischen.write_text(neuer_text, encoding="utf-8", newline="\n")
    os.replace(zwischen, datei)
    return sicherung


def main(argumente=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("angaben", nargs="*", metavar="NAME=wert")
    parser.add_argument("--schreiben", action="store_true")
    parser.add_argument("--datei", type=Path, default=None)
    args = parser.parse_args(argumente)
    sys.stdout.reconfigure(encoding="utf-8")
    datei = (args.datei or standarddatei()).expanduser()
    try:
        daten, text = lies(datei)
        aenderungen = dict(geprueft(angabe) for angabe in args.angaben)
    except (Unlesbar, ValueError) as fehler:
        print(t(f"Nichts geändert. {datei}: {fehler}", f"Nothing changed. {datei}: {fehler}"))
        return 1
    if not aenderungen:
        print(uebersicht(datei, daten))
        return 0

    env = daten.get("env") or {}
    aenderungen = {name: wert for name, wert in aenderungen.items() if str(env.get(name, "")) != wert}
    if not aenderungen:
        print(t("Nichts zu ändern: Das steht schon so in der Datei.", "Nothing to change: the file already says so."))
        return 0
    leer = t("(nicht gesetzt)", "(not set)")
    print(t(f"Änderung an {datei}:", f"Change to {datei}:"))
    for name, wert in aenderungen.items():
        marke = t("  * lockert eine Prüfung", "  * loosens a check") if lockert(name, wert) else ""
        print(f"  {name}: {env.get(name) or leer} -> {wert or leer}{marke}")
    neu, neuer_text = neu_gefasst(daten, text, aenderungen)
    ohne = lambda d: {**d, "env": {k: v for k, v in (d.get("env") or {}).items() if k not in NAMEN}}  # noqa: E731
    assert ohne(neu) == ohne(daten), "nur POLIER-Schalter dürfen sich ändern"
    print(t("Alles andere in der Datei bleibt, wie es ist.", "Everything else in the file stays as it is."))

    angaben = " ".join(f'"{name}={wert}"' for name, wert in aenderungen.items())
    wohin = f' --datei "{datei}"' if args.datei else ""
    befehl = f'python "{Path(__file__).resolve()}" {angaben} --schreiben{wohin}'
    if not args.schreiben:
        print(
            t(
                "Vorschau, nichts geschrieben. Eintragen mit --schreiben.",
                "Preview, nothing written. Apply with --schreiben.",
            )
        )
        return 0
    if any(lockert(name, wert) for name, wert in aenderungen.items()):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print(
                t(
                    "Nicht geschrieben: Ein Schalter, der eine Prüfung lockert, wird nur in einem Terminal "
                    "nach Rückfrage eingetragen. Führ das selbst im Terminal aus:",
                    "Not written: a setting that loosens a check is only applied in a terminal after a "
                    "confirmation. Run this yourself in a terminal:",
                )
            )
            print(f"  {befehl}")
            return 2
        if input(
            t("Das lockert eine Prüfung. Eintragen? (j/n) ", "This loosens a check. Apply? (y/n) ")
        ).lower() not in (
            "j",
            "ja",
            "y",
            "yes",
        ):
            print(t("Nichts geschrieben.", "Nothing written."))
            return 2
    sicherung = schreibe(datei, text, neuer_text)
    if sicherung:
        print(t(f"Sicherung: {sicherung}", f"Backup: {sicherung}"))
    print(t("Eingetragen. Wirkt ab der nächsten Sitzung.", "Applied. Takes effect from the next session."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
