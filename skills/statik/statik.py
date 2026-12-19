#!/usr/bin/env python3
"""Polier structural check: mechanical check of .polier/grundriss.md and .polier/abnahme.yaml.

Finds what can be checked without understanding: missing sections, leftover placeholders, roles without
permissions, flows without steps, unreadable or always green criteria and commands that do not exist.
What needs understanding (contradictions, rules without a matching test) is checked by the skill itself.
A plan with a section "Ist" or "Current" is a change to existing code: it needs different sections,
and the files it names there must exist in the project.
Usage: python statik.py [project folder]. Exit code 1 if there are findings.
"""

import re
import shlex
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))

from abnahme_stop import Unlesbar, lies_kriterien  # noqa: E402
from sprache import t  # noqa: E402

# the German and the English name of each section
PFLICHT = (("Ziel", "Goal"), ("Rollen", "Roles"), ("Abläufe", "Flows"), ("Regeln", "Rules"), ("Abnahme", "Acceptance"))
PFLICHT_AENDERUNG = (
    ("Ziel", "Goal"),
    ("Ist", "Current"),
    ("Soll", "Target"),
    ("Bleibt unverändert", "Stays unchanged"),
    ("Abnahme", "Acceptance"),
)
IST = ("Ist", "Current")
ZEILENNUMMER = re.compile(r":\d+(-\d+)?$")
DATEIENDUNG = re.compile(r"\.[A-Za-z0-9]{1,5}$")
IMMER_GRUEN = re.compile(r"^\s*(true|:|exit\s+0|echo\b.*|rem\b.*)\s*$", re.I)
SHELL_EINGEBAUT = {"cd", "set", "export", "call", "if", "for"}


def _abschnitte(text):
    """{heading: content} of all ## sections."""
    teile = re.split(r"^## +(.+?)\s*$", text, flags=re.M)
    return {teile[i].strip(): teile[i + 1] for i in range(1, len(teile) - 1, 2)}


def _hole(abschnitte, namen):
    """Content of the section under one of its names, otherwise None."""
    return next((abschnitte[n] for n in namen if n in abschnitte), None)


def _tabellenzeilen(inhalt):
    zeilen = [z for z in inhalt.splitlines() if z.strip().startswith("|")]
    return [[zelle.strip() for zelle in z.strip().strip("|").split("|")] for z in zeilen[2:]]


def _genannte_pfade(inhalt):
    """Everything in backticks that looks like a path, without an appended line number."""
    pfade = []
    for angabe in re.findall(r"`([^`\n]+)`", inhalt):
        pfad = ZEILENNUMMER.sub("", angabe.strip())
        if re.search(r"[\s{*]", pfad) or pfad.startswith("-"):
            continue
        if "/" in pfad or DATEIENDUNG.search(pfad):
            pfade.append(pfad)
    return pfade


def _pruefe_genannte_dateien(ist, projekt):
    pfade = _genannte_pfade(ist)
    if not pfade:
        return [
            t(
                "Grundriss: 'Ist' nennt keine Datei. Nenn, wo der Code liegt",
                "Plan: 'Current' names no file. Say where the code is",
            )
        ]
    return [
        t(
            f"Grundriss: `{pfad}` aus 'Ist' gibt es im Projekt nicht",
            f"Plan: `{pfad}` from 'Current' does not exist in the project",
        )
        for pfad in dict.fromkeys(pfade)
        if not (projekt / pfad).exists()
    ]


def pruefe_grundriss(text, projekt=None):
    befunde = []
    abschnitte = _abschnitte(text)
    ist = _hole(abschnitte, IST)
    for de, en in PFLICHT if ist is None else PFLICHT_AENDERUNG:
        if _hole(abschnitte, (de, en)) is None:
            befunde.append(t(f"Grundriss: Abschnitt '{de}' fehlt", f"Plan: section '{en}' is missing"))
    for platzhalter in sorted(set(re.findall(r"\{[^{}\n]{2,60}\}", text)))[:10]:
        befunde.append(
            t(
                f"Grundriss: Platzhalter {platzhalter} ist noch nicht ausgefüllt",
                f"Plan: placeholder {platzhalter} is not filled in yet",
            )
        )
    for zeile in _tabellenzeilen(_hole(abschnitte, ("Rollen", "Roles")) or ""):
        if len(zeile) >= 3 and zeile[0] and not zeile[2]:
            befunde.append(
                t(f"Grundriss: Rolle '{zeile[0]}' hat keine Rechte", f"Plan: role '{zeile[0]}' has no permissions")
            )
    ablaeufe = _hole(abschnitte, ("Abläufe", "Flows")) or ""
    for titel, inhalt in re.findall(r"^### +(.+?)\s*$(.*?)(?=^### |\Z)", ablaeufe, re.M | re.S):
        if not re.search(r"^\s*\d+\.", inhalt, re.M):
            befunde.append(
                t(
                    f"Grundriss: Ablauf '{titel}' hat keine nummerierten Schritte",
                    f"Plan: flow '{titel}' has no numbered steps",
                )
            )
        if "Fehler" not in inhalt and "Error" not in inhalt:
            befunde.append(
                t(f"Grundriss: Ablauf '{titel}' nennt keinen Fehlerfall", f"Plan: flow '{titel}' names no error case")
            )
    regeln_text = _hole(abschnitte, ("Regeln", "Rules"))
    regeln = [z for z in (regeln_text or "").splitlines() if z.strip().startswith(("- ", "* "))]
    if regeln_text is not None and not regeln:
        befunde.append(t("Grundriss: Unter 'Regeln' steht keine Regel", "Plan: there is no rule under 'Rules'"))
    unveraendert = _hole(abschnitte, ("Bleibt unverändert", "Stays unchanged"))
    if unveraendert is not None and not re.search(r"^\s*[-*] ", unveraendert, re.M):
        befunde.append(
            t(
                "Grundriss: Unter 'Bleibt unverändert' steht nichts",
                "Plan: nothing is listed under 'Stays unchanged'",
            )
        )
    if ist is not None and projekt is not None:
        befunde += _pruefe_genannte_dateien(ist, projekt)
    return befunde


def pruefe_abnahme(text, projekt):
    try:
        kriterien = lies_kriterien(text)
    except Unlesbar as fehler:
        return [t(f"Abnahme: {fehler}", f"Acceptance: {fehler}")]
    if not kriterien:
        return [
            t(
                "Abnahme: keine Kriterien, die Abnahme wäre immer grün",
                "Acceptance: no criteria, the check would always be green",
            )
        ]
    befunde = []
    for k in kriterien:
        befehl = k["befehl"]
        if IMMER_GRUEN.match(befehl):
            befunde.append(
                t(
                    f"Abnahme: '{k['name']}' ist immer grün ({befehl})",
                    f"Acceptance: '{k['name']}' is always green ({befehl})",
                )
            )
            continue
        try:
            programm = shlex.split(befehl)[0]
        except (ValueError, IndexError):
            befunde.append(
                t(
                    f"Abnahme: Befehl von '{k['name']}' ist nicht lesbar",
                    f"Acceptance: command of '{k['name']}' is not readable",
                )
            )
            continue
        if programm not in SHELL_EINGEBAUT and not shutil.which(programm) and not (projekt / programm).exists():
            befunde.append(
                t(
                    f"Abnahme: Programm '{programm}' aus '{k['name']}' gibt es hier nicht",
                    f"Acceptance: program '{programm}' from '{k['name']}' does not exist here",
                )
            )
    return befunde


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles otherwise use cp1252 and garble umlauts
    projekt = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    befunde = []
    for name, pruefung in (("grundriss.md", pruefe_grundriss), ("abnahme.yaml", pruefe_abnahme)):
        pfad = projekt / ".polier" / name
        if not pfad.exists():
            befunde.append(t(f".polier/{name} fehlt", f".polier/{name} is missing"))
            continue
        text = pfad.read_text(encoding="utf-8")
        befunde += pruefung(text, projekt)
    for befund in befunde:
        print(f"- {befund}")
    print(
        t(f"{len(befunde)} Befunde", f"{len(befunde)} findings")
        if befunde
        else t("Keine mechanischen Befunde", "No mechanical findings")
    )
    sys.exit(1 if befunde else 0)


if __name__ == "__main__":
    main()
