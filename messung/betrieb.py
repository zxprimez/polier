#!/usr/bin/env python3
"""Polier im echten Betrieb: wertet die Bautagebücher aller Projekte aus und liest nach, wie Rückfragen ausgingen.

Die Projekte findet das Skript über die Arbeitsordner in der Claude-Code-Historie. Zu jeder Rückfrage sucht es im
Sitzungsprotokoll das Ergebnis des Aufrufs. Abgelehnt heißt: Der Eingriff hat etwas verhindert, das du nicht
wolltest. Erlaubt heißt: Er war eine gewollte Bestätigung oder unnötig.
Rückfragen, die immer wieder mit demselben Grund kamen und nie abgelehnt wurden, nennt es als Kandidaten zum
Lockern. Gelockert wird nichts von selbst. Dazu die Dauer der Hooks, wie Claude Code sie im Protokoll festhält.
Lokal, ohne Netz, kostet keine Tokens.

Aufruf: python messung/betrieb.py [--ordner ~/.claude/projects] [--tage 14] [Projektordner ...]
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

os.environ["POLIER_SPRACHE"] = "de"  # die Auswertung liest die deutschen Gründe und berichtet deutsch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skills" / "bericht"))

from bericht import bericht, lade  # noqa: E402
from grundlast import messlauf  # noqa: E402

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


HOOK = re.compile(r"/hooks/(\w+)\.py")
VERDRAHTET = json.loads((REPO / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
HOOKS = set(HOOK.findall(json.dumps(VERDRAHTET)))
OHNE_NAMEN = "command hook"  # so nennt die Desktop-App einen Hook im Protokoll, den Befehl schreibt nur claude -p


def polier_hook(stelle):
    """Der Polier-Hook an einer Stelle wie PreToolUse:Agent oder SessionStart:compact, None wenn dort keiner hängt."""
    ereignis, _, werkzeug = stelle.partition(":")
    for gruppe in VERDRAHTET.get(ereignis, []):
        if "matcher" not in gruppe or re.fullmatch(gruppe["matcher"], werkzeug):
            return HOOK.search(gruppe["hooks"][0]["command"]).group(1)
    return None


def dauern(historie, tage=0):
    """Dauern in ms aus den Sitzungsprotokollen: (je Polier-Hook, je Hook ohne Namen, Aufrufe im Zeitlimit).

    Wo das Protokoll den Befehl nennt, ist der Hook sicher der von Polier. Wo es nur eine Nummer nennt, zählt der
    Aufruf zu dem Polier-Hook, der an dieser Stelle hängt, kann aber auch der eines anderen Plugins sein.
    shortcut: Claude Code hält nur Aufrufe mit Ausgabe fest, der stille Normalfall fehlt. Das ändert sich erst,
    wenn die Hooks ihre Dauer selbst ins Bautagebuch schreiben.
    """
    ab = time.strftime("%Y-%m-%d", time.localtime(time.time() - tage * 86400)) if tage else ""
    gemessen, im_limit = (defaultdict(dict), defaultdict(dict)), Counter()
    for datei in Path(historie).expanduser().glob("**/*.jsonl"):
        try:
            strom = datei.open("rb")
        except OSError:
            continue
        with strom:
            for zeile in strom:
                if b"durationMs" not in zeile or b"hook" not in zeile or zeile.startswith(b'{"type":"api-request'):
                    continue
                try:
                    eintrag = json.loads(zeile)
                except ValueError:
                    continue
                if str(eintrag.get("timestamp", ""))[:10] < ab or messlauf(str(eintrag.get("cwd") or "")):
                    continue
                anhang = eintrag.get("attachment") if isinstance(eintrag.get("attachment"), dict) else {}
                stelle = str(
                    anhang.get("hookName") or ("Stop" if eintrag.get("subtype") == "stop_hook_summary" else "")
                )
                aufruf = anhang.get("toolUseID") or eintrag.get("toolUseID") or eintrag.get("uuid")
                for hook in [anhang, *(eintrag.get("hookInfos") or [])]:
                    if not isinstance(hook, dict) or not isinstance(hook.get("durationMs"), (int, float)):
                        continue
                    befehl = str(hook.get("command"))
                    genannt = HOOK.search(befehl)
                    if genannt and genannt.group(1) in HOOKS:
                        sicher, name, schluessel = 0, genannt.group(1), aufruf
                    elif befehl.startswith(OHNE_NAMEN) and polier_hook(stelle):
                        sicher, name, schluessel = 1, polier_hook(stelle), (aufruf, befehl)
                    else:
                        continue  # der Hook eines anderen Plugins
                    # ein Stop steht als Anhang und in der Zusammenfassung: je Aufruf zählt er einmal
                    bisher = gemessen[sicher][name].get(schluessel, 0)
                    gemessen[sicher][name][schluessel] = max(bisher, hook["durationMs"])
                    if hook.get("timedOut") and not bisher:
                        im_limit[(sicher, name)] += 1
    return (*({name: sorted(werte.values()) for name, werte in teil.items()} for teil in gemessen), im_limit)


def dauer_zeilen(genannt, ohne_namen, im_limit):
    zeilen = []
    for sicher, teil, kopf in (
        (
            0,
            genannt,
            "Dauer der Hooks laut Sitzungsprotokoll (nur Aufrufe mit Ausgabe, der stille Normalfall fehlt dort):",
        ),
        (
            1,
            ohne_namen,
            "Ohne Befehl im Protokoll, an Stellen mit einem Polier-Hook (kann auch ein anderes Plugin sein):",
        ),
    ):
        zeilen.append(kopf)
        for name, werte in sorted(teil.items(), key=lambda paar: -paar[1][len(paar[1]) // 2]):
            p95 = werte[min(len(werte) - 1, int(len(werte) * 0.95))]
            ende = f", {im_limit[(sicher, name)]} Mal ins Zeitlimit" if im_limit[(sicher, name)] else ""
            mitte = werte[len(werte) // 2]
            zeilen.append(f"  {name[:28]:28} {len(werte):>4}: Median {mitte:.0f} ms, 95 % unter {p95:.0f} ms{ende}")
        if not teil:
            zeilen.append("  keine")
    return zeilen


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
    zeilen += dauer_zeilen(*dauern(historie, tage))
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
