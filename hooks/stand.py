#!/usr/bin/env python3
"""Polier-Stand: sammelt aus vorhandenen Notizen, wo das Projekt steht und was als Nächstes dran ist.

Der Sitzungsstart gibt das Ergebnis an Claude weiter, damit nicht jede Sitzung und jede Komprimierung damit
beginnt, ganze Notizdateien zu lesen. Feste Regeln, kein Modell, kein Netz. Den Git-Stand liefert Claude Code
schon selbst, er kommt hier nicht noch einmal vor.

Auswahl: Markdown- und Textdateien im Projektordner und in docs/, notes/, notizen/ und .polier/, dazu die Pfade
aus .polier/notizen.txt (je Zeile eine Datei oder ein Ordner, auch außerhalb des Projekts, etwa eine Projektnotiz
in Obsidian). Punkte gibt es für Abschnitte, deren Überschrift mit "Stand", "Nächste Schritte", "Offene …" oder
Ähnlichem beginnt, für offene Kästchen, für einen passenden Dateinamen und für eine junge Änderung. Abzug gibt es,
wenn nach der Notiz noch am Projekt gearbeitet wurde. Aus den besten drei Dateien kommen nur diese Abschnitte und
die offenen Kästchen mit, zusammen höchstens GRENZE Zeichen.

Aufruf zum Ansehen: python hooks/stand.py [Projektordner]
"""

import os
import re
import sys
import time

from sprache import t

GRENZE = 1500  # Zeichen für den ganzen Stand, rund 400 Tokens
JE_DATEI = 600
JE_ABSCHNITT = 6  # Zeilen
ZEILE = 160
TAG = 86400
ORDNER = ("", "docs", "notes", "notizen", ".polier")
ENDUNGEN = (".md", ".mdx", ".txt")
# AGENTS.md und CLAUDE.md lädt Claude Code selbst, auf den Grundriss weist der Sitzungsstart eigens hin
AUSGENOMMEN = {"agents.md", "claude.md", "license.md", "license.txt", "grundriss.md", "umfang.txt", "notizen.txt"}
NAME = re.compile(
    r"stand|status|todo|notiz|notes|plan|roadmap|handoff|uebergabe|übergabe|progress|fortschritt|offen|readme", re.I
)
# Das Stichwort muss die Überschrift eröffnen: "## Stand" zählt, "## Glossar (Stand 22.11.)" nicht
VORN = r"^#{1,6}\s*(?:\d+[.)]?\s+)?(?:(?:aktueller|current|projekt|project)[\s-]*)?"
STARK = re.compile(
    VORN + r"(?:stand|fortschritt|progress|roadmap|to-?dos?|offen(?:e[sr]?)?|open (?:items|tasks|points|questions)"
    r"|in arbeit|in progress|n(?:ä|ae)chste[rs]? schritte?|next steps?|als n(?:ä|ae)chstes|next up)\b",
    re.I,
)
SCHWACH = re.compile(VORN + r"status\b", re.I)  # in Doku oft die Beschreibung eines Felds, nur in Notizen ein Stand
UEBERSCHRIFT = re.compile(r"^(#{1,6})\s")
KAESTCHEN = re.compile(r"^\s*[-*+]\s*\[( |x|X)\]\s*\S")


def auszug(text, notiz=True):
    """(Punkte, Zeilen): was unter Stand-Überschriften steht, und offene Kästchen von überall.

    notiz sagt, ob die Datei dem Namen nach eine Notiz ist. Nur dann zählt auch die Überschrift "Status".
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
            tiefe = 0  # der Stand-Abschnitt ist zu Ende
        elif kasten and kasten.group(1) != " ":
            continue  # Erledigtes ist kein Stand
        elif tiefe and rest and zeile:
            zeilen.append(zeile[:ZEILE])
            rest -= 1
        elif kasten and not tiefe and lose < JE_ABSCHNITT:
            zeilen.append(zeile[:ZEILE])
            lose += 1
        if kasten and kasten.group(1) == " ":
            punkte += punkte < 12  # offene Kästchen zählen, aber nicht endlos
    return punkte, zeilen


def kandidaten(projekt):
    """Pfade der Notizdateien: feste Ordner im Projekt und was .polier/notizen.txt nennt."""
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
    """Wann zuletzt committet, der Zweig gewechselt oder etwas geholt wurde. None ohne Git oder in einem Worktree.

    Ein Projektordner ohne eigenes Repo, aber mit Repos direkt darunter (app/, server/), zählt deren jüngstes.
    """
    repos = [projekt]
    if not os.path.isdir(os.path.join(projekt, ".git")):
        try:
            repos = [os.path.join(projekt, name) for name in os.listdir(projekt)]
        except OSError:
            repos = []
    return max((z for z in map(_protokolle, repos) if z), default=None)


def _protokolle(repo):
    """Jüngste Änderung an den Ref-Protokollen. Commits aus Worktrees stehen nicht im HEAD-Protokoll des Repos."""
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
            continue  # ein Monat Arbeit ohne die Notiz: das ist kein Stand mehr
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
        except ValueError:  # anderes Laufwerk
            name = pfad
        wann = t(f"geändert {alter(seit)}", f"changed {alter(seit)}") + (
            t(", danach wurde am Projekt weitergearbeitet", ", the project was worked on after that")
            if ueberholt
            else ""
        )
        block = f"{pfad if name.startswith('../') else name} ({wann}):\n" + "\n".join(zeilen)
        if len(block) > min(JE_DATEI, platz):
            block = block[: min(JE_DATEI, platz)].rsplit("\n", 1)[0]  # an einer Zeilengrenze kürzen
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
    sys.stdout.reconfigure(encoding="utf-8")  # Windows-Konsolen nutzen sonst cp1252 und verstümmeln Umlaute
    print(
        stand(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "."))
        or t("Keine Notizen mit Stand gefunden.", "No notes with a project status found.")
    )
