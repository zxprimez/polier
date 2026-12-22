#!/usr/bin/env python3
"""Polier in real use: evaluates the Polier logs of all projects and looks up how the questions ended.

The script finds the projects through the working folders in the Claude Code history. For every question it looks up
the result of the call in the session record. Declined means: the intervention prevented something you did not want.
Allowed means: it was a wanted confirmation or unnecessary.
Questions that kept coming with the same reason and were never declined are named as candidates for loosening.
Nothing is loosened automatically. It also shows how long the hooks took, as Claude Code records it in the session
record. Local, no network, costs no tokens.

Usage: python messung/betrieb.py [--ordner ~/.claude/projects] [--tage 14] [project folder ...]
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skills" / "bericht"))

from bericht import bericht, lade  # noqa: E402
from grundlast import messlauf  # noqa: E402

TAGEBUCH = Path(".polier") / "bautagebuch.jsonl"
AB_IMMER = 5  # the same question must have been allowed this often before it counts as dispensable
# shortcut: Claude Code's wording, there is no separate field for it. If it changes, an interrupted call counts as
# declined again.
UNTERBROCHEN = b"stopped while running"
# toolDenialKind -> outcome. Everything else (such as automode-blocked) declined the question by itself.
AUSGANG = {
    "erlaubt": "allowed",
    "user-rejected": "declined",
    "interrupted": "interrupted",
    "cancelled": "interrupted",
    "permission-rule": "blocked by Claude Code",  # its own rule, independent of the question
}


HOOK = re.compile(r"/hooks/(?:start\.sh\\?\"? )?(\w+)(?:\.py| \d)")  # up to 1.14 the records hold hooks/x.py
VERDRAHTET = json.loads((REPO / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
HOOKS = set(HOOK.findall(json.dumps(VERDRAHTET)))
OHNE_NAMEN = "command hook"  # what the desktop app calls a hook in the record, only claude -p writes the command


def polier_hook(stelle):
    """The Polier hook at a place such as PreToolUse:Agent or SessionStart:compact, None if there is none."""
    ereignis, _, werkzeug = stelle.partition(":")
    for gruppe in VERDRAHTET.get(ereignis, []):
        if "matcher" not in gruppe or re.fullmatch(gruppe["matcher"], werkzeug):
            return HOOK.search(gruppe["hooks"][0]["command"]).group(1)
    return None


def dauern(historie, tage=0):
    """Durations in ms from the session records: (per Polier hook, per hook without a name, calls at the time limit).

    Where the record names the command, the hook is certainly Polier's. Where it only gives a number, the call counts
    towards the Polier hook at that place, but it can also be another plugin's.
    shortcut: Claude Code only records calls with output, the silent normal case is missing. That only changes when
    the hooks write their duration to the Polier log themselves.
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
                        continue  # another plugin's hook
                    # a Stop appears as an attachment and in the summary: it counts once per call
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
            "Hook duration from the session record (calls with output only, the silent normal case is missing):",
        ),
        (
            1,
            ohne_namen,
            "Without a command in the record, at places with a Polier hook (can also be another plugin):",
        ),
    ):
        zeilen.append(kopf)
        for name, werte in sorted(teil.items(), key=lambda paar: -paar[1][len(paar[1]) // 2]):
            p95 = werte[min(len(werte) - 1, int(len(werte) * 0.95))]
            ende = f", {im_limit[(sicher, name)]} times at the time limit" if im_limit[(sicher, name)] else ""
            mitte = werte[len(werte) // 2]
            zeilen.append(f"  {name[:28]:28} {len(werte):>4}: median {mitte:.0f} ms, 95 % below {p95:.0f} ms{ende}")
        if not teil:
            zeilen.append("  none")
    return zeilen


def tagebuch_zu(ordner):
    """The Polier log that applies to this working folder: in the folder itself or in one above it."""
    for kandidat in (ordner, *ordner.parents):
        if (kandidat / TAGEBUCH).is_file():
            return kandidat / TAGEBUCH
    return None


def sitzungen(historie):
    """(Working folder, day) per session file of the history. The working folder is in one of the first lines."""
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
    """Call -> how it ended, for the sessions in gesucht. Subagents are in a subfolder of the session."""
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
                    art = "user-rejected"  # older records do not have toolDenialKind yet
                if art == "user-rejected" and UNTERBROCHEN in zeile:
                    art = "interrupted"  # was already running and got stopped: not an answer to the question
                for teil in teile if isinstance(teile, list) else []:
                    if isinstance(teil, dict) and teil.get("type") == "tool_result":
                        gefunden[teil.get("tool_use_id")] = art or "erlaubt"
    return gefunden


def ausgang(eintrag, gefunden):
    art = gefunden.get(eintrag.get("aufruf"))
    if not art:
        return "open"  # entry without a call (before version 1.5) or the record is gone
    return AUSGANG.get(art, "declined automatically")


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
        return "No Polier log found: Polier has not logged anything in any project of the history."

    beginn = str(alle[0].get("zeit", ""))[:10]
    tage_mit_arbeit = {t for pfad, menge in arbeitstage.items() if je_tagebuch[pfad] for t in menge if t >= beginn}
    tage_mit_arbeit |= {str(e.get("zeit", ""))[:10] for e in alle}
    eingriffe = [e for e in alle if "schranke" in e]
    zeilen = [
        f"Polier in use: {sum(bool(v) for v in je_tagebuch.values())} projects, {len(tage_mit_arbeit)} working days "
        f"since the first entry, {len(eingriffe) / len(tage_mit_arbeit):.1f} interventions per working day",
        "",
        bericht(alle),
        "",
    ]

    gefragt = {"scharf": ("ask",), "fragen": ("ask", "deny")}  # nobody is asked in the shadow run
    fragen = [e for e in eingriffe if e.get("urteil") in gefragt.get(e.get("modus", "scharf"), ())]
    gefunden = ausgaenge(historie, {e["sitzung"] for e in fragen if e.get("sitzung")})
    je_schranke = defaultdict(Counter)
    for e in fragen:
        je_schranke[str(e["schranke"])][ausgang(e, gefunden)] += 1
    zeilen.append(
        "Questions and how they ended (declined: prevented something unwanted; allowed: confirmation; "
        "interrupted and blocked by Claude Code: says nothing about the question):"
    )
    for schranke, zaehler in sorted(je_schranke.items(), key=lambda paar: -sum(paar[1].values())):
        teile = ", ".join(f"{n} {art}" for art, n in zaehler.most_common())
        zeilen.append(f"  {schranke[:28]:28} {sum(zaehler.values()):>4}: {teile}")
    if not fragen:
        zeilen.append("  none")
    je_grund = defaultdict(Counter)
    for e in fragen:
        je_grund[(str(e["schranke"]), str(e.get("grund", ""))[:100])][ausgang(e, gefunden)] += 1
    nie = lambda z: not z["declined"] and not z["declined automatically"]  # noqa: E731
    immer = [(z["allowed"], s, g) for (s, g), z in je_grund.items() if z["allowed"] >= AB_IMMER and nie(z)]
    zeilen.append(
        f"Always allowed (at least {AB_IMMER} times, never declined): candidates for loosening, for example through "
        "POLIER_VERTRAUTE_HOSTS, POLIER_FREIGEGEBEN or a pattern in .polier/umfang.txt"
    )
    zeilen += [f"  {n:>4}x {s}: {g}" for n, s, g in sorted(immer, reverse=True)[:10]] or ["  none"]

    je_sitzung = defaultdict(list)
    for e in alle:
        if "abnahme" in e and e.get("sitzung"):
            je_sitzung[e["sitzung"]].append(e["abnahme"])
    mit_rot = [verlauf for verlauf in je_sitzung.values() if "rot" in verlauf]
    geheilt = sum(verlauf[-1] == "gruen" for verlauf in mit_rot)
    zeilen.append(
        f"Acceptance check: {len(mit_rot)} of {len(je_sitzung)} sessions wanted to stop with red criteria, "
        f"{geheilt} of them ended green"
    )
    zeilen += dauer_zeilen(*dauern(historie, tage))
    zeilen.append("By project:")
    for pfad, liste in sorted(je_tagebuch.items(), key=lambda paar: -len(paar[1])):
        if liste:
            zeilen.append(f"  {pfad.parent.parent.name[:28]:28} {len(liste):>4} entries")
    return "\n".join(zeilen)


def main():
    os.environ["POLIER_SPRACHE"] = "en"  # only here: on import it would change the language for the tests as well
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("projekte", nargs="*", help="additional project folders that are not in the history")
    parser.add_argument("--ordner", default="~/.claude/projects")
    parser.add_argument("--tage", type=int, default=0, help="only the last n days, 0 = everything")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(auswertung(args.ordner, args.projekte, args.tage))


if __name__ == "__main__":
    main()
