#!/usr/bin/env python3
"""Polier report: evaluates .polier/bautagebuch.jsonl.

Shows how often the command guard stepped in, how the acceptance checks turned out, which claims had no evidence
and what stands out, such as the same command blocked several times or a series of red acceptance checks.

Usage: python bericht.py [project folder] [days]. Without days the whole log counts.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))

from sprache import t  # noqa: E402


def lade(pfad, tage):
    grenze = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - tage * 86400)) if tage else ""
    eintraege = []
    try:
        for zeile in pfad.read_text(encoding="utf-8").splitlines():
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                continue
            if isinstance(eintrag, dict) and str(eintrag.get("zeit", "")) >= grenze:
                eintraege.append(eintrag)
    except OSError:
        return None
    return eintraege


def haeufigste(zaehler, anzahl=3):
    return ", ".join(f"{name} {n}×" for name, n in zaehler.most_common(anzahl))


def bericht(eintraege):
    zeilen = []
    sperren = [e for e in eintraege if "schranke" in e]
    abnahmen = [e for e in eintraege if "abnahme" in e]
    belege = [e for e in eintraege if e.get("beleg") == "fehlt"]
    zeiten = sorted(str(e.get("zeit", "")) for e in eintraege if e.get("zeit"))
    zeitraum = (
        t(f"{zeiten[0][:10]} bis {zeiten[-1][:10]}", f"{zeiten[0][:10]} to {zeiten[-1][:10]}")
        if zeiten
        else t("ohne Zeitangaben", "no timestamps")
    )
    zeilen.append(
        t(
            f"Polier-Bericht, {zeitraum}, {len(eintraege)} Einträge",
            f"Polier report, {zeitraum}, {len(eintraege)} entries",
        )
    )

    gesperrt = sum(e.get("urteil") == "deny" for e in sperren)
    rest = len(sperren) - gesperrt
    zeilen.append(
        t(
            f"Bauaufsicht und Schreibschutz: {len(sperren)} Eingriffe ({gesperrt} gesperrt, {rest} Rückfragen)",
            f"Guard and write protection: {len(sperren)} interventions ({gesperrt} blocked, {rest} questions)",
        )
    )
    if sperren:
        zeilen.append(
            t("  nach Schranke: ", "  by guard: ") + haeufigste(Counter(str(e["schranke"]) for e in sperren), 6)
        )
        zeilen.append(
            t("  häufigste Gründe: ", "  most common reasons: ")
            + haeufigste(Counter(str(e.get("grund", ""))[:70] for e in sperren))
        )
    schatten = sum(e.get("modus") == "schatten" for e in sperren)
    if schatten:
        zeilen.append(
            t(f"  davon {schatten} nur protokolliert (Schattenlauf)", f"  of these {schatten} only logged (shadow run)")
        )

    rot = [e for e in abnahmen if e["abnahme"] == "rot"]
    zeilen.append(
        t(
            f"Abnahme: {len(abnahmen)} Läufe, {len(abnahmen) - len(rot)} grün, {len(rot)} rot",
            f"Acceptance: {len(abnahmen)} runs, {len(abnahmen) - len(rot)} green, {len(rot)} red",
        )
    )
    if rot:
        zeilen.append(
            t("  am häufigsten rot: ", "  red most often: ")
            + haeufigste(Counter(n for e in rot for n in e.get("rot") or []))
        )

    zeilen.append(t(f"Aussagen ohne Beleg: {len(belege)}", f"Claims without evidence: {len(belege)}"))
    if belege:
        zeilen.append(t("  nach Art: ", "  by kind: ") + haeufigste(Counter(str(e.get("art")) for e in belege), 6))
        letzte = belege[-1]
        aussage, fehlt = str(letzte.get("aussage", ""))[:90], letzte.get("fehlt", t("kein Beleg", "no evidence"))
        zeilen.append(t(f'  zuletzt: "{aussage}" ({fehlt})', f'  latest: "{aussage}" ({fehlt})'))

    auffaellig = []
    for befehl, n in Counter(str(e.get("befehl", ""))[:80] for e in sperren if e.get("urteil") == "deny").most_common(
        3
    ):
        if befehl and n >= 2:
            auffaellig.append(
                t(f"{n}× derselbe gesperrte Befehl: {befehl}", f"{n}× the same blocked command: {befehl}")
            )
    serie = laengste = 0
    for e in abnahmen:
        serie = serie + 1 if e["abnahme"] == "rot" else 0
        laengste = max(laengste, serie)
    if laengste >= 3:
        auffaellig.append(
            t(
                f"{laengste} rote Abnahmen in Folge: Kriterien oder Aufgabe prüfen",
                f"{laengste} red acceptance runs in a row: check the criteria or the task",
            )
        )
    for art, n in Counter(str(e.get("art")) for e in belege).items():
        if n >= 2:
            auffaellig.append(t(f"{n}× Aussage ohne Beleg zu {art}", f"{n}× claim without evidence about {art}"))
    zeilen.append(t("Auffällig: ", "Notable: ") + (t("nichts", "nothing") if not auffaellig else ""))
    zeilen += [f"- {a}" for a in auffaellig]
    return "\n".join(zeilen)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles otherwise use cp1252 and garble umlauts
    projekt = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    try:
        tage = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    except ValueError:
        tage = 0
    eintraege = lade(projekt / ".polier" / "bautagebuch.jsonl", tage)
    if eintraege is None:
        print(
            t(
                "Kein Bautagebuch: In diesem Projekt hat Polier noch nichts protokolliert.",
                "No Polier log: Polier has not logged anything in this project yet.",
            )
        )
    else:
        print(bericht(eintraege))


if __name__ == "__main__":
    main()
