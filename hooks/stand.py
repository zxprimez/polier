#!/usr/bin/env python3
"""Polier project status: collects from existing notes where the project stands and what comes next.

The session start passes the result to Claude, so that not every session and every compaction begins with reading
whole note files. Fixed rules, no model, no network. Claude Code already provides the Git status itself, so it is
not repeated here.

Selection: Markdown and text files in the project folder and in docs/, notes/, notizen/ and .polier/, plus the paths
from .polier/notizen.txt (one file or folder per line, also outside the project, such as a project note in
Obsidian). Points are given for sections whose heading starts with "Stand", "Nächste Schritte", "Offene …" or
similar, for open checkboxes, for a matching file name and for a recent change. Points are deducted if work on the
project continued after the note. Only these sections and the open checkboxes of the best three files are included,
at most GRENZE characters in total.

To view the result: python hooks/stand.py [project folder]
"""

import os
import re
import sys
import time

from sprache import t

GRENZE = 1500  # characters for the whole status, about 400 tokens
JE_DATEI = 600
JE_ABSCHNITT = 6  # lines
ZEILE = 160
TAG = 86400
ORDNER = ("", "docs", "notes", "notizen", ".polier")
ENDUNGEN = (".md", ".mdx", ".txt")
# Claude Code loads AGENTS.md and CLAUDE.md itself, the session start points to the Grundriss (plan) separately
AUSGENOMMEN = {"agents.md", "claude.md", "license.md", "license.txt", "grundriss.md", "umfang.txt", "notizen.txt"}
AUSGENOMMEN.add("entscheidungen.md")  # comes on its own, see entscheidungen.py
NAME = re.compile(
    r"stand|status|todo|notiz|notes|plan|roadmap|handoff|uebergabe|übergabe|progress|fortschritt|offen|readme", re.I
)
# The keyword must open the heading: "## Stand" counts, "## Glossar (Stand 22.11.)" does not
VORN = r"^#{1,6}\s*(?:\d+[.)]?\s+)?(?:(?:aktueller|current|projekt|project)[\s-]*)?"
STARK = re.compile(
    VORN + r"(?:stand|fortschritt|progress|roadmap|to-?dos?|offen(?:e[sr]?)?|open (?:items|tasks|points|questions)"
    r"|in arbeit|in progress|n(?:ä|ae)chste[rs]? schritte?|next steps?|als n(?:ä|ae)chstes|next up)\b",
    re.I,
)
SCHWACH = re.compile(VORN + r"status\b", re.I)  # in docs often a field description, a status only in notes
UEBERSCHRIFT = re.compile(r"^(#{1,6})\s")
KAESTCHEN = re.compile(r"^\s*[-*+]\s*\[( |x|X)\]\s*\S")


def auszug(text, notiz=True):
    """(points, lines): what is under status headings, and open checkboxes from anywhere.

    notiz says whether the file is a note judging by its name. Only then does the heading "Status" count too.
    """
    zeilen, punkte, tiefe, rest, lose = [], 0, 0, 0, 0
    for roh in text.splitlines():
        zeile = roh.strip()
        kopf = UEBERSCHRIFT.match(zeile)
        kasten = KAESTCHEN.match(roh)
        if kopf and (STARK.match(zeile) or (notiz and SCHWACH.match(zeile))):
            tiefe, rest, punkte = len(kopf.group(1)), JE_ABSCHNITT, punkte + 3
            zeilen.append(zeile[:ZEILE])
        elif kopf and len(kopf.group(1)) <= tiefe:
            tiefe = 0  # the status section has ended
        elif kasten and kasten.group(1) != " ":
            continue  # finished items are not a status
        elif tiefe and rest and zeile:
            zeilen.append(zeile[:ZEILE])
            rest -= 1
        elif kasten and not tiefe and lose < JE_ABSCHNITT:
            zeilen.append(zeile[:ZEILE])
            lose += 1
        if kasten and kasten.group(1) == " ":
            punkte += punkte < 12  # open checkboxes count, but not endlessly
    return punkte, zeilen


def kandidaten(projekt):
    """Paths of the note files: fixed folders in the project and whatever .polier/notizen.txt names."""
    orte = [os.path.join(projekt, o) for o in ORDNER]
    try:
        with open(os.path.join(projekt, ".polier", "notizen.txt"), encoding="utf-8") as f:
            eigene = [z.strip() for z in f if z.strip() and not z.startswith("#")]
    except OSError:
        eigene = []
    orte += [os.path.normpath(os.path.join(projekt, os.path.expanduser(z))) for z in eigene]
    gesehen = set()
    for ort in orte:
        try:
            namen = [ort] if os.path.isfile(ort) else [os.path.join(ort, n) for n in sorted(os.listdir(ort))[:200]]
        except OSError:
            continue
        for pfad in namen:
            name = os.path.basename(pfad).lower()
            if name.endswith(ENDUNGEN) and name not in AUSGENOMMEN and pfad not in gesehen:
                gesehen.add(pfad)
                yield pfad


def letzte_arbeit(projekt):
    """When something was last committed, checked out or fetched. None without Git or in a worktree.

    For a project folder without its own repo but with repos directly below it (app/, server/), the latest counts.
    """
    repos = [projekt]
    if not os.path.isdir(os.path.join(projekt, ".git")):
        try:
            repos = [os.path.join(projekt, name) for name in os.listdir(projekt)]
        except OSError:
            repos = []
    return max((z for z in map(_protokolle, repos) if z), default=None)


def _protokolle(repo):
    """Latest change to the ref logs. Commits from worktrees are not in the repo's HEAD log."""
    git = os.path.join(repo, ".git")
    wurzeln = [os.path.join(git, "logs")]
    try:
        wurzeln += [os.path.join(git, "worktrees", name, "logs") for name in os.listdir(os.path.join(git, "worktrees"))]
    except OSError:
        pass
    zeiten = []
    for wurzel in wurzeln:
        for ordner, _, dateien in os.walk(wurzel):
            for name in dateien:
                try:
                    zeiten.append(os.path.getmtime(os.path.join(ordner, name)))
                except OSError:
                    continue
    return max(zeiten, default=None)


def alter(sekunden):
    tage = int(sekunden // TAG)
    if tage < 1:
        return t("heute", "today")
    return t("gestern", "yesterday") if tage == 1 else t(f"vor {tage} Tagen", f"{tage} days ago")


def stand(projekt, jetzt=None):
    jetzt = jetzt or time.time()
    arbeit = letzte_arbeit(projekt)
    funde = []
    for pfad in kandidaten(projekt):
        try:
            if os.path.getsize(pfad) > 300_000:
                continue
            notiz = bool(NAME.search(os.path.basename(pfad)))
            with open(pfad, encoding="utf-8", errors="replace") as f:
                punkte, zeilen = auszug(f.read(), notiz)
            geaendert = os.path.getmtime(pfad)
        except OSError:
            continue
        if not zeilen:
            continue
        seit = jetzt - geaendert
        if arbeit and arbeit - geaendert > 30 * TAG:
            continue  # a month of work without the note: that is no longer a status
        ueberholt = bool(arbeit and arbeit - geaendert > 14 * TAG)
        punkte += 2 * notiz + (3 if seit < 7 * TAG else 1 if seit < 30 * TAG else 0) - 3 * ueberholt
        funde.append((-punkte, seit, pfad, zeilen, ueberholt))
    kopf = t(
        "Stand laut Notizen, von Polier zusammengestellt. Kann veraltet sein, Einzelheiten stehen in den Dateien:",
        "Project status according to notes, compiled by Polier. May be outdated, details are in the files:",
    )
    teile, platz = [], GRENZE - len(kopf)
    for _, seit, pfad, zeilen, ueberholt in sorted(funde)[:3]:
        try:
            name = os.path.relpath(pfad, projekt).replace("\\", "/")
        except ValueError:  # another drive
            name = pfad
        wann = t(f"geändert {alter(seit)}", f"changed {alter(seit)}") + (
            t(", danach wurde am Projekt weitergearbeitet", ", the project was worked on after that")
            if ueberholt
            else ""
        )
        block = f"{pfad if name.startswith('../') else name} ({wann}):\n" + "\n".join(zeilen)
        if len(block) > min(JE_DATEI, platz):
            block = block[: min(JE_DATEI, platz)].rsplit("\n", 1)[0]  # cut at a line boundary
        if "\n" in block:
            teile.append(block)
            platz -= len(block)
    from komprimierung import letzte_abnahme

    rot = letzte_abnahme(os.path.join(projekt, ".polier"))
    if rot:
        teile.append(
            t(f"Letzte Abnahme rot: {', '.join(rot[:8])}.", f"Last acceptance check red: {', '.join(rot[:8])}.")
        )
    return "\n".join([kopf, *teile]) if teile else None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles otherwise use cp1252 and garble umlauts
    print(
        stand(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "."))
        or t("Keine Notizen mit Stand gefunden.", "No notes with a project status found.")
    )
