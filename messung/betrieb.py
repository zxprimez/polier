#!/usr/bin/env python3
"""Polier im echten Betrieb: wertet die Bautagebücher aller Projekte aus und liest nach, wie Rückfragen ausgingen.

Die Projekte findet das Skript über die Arbeitsordner in der Claude-Code-Historie. Zu jeder Rückfrage sucht es im
Sitzungsprotokoll das Ergebnis des Aufrufs. Abgelehnt heißt: Der Eingriff hat etwas verhindert, das du nicht
wolltest. Erlaubt heißt: Er war eine gewollte Bestätigung oder unnötig.
Rückfragen, die immer wieder mit demselben Grund kamen und nie abgelehnt wurden, nennt es als Kandidaten zum
Lockern. Gelockert wird nichts von selbst. Lokal, ohne Netz, kostet keine Tokens.

Aufruf: python messung/betrieb.py [--ordner ~/.claude/projects] [--tage 14] [Projektordner ...]
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

os.environ["POLIER_SPRACHE"] = "de"  # die Auswertung liest die deutschen Gründe und berichtet deutsch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skills" / "bericht"))

from bericht import bericht, lade  # noqa: E402

TAGEBUCH = Path(".polier") / "bautagebuch.jsonl"
AB_IMMER = 5  # so oft muss dieselbe Rückfrage erlaubt worden sein, bevor sie als entbehrlich gilt
# shortcut: Wortlaut von Claude Code, ein eigenes Feld gibt es dafür nicht. Ändert er sich, zählt ein
# unterbrochener Aufruf wieder als abgelehnt.
UNTERBROCHEN = b"stopped while running"
# toolDenialKind -> Ausgang. Alles andere (etwa automode-blocked) hat die Rückfrage selbsttätig abgelehnt.
AUSGANG = {
    "erlaubt": "erlaubt",
    "user-rejected": "abgelehnt",
    "interrupted": "unterbrochen",
    "cancelled": "unterbrochen",
    "permission-rule": "von Claude Code gesperrt",  # dessen eigene Regel, unabhängig von der Rückfrage
}


def tagebuch_zu(ordner):
    """Das Bautagebuch, das für diesen Arbeitsordner gilt: im Ordner selbst oder in einem darüber."""
    for kandidat in (ordner, *ordner.parents):
        if (kandidat / TAGEBUCH).is_file():
            return kandidat / TAGEBUCH
    return None


def sitzungen(historie):
    """(Arbeitsordner, Tag) je Sitzungsdatei der Historie. Der Arbeitsordner steht in einer der ersten Zeilen."""
    for datei in Path(historie).expanduser().glob("*/*.jsonl"):
        try:
            with datei.open(encoding="utf-8", errors="replace") as f:
                for _, zeile in zip(range(40), f):
                    if '"cwd"' not in zeile:
                        continue
                    try:
                        eintrag = json.loads(zeile)
                    except ValueError:
                        continue
                    if eintrag.get("cwd"):
                        yield Path(eintrag["cwd"]), str(eintrag.get("timestamp", ""))[:10]
                        break
        except OSError:
            continue


def ausgaenge(historie, gesucht):
    """Aufruf -> wie er ausging, für die Sitzungen in gesucht. Subagenten liegen in einem Unterordner der Sitzung."""
    gefunden = {}
    wurzel = Path(historie).expanduser()
    for sitzung in gesucht:
        for datei in (*wurzel.glob(f"*/{sitzung}.jsonl"), *wurzel.glob(f"*/{sitzung}/**/*.jsonl")):
            try:
                zeilen = datei.read_bytes().splitlines()
            except OSError:
                continue
            for zeile in zeilen:
                if b'"tool_result"' not in zeile:
                    continue
                try:
                    eintrag = json.loads(zeile)
                    teile = eintrag["message"]["content"]
                except (ValueError, KeyError, TypeError):
                    continue
                art = eintrag.get("toolDenialKind")
                if not art and eintrag.get("toolUseResult") == "User rejected tool use":
                    art = "user-rejected"  # ältere Protokolle kennen toolDenialKind noch nicht
                if art == "user-rejected" and UNTERBROCHEN in zeile:
                    art = "interrupted"  # lief schon und wurde gestoppt: keine Antwort auf die Rückfrage
                for teil in teile if isinstance(teile, list) else []:
                    if isinstance(teil, dict) and teil.get("type") == "tool_result":
                        gefunden[teil.get("tool_use_id")] = art or "erlaubt"
    return gefunden


def ausgang(eintrag, gefunden):
    art = gefunden.get(eintrag.get("aufruf"))
    if not art:
        return "offen"  # Eintrag ohne Aufruf (vor Version 1.5) oder Protokoll nicht mehr da
    return AUSGANG.get(art, "automatisch abgelehnt")


def auswertung(historie, projekte=(), tage=0):
    je_tagebuch, arbeitstage = {}, defaultdict(set)
    for ordner in projekte:
        if (Path(ordner) / TAGEBUCH).is_file():
            je_tagebuch[(Path(ordner) / TAGEBUCH).resolve()] = None
    for ordner, tag in sitzungen(historie):
        pfad = tagebuch_zu(ordner)
        if pfad:
            je_tagebuch[pfad.resolve()] = None
            arbeitstage[pfad.resolve()].add(tag)
    for pfad in je_tagebuch:
        je_tagebuch[pfad] = lade(pfad, tage) or []
    alle = sorted((e for liste in je_tagebuch.values() for e in liste), key=lambda e: str(e.get("zeit", "")))
    if not alle:
        return "Kein Bautagebuch gefunden: Polier hat in keinem Projekt der Historie etwas protokolliert."

    beginn = str(alle[0].get("zeit", ""))[:10]
    tage_mit_arbeit = {t for pfad, menge in arbeitstage.items() if je_tagebuch[pfad] for t in menge if t >= beginn}
    tage_mit_arbeit |= {str(e.get("zeit", ""))[:10] for e in alle}
    eingriffe = [e for e in alle if "schranke" in e]
    zeilen = [
        f"Polier im Betrieb: {sum(bool(v) for v in je_tagebuch.values())} Projekte, {len(tage_mit_arbeit)} Arbeitstage "
        f"seit dem ersten Eintrag, {len(eingriffe) / len(tage_mit_arbeit):.1f} Eingriffe je Arbeitstag",
        "",
        bericht(alle),
        "",
    ]

    gefragt = {"scharf": ("ask",), "fragen": ("ask", "deny")}  # im Schattenlauf fragt niemand
    fragen = [e for e in eingriffe if e.get("urteil") in gefragt.get(e.get("modus", "scharf"), ())]
    gefunden = ausgaenge(historie, {e["sitzung"] for e in fragen if e.get("sitzung")})
    je_schranke = defaultdict(Counter)
    for e in fragen:
        je_schranke[str(e["schranke"])][ausgang(e, gefunden)] += 1
    zeilen.append(
        "Rückfragen und ihr Ausgang (abgelehnt: hat etwas Ungewolltes verhindert; erlaubt: Bestätigung; "
        "unterbrochen und von Claude Code gesperrt: sagt nichts über die Rückfrage):"
    )
    for schranke, zaehler in sorted(je_schranke.items(), key=lambda paar: -sum(paar[1].values())):
        teile = ", ".join(f"{n} {art}" for art, n in zaehler.most_common())
        zeilen.append(f"  {schranke[:28]:28} {sum(zaehler.values()):>4}: {teile}")
    if not fragen:
        zeilen.append("  keine")
    je_grund = defaultdict(Counter)
    for e in fragen:
        je_grund[(str(e["schranke"]), str(e.get("grund", ""))[:100])][ausgang(e, gefunden)] += 1
    nie = lambda z: not z["abgelehnt"] and not z["automatisch abgelehnt"]  # noqa: E731
    immer = [(z["erlaubt"], s, g) for (s, g), z in je_grund.items() if z["erlaubt"] >= AB_IMMER and nie(z)]
    zeilen.append(
        f"Immer erlaubt (mindestens {AB_IMMER} Mal, nie abgelehnt): Kandidaten zum Lockern, etwa über "
        "POLIER_VERTRAUTE_HOSTS, POLIER_FREIGEGEBEN oder ein Muster in .polier/umfang.txt"
    )
    zeilen += [f"  {n:>4}x {s}: {g}" for n, s, g in sorted(immer, reverse=True)[:10]] or ["  keine"]

    je_sitzung = defaultdict(list)
    for e in alle:
        if "abnahme" in e and e.get("sitzung"):
            je_sitzung[e["sitzung"]].append(e["abnahme"])
    mit_rot = [verlauf for verlauf in je_sitzung.values() if "rot" in verlauf]
    geheilt = sum(verlauf[-1] == "gruen" for verlauf in mit_rot)
    zeilen.append(
        f"Abnahme: {len(mit_rot)} von {len(je_sitzung)} Sitzungen wollten mit roten Kriterien aufhören, "
        f"{geheilt} davon endeten grün"
    )
    zeilen.append("Je Projekt:")
    for pfad, liste in sorted(je_tagebuch.items(), key=lambda paar: -len(paar[1])):
        if liste:
            zeilen.append(f"  {pfad.parent.parent.name[:28]:28} {len(liste):>4} Einträge")
    return "\n".join(zeilen)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("projekte", nargs="*", help="zusätzliche Projektordner, die nicht in der Historie stehen")
    parser.add_argument("--ordner", default="~/.claude/projects")
    parser.add_argument("--tage", type=int, default=0, help="nur die letzten n Tage, 0 = alles")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(auswertung(args.ordner, args.projekte, args.tage))


if __name__ == "__main__":
    main()
