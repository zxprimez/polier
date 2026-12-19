#!/usr/bin/env python3
"""Shadow run over the past: sends your own Claude Code command history through the command guard.

Claude Code stores every session locally under ~/.claude/projects/. This script reads all Bash and PowerShell
commands from there and shows what Polier would have blocked or asked about. That reveals false alarms without
waiting a week in shadow mode. It changes nothing and sends nothing over the network.

The secrets gate (Geheimnisse) stays off: it would need the Git state of that time. Script files are read as they
are on disk today.

With --belege it checks every final message instead: which claim ("tests green", "committed") had no evidence in the
session? With --kontext it shows where the context goes: result text per tool, large outputs, repeated reads and
subagents per session. With --erkundung it shows what a session reads before it changes something for the first
time. With --subagenten it shows what subagents pull into their context. With --auftrag it checks whether the code
map for the task hits the files that a subagent then really read.

Usage: python messung/rueckschau.py [--ordner ~/.claude/projects] [--alle]
       [--belege | --kontext | --erkundung | --subagenten | --auftrag [--umzug OLD=NEW]]
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["POLIER_SPRACHE"] = "en"  # UNKLAR is looked up in the English reasons

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import agentenbudget  # noqa: E402
import bauaufsicht  # noqa: E402
import belege  # noqa: E402
import schranke_geheimnisse  # noqa: E402
import schranke_loeschen  # noqa: E402

UNKLAR = "no longer exists and cannot be assessed"
BACKSLASH = chr(92)
NOTIZEN = (".md", ".mdx", ".txt", ".rst")
WERKZEUGE = (b'"name":"Bash"', b'"name":"PowerShell"')
# Test, build and lint runs: the only shell outputs that could be shortened without disturbing targeted reading
LAEUFER = re.compile(
    r"(?:^|[;&|(]\s*|\s)(?:python3?\s+-m\s+(?:pytest|unittest|ruff|mypy)|pytest|tox|nox|ruff|mypy|"
    r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|build|lint|typecheck|check)\S*|"
    r"npx\s+(?:jest|vitest|tsc|eslint|playwright|next\s+build)|jest|vitest|tsc|eslint|"
    r"cargo\s+(?:test|build|check|clippy)|go\s+(?:test|build|vet)|mvn|gradle|\./gradlew|"
    r"dotnet\s+(?:test|build)|make|phpunit|rspec|xcodebuild|swift\s+(?:test|build))\b"
)


def befehle(ordner):
    """(Day, tool, command, cwd) for every shell call in all session files."""
    for datei in sorted(Path(ordner).expanduser().rglob("*.jsonl")):
        try:
            with open(datei, "rb") as f:
                for zeile in f:
                    if not any(w in zeile for w in WERKZEUGE):
                        continue
                    try:
                        eintrag = json.loads(zeile)
                    except ValueError:
                        continue
                    inhalt = (eintrag.get("message") or {}).get("content")
                    for teil in inhalt if isinstance(inhalt, list) else []:
                        if isinstance(teil, dict) and teil.get("type") == "tool_use":
                            befehl = (teil.get("input") or {}).get("command")
                            if teil.get("name") in bauaufsicht.WERKZEUGE and isinstance(befehl, str):
                                yield str(eintrag.get("timestamp", ""))[:10], teil["name"], befehl, eintrag.get("cwd")
        except OSError:
            continue


def belege_rueckschau(ordner):
    """Runs the evidence check over every final message of the history.

    The kind "Datei" (file) stays off, because old projects are often somewhere else today.
    """
    nachrichten, funde, beispiele = 0, Counter(), {}
    for datei in sorted(Path(ordner).expanduser().rglob("*.jsonl")):
        try:
            zeilen = datei.read_bytes().splitlines()
        except OSError:
            continue
        offen, laeufe, text = {}, [], None
        letzte_aenderung = letzter_agent = -1
        for position, zeile in enumerate(zeilen):
            if b'"message"' not in zeile:
                continue
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                continue
            inhalt = (eintrag.get("message") or {}).get("content")
            if eintrag.get("isSidechain"):
                continue
            teile = [t for t in inhalt if isinstance(t, dict)] if isinstance(inhalt, list) else []
            # A real user message ends the turn: the answer before it was the final message
            neue_frage = eintrag.get("type") == "user" and not any(t.get("type") == "tool_result" for t in teile)
            if neue_frage and text:
                nachrichten += 1
                protokoll = (laeufe, letzte_aenderung, letzter_agent, [])
                for art, satz, _, schwere in belege.bewerte(text, protokoll, ".", dateien=False):
                    funde[(art, schwere)] += 1
                    beispiele.setdefault((art, schwere), []).append(satz)
                text = None
            for teil in teile:
                name, eingabe = teil.get("name"), teil.get("input") or {}
                if teil.get("type") == "text" and eintrag.get("type") == "assistant":
                    text = teil.get("text")
                elif teil.get("type") == "tool_use" and name in belege.SHELLWERKZEUGE:
                    offen[teil.get("id")] = len(laeufe)
                    laeufe.append([position, str(eingabe.get("command", "")), True])
                elif teil.get("type") == "tool_use" and name in belege.DATEIWERKZEUGE:
                    pfad = str(eingabe.get("file_path") or eingabe.get("notebook_path") or "")
                    if belege.code_aenderung(pfad, eintrag.get("cwd")):
                        letzte_aenderung = position
                elif teil.get("type") == "tool_use" and name in belege.AGENTWERKZEUGE:
                    letzter_agent = position
                elif teil.get("type") == "tool_result" and teil.get("tool_use_id") in offen:
                    laeufe[offen[teil["tool_use_id"]]][2] = not teil.get("is_error")
    harte = sum(n for (_, schwere), n in funde.items() if schwere == belege.FEHLT)
    print(f"{nachrichten} final messages, {harte} claims without any evidence (would be reported),")
    print(f"{sum(funde.values()) - harte} with outdated evidence (would only be in the Polier log)")
    for (art, schwere), anzahl in funde.most_common():
        print(f"\n{anzahl}x {art} ({schwere})")
        for satz in beispiele[(art, schwere)][:5]:
            print("   ", " ".join(satz.split())[:160])


def _laenge(inhalt):
    if isinstance(inhalt, str):
        return len(inhalt)
    return sum(len(t.get("text", "")) for t in inhalt if isinstance(t, dict)) if isinstance(inhalt, list) else 0


def _anteil(teil, ganzes):
    return f"{100 * teil / max(ganzes, 1):.1f} %"


def kontext_rueckschau(ordner):
    """Where the context goes: result text per tool, large outputs, repeated reads, subagents.

    A read counts as repeated if the same file was already read with the same range and neither an edit to the file
    nor a compaction has happened since. If a shell call came in between, a formatter or script may have changed the
    file: then reading it again was probably necessary.
    """
    zeichen, aufrufe, grosse, laeufer = Counter(), Counter(), Counter(), Counter()
    lesen = gleich = nach_shell = zeichen_gleich = shell_gross = 0
    starts_je_sitzung, dateien, wurzel = [], 0, Path(ordner).expanduser()
    for datei in sorted(wurzel.rglob("*.jsonl")):
        dateien += 1
        offen, gelesen, starts, shell_nr = {}, {}, 0, 0
        try:
            strom = datei.open("rb")
        except OSError:
            continue
        with strom:
            for zeile in strom:
                if b"compact_boundary" in zeile:
                    gelesen.clear()  # after that, reading again is necessary
                    continue
                if b'"tool_use"' not in zeile and b'"tool_result"' not in zeile:
                    continue
                try:
                    eintrag = json.loads(zeile)
                except ValueError:
                    continue
                inhalt = (eintrag.get("message") or {}).get("content")
                for teil in inhalt if isinstance(inhalt, list) else []:
                    if not isinstance(teil, dict):
                        continue
                    if teil.get("type") == "tool_use":
                        name, eingabe = str(teil.get("name")), teil.get("input") or {}
                        aufrufe[name] += 1
                        offen[teil.get("id")] = (name, eingabe)
                        if name in belege.DATEIWERKZEUGE:
                            gelesen.pop(str(eingabe.get("file_path") or eingabe.get("notebook_path")), None)
                        elif name in belege.SHELLWERKZEUGE:
                            shell_nr += 1
                        elif name in belege.AGENTWERKZEUGE and not eintrag.get("isSidechain"):
                            starts += 1
                    elif teil.get("type") == "tool_result" and teil.get("tool_use_id") in offen:
                        name, eingabe = offen.pop(teil["tool_use_id"])
                        n = _laenge(teil.get("content"))
                        zeichen[name] += n
                        if name == "Read":
                            lesen += 1
                            ausschnitt = (str(eingabe.get("file_path")), eingabe.get("offset"), eingabe.get("limit"))
                            davor = gelesen.get(ausschnitt[0])
                            if davor and davor[0] == ausschnitt:
                                if davor[1] == shell_nr:
                                    gleich += 1
                                    zeichen_gleich += n
                                else:
                                    nach_shell += 1
                            gelesen[ausschnitt[0]] = (ausschnitt, shell_nr)
                        elif name in belege.SHELLWERKZEUGE:
                            befehl = str(eingabe.get("command", ""))
                            if LAEUFER.search(befehl):
                                laeufer["alle"] += n
                                laeufer["gross"] += n * (n > 10_000)
                            if n > 10_000:
                                shell_gross += n
                                letzter = befehl.replace("&&", ";").split(";")[-1].split()
                                grosse[" ".join(letzter[:2])[:30]] += 1
        if len(datei.relative_to(wurzel).parts) == 2:  # subagents are deeper and start none themselves
            starts_je_sitzung.append(starts)

    gesamt = sum(zeichen.values())
    shell = sum(zeichen[w] for w in belege.SHELLWERKZEUGE)
    print(
        f"{dateien} session files, {len(starts_je_sitzung)} of them main sessions, the rest subagents. "
        f"{gesamt / 1e6:.0f} million characters of tool results in the context"
    )
    for name, n in zeichen.most_common(6):
        je = n // max(aufrufe[name], 1)
        print(f"  {name[:28]:28} {_anteil(n, gesamt):>7}  {aufrufe[name]} calls, {je} characters per call")
    print()
    print(f"Shell outputs over 10,000 characters: {sum(grosse.values())}, {_anteil(shell_gross, shell)} of shell text")
    print("  most often:", ", ".join(f"{k} {v}×" for k, v in grosse.most_common(8)))
    print(
        f"  Test, build and lint runs: {_anteil(laeufer['alle'], shell)} of the shell text, "
        f"their outputs over 10,000 characters {_anteil(laeufer['gross'], shell)}"
    )
    print()
    print(f"Reading files: {lesen} reads")
    print(f"  {gleich} repeated without anything having been able to change the file ({_anteil(gleich, lesen)})")
    print(f"    {zeichen_gleich / 1e6:.1f} million characters, {_anteil(zeichen_gleich, gesamt)} of all results")
    print(f"  {nach_shell} repeated after a shell call ({_anteil(nach_shell, lesen)}): probably necessary")
    mit = sorted(s for s in starts_je_sitzung if s)
    grenze = agentenbudget.GRENZE
    print()
    print(f"Subagents: {len(mit)} of {len(starts_je_sitzung)} main sessions start some")
    if mit:
        print(f"  per session: median {mit[len(mit) // 2]}, 90 % up to {mit[int(len(mit) * 0.9)]}, at most {mit[-1]}")
        fragen, betroffen = sum((s - 1) // grenze for s in mit), sum(s > grenze for s in mit)
        print(f"  Limit {grenze}: {fragen} questions in {betroffen} sessions")


VORSPANN = r"^\s*(?:cd\s+[^;&|]+(?:&&|;)\s*)?"
ORIENTIERUNG = re.compile(VORSPANN + r"(?:git\s+(?:log|status|branch|diff|show)|ls|dir|find|tree|Get-ChildItem)\b")
LESEN = re.compile(VORSPANN + r"(?:cat|sed|head|tail|grep|rg|wc|type|Get-Content|Select-String|git\s+grep)\b")
NOTIZ_IM_BEFEHL = re.compile(r"\.(?:mdx?|txt|rst)\b", re.I)


def _art(name, eingabe):
    """What a call before the first change is for: reading notes, looking at history, reading code or other."""
    if name == "Read":
        return "Notes and docs" if str(eingabe.get("file_path", "")).lower().endswith(NOTIZEN) else "Reading code"
    if name in ("Glob", "Grep"):
        return "History and directories" if name == "Glob" else "Reading code"
    if name in belege.SHELLWERKZEUGE:
        befehl = str(eingabe.get("command", ""))
        if ORIENTIERUNG.match(befehl):
            return "History and directories"
        if LESEN.match(befehl):  # cat, sed -n and grep are reading by other means
            return "Notes and docs" if NOTIZ_IM_BEFEHL.search(befehl) else "Reading code"
        return "Shell, other"
    return "other"


def _median(werte):
    return sorted(werte)[len(werte) // 2] if werte else 0


def erkundung_rueckschau(ordner):
    """What a session reads before it changes something for the first time, at the start and after each compaction.

    That is the upper limit of what a supplied project status can save: notes and history can be summarised in
    advance, code for the task has to be read by Claude anyway.
    """
    wurzel = Path(ordner).expanduser()
    abschnitte = {"Start": [], "after compaction": []}  # per section: (calls, characters per kind)
    gesamt = 0
    for datei in sorted(wurzel.glob("*/*.jsonl")):  # main sessions only, subagents are deeper
        offen, phase, aufrufe, zeichen = {}, "Start", 0, Counter()
        try:
            strom = datei.open("rb")
        except OSError:
            continue
        with strom:
            for zeile in strom:
                if b"compact_boundary" in zeile:
                    phase, aufrufe, zeichen = "after compaction", 0, Counter()
                    continue
                if b'"tool_use"' not in zeile and b'"tool_result"' not in zeile:
                    continue
                try:
                    eintrag = json.loads(zeile)
                except ValueError:
                    continue
                inhalt = (eintrag.get("message") or {}).get("content")
                for teil in inhalt if isinstance(inhalt, list) else []:
                    if not isinstance(teil, dict) or eintrag.get("isSidechain"):
                        continue
                    if teil.get("type") == "tool_use":
                        name = str(teil.get("name"))
                        if phase and name in belege.DATEIWERKZEUGE:
                            abschnitte[phase].append((aufrufe, zeichen))
                            phase = None  # from here on it is working
                        elif phase:
                            aufrufe += 1
                            offen[teil.get("id")] = _art(name, teil.get("input") or {})
                    elif teil.get("type") == "tool_result":
                        n = _laenge(teil.get("content"))
                        gesamt += n
                        art = offen.pop(teil.get("tool_use_id"), None)
                        if art and phase:
                            zeichen[art] += n

    print(f"Exploration before the first change, {gesamt / 1e6:.0f} million characters of results in the main sessions")
    for phase, liste in abschnitte.items():
        summe = sum((z for _, z in liste), Counter())
        alles = sum(summe.values())
        print()
        print(f"{phase}: {len(liste)} sections that end with a change")
        print(
            f"  median {_median([a for a, _ in liste])} calls and {_median([sum(z.values()) for _, z in liste])} "
            f"characters, together {_anteil(alles, gesamt)} of all results"
        )
        for art, n in summe.most_common():
            mit = sum(bool(z[art]) for _, z in liste)
            mitte = _median([z[art] for _, z in liste if z[art]])
            print(f"  {art:24} {_anteil(n, alles):>7}  in {mit} sections, there {mitte} characters in the median")


def _ergebnisse(datei):
    """(Tool, input, characters) per tool result of a record file."""
    offen = {}
    try:
        zeilen = datei.read_bytes().splitlines()
    except OSError:
        return
    for zeile in zeilen:
        if b'"tool_use"' not in zeile and b'"tool_result"' not in zeile:
            continue
        try:
            inhalt = (json.loads(zeile).get("message") or {}).get("content")
        except ValueError:
            continue
        for teil in inhalt if isinstance(inhalt, list) else []:
            if not isinstance(teil, dict):
                continue
            if teil.get("type") == "tool_use":
                offen[teil.get("id")] = (str(teil.get("name")), teil.get("input") or {})
            elif teil.get("type") == "tool_result" and teil.get("tool_use_id") in offen:
                yield (*offen.pop(teil["tool_use_id"]), _laenge(teil.get("content")))


def subagenten_rueckschau(ordner):
    """What subagents pull into their context: share of the total, what for, and what someone had already read.

    A subagent starts without the context of the session and explores the project anew. What it reads in notes can be
    replaced by the project status, what it searches in code can be shortened by the code map.
    """
    wurzel = Path(ordner).expanduser()
    haupt = sub = lesen = doppelt = sitzungen = 0
    arten, groessen, notizen = Counter(), [], []
    for hauptdatei in sorted(wurzel.glob("*/*.jsonl")):
        gelesen = set()
        for name, eingabe, n in _ergebnisse(hauptdatei):
            haupt += n
            if name == "Read":
                gelesen.add(str(eingabe.get("file_path")))
        kinder = sorted((hauptdatei.parent / hauptdatei.stem).rglob("*.jsonl"))
        sitzungen += bool(kinder)
        for kind in kinder:
            eigene, je_art = set(), Counter()
            for name, eingabe, n in _ergebnisse(kind):
                je_art[_art(name, eingabe)] += n
                if name == "Read":
                    pfad = str(eingabe.get("file_path"))
                    lesen += n
                    doppelt += n * (pfad in gelesen and pfad not in eigene)
                    eigene.add(pfad)
            gelesen |= eigene  # from now on the siblings know these files too
            arten += je_art
            groessen.append(sum(je_art.values()))
            if je_art["Notes and docs"]:
                notizen.append(je_art["Notes and docs"])
    sub = sum(groessen)
    print(
        f"Result text: main sessions {haupt / 1e6:.0f} million characters, subagents {sub / 1e6:.0f} million "
        f"({_anteil(sub, haupt + sub)})"
    )
    if not groessen:
        return
    groessen.sort()
    print(
        f"{len(groessen)} subagents in {sitzungen} sessions, {_median(groessen)} characters per subagent in the "
        f"median, 90 % up to {groessen[int(len(groessen) * 0.9)]}"
    )
    for art, n in arten.most_common():
        print(f"  {art:24} {_anteil(n, sub):>7}")
    print(
        f"{len(notizen)} subagents read notes or docs, {_median(notizen)} characters in the median: "
        "the project status can partly replace that"
    )
    print(
        f"Read in subagents: {lesen / 1e6:.1f} million characters, {_anteil(doppelt, lesen)} of them files "
        "that someone in the same session had already read"
    )


def _auftrag(datei):
    """(Task text, working folder) of a subagent: its first message."""
    try:
        with datei.open("rb") as f:
            for zeile in f:
                eintrag = json.loads(zeile)
                inhalt = (eintrag.get("message") or {}).get("content")
                if eintrag.get("type") == "user" and inhalt:
                    if isinstance(inhalt, list):
                        inhalt = " ".join(str(t.get("text", "")) for t in inhalt if isinstance(t, dict))
                    return str(inhalt), eintrag.get("cwd")
    except (OSError, ValueError, AttributeError):
        pass
    return "", None


def auftrag_rueckschau(ordner, umzug=()):
    """Does the code map for the task hit the files the subagent then really read?

    Takes every subagent of the history whose project still exists and is too large for the full code map, selects the
    files for its task from today's state of the project and compares them with what it read or changed. Files that
    the task itself names do not count: nobody had to search for those.
    umzug: pairs (old folder, new folder) for projects that have moved since.
    """
    import lageplan

    projekte, zeilen, fehlt, klein = {}, [], 0, 0
    for kind in sorted(Path(ordner).expanduser().glob("*/*/subagents/**/*.jsonl")):
        auftrag, cwd = _auftrag(kind)
        cwd = re.split(r"[\\/](?:\.claude[\\/])?\.?worktrees[\\/]", cwd or "")[0]  # worktree: take the main project
        for alt, neu in umzug:
            if cwd.lower().startswith(alt.lower()):
                cwd = neu
        if not cwd or not Path(cwd).is_dir():
            fehlt += 1
            continue
        if cwd not in projekte:
            pfade = lageplan.dateien(cwd)
            gross = len(pfade) >= lageplan.AB and not lageplan.passt_ganz(pfade)
            projekte[cwd] = (pfade, *lageplan.lies(cwd, pfade, mit_inhalt=True)) if gross else None
        if not projekte[cwd]:
            klein += 1
            continue
        pfade = projekte[cwd][0]
        klein_zu_pfad = {p.lower(): p for p in pfade}
        gesucht = set()
        for name, eingabe, _ in _ergebnisse(kind):
            if name in ("Read", "Edit"):
                # Compare from the end: subagents often work in worktrees that no longer exist today
                teile = str(eingabe.get("file_path")).replace(BACKSLASH, "/").lower().split("/")
                gesucht |= {klein_zu_pfad.get("/".join(teile[i:])) for i in range(1, len(teile))}
        gesucht -= {None, *lageplan.genannte(pfade, auftrag)}
        if gesucht:
            gewaehlt = set(lageplan.waehle(*projekte[cwd], auftrag)[0])
            zeilen.append((len(gewaehlt & gesucht), len(gewaehlt), len(gesucht), len(pfade)))
    print(f"{fehlt} subagents without a project folder today, {klein} in projects with a full code map or none")
    if not zeilen:
        return
    n = len(zeilen)
    print(f"{n} subagents in large projects that read or changed code their task did not name:")
    print(f"  selected files in the median {_median([g for _, g, _, _ in zeilen])}", end="")
    print(f", files they searched for {_median([s for *_, s, _ in zeilen])}")
    print(f"  at least one searched file selected: {_anteil(sum(t > 0 for t, *_ in zeilen), n)}")
    print(f"  share of the searched files that were selected: {sum(t / s for t, _, s, _ in zeilen) / n:.0%}")
    print(f"  for comparison, random selection of the same size: {sum(g / p for _, g, _, p in zeilen) / n:.0%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ordner", default="~/.claude/projects")
    parser.add_argument("--alle", action="store_true", help="show all findings instead of the 40 most frequent")
    parser.add_argument("--belege", action="store_true", help="check the final messages instead of the commands")
    parser.add_argument("--kontext", action="store_true", help="show where the context goes")
    parser.add_argument("--erkundung", action="store_true", help="show what is read before the first change")
    parser.add_argument("--subagenten", action="store_true", help="show what subagents pull into the context")
    parser.add_argument("--auftrag", action="store_true", help="check whether the code map for the task hits")
    parser.add_argument("--umzug", action="append", default=[], metavar="OLD=NEW", help="a project has moved")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    for gewaehlt, lauf in (
        (args.belege, belege_rueckschau),
        (args.kontext, kontext_rueckschau),
        (args.erkundung, erkundung_rueckschau),
        (args.subagenten, subagenten_rueckschau),
    ):
        if gewaehlt:
            lauf(args.ordner)
            return
    if args.auftrag:
        auftrag_rueckschau(args.ordner, [u.split("=", 1) for u in args.umzug])
        return
    bauaufsicht.SCHRANKEN = [s for s in bauaufsicht.SCHRANKEN if s is not schranke_geheimnisse]
    schranke_loeschen.FEHLENDES_IST_HARMLOS = False  # targets are only missing here because they were deleted long ago

    gesamt, tage = 0, set()
    befunde = Counter()
    je_schranke = Counter()
    unklar = 0
    for tag, werkzeug, befehl, cwd in befehle(args.ordner):
        gesamt += 1
        tage.add(tag)
        try:
            befund = bauaufsicht.entscheide({"tool_name": werkzeug, "tool_input": {"command": befehl}, "cwd": cwd})
        except Exception as fehler:  # a crash here would be a block in the hook: show it instead of aborting
            befund = {"urteil": "absturz", "schranke": type(fehler).__name__, "grund": str(fehler)}
        if befund and UNKLAR in befund["grund"]:
            unklar += 1
        elif befund:
            befunde[(befund["urteil"], befund["schranke"], befund["grund"], befehl)] += 1
            je_schranke[(befund["schranke"], befund["urteil"])] += 1

    treffer = sum(befunde.values())
    print(f"{gesamt} commands on {len(tage)} days")
    print(f"{treffer} findings, that is {treffer / max(len(tage), 1):.1f} per day ({len(befunde)} different ones)")
    for (schranke, urteil), anzahl in sorted(je_schranke.items()):
        print(f"  {schranke}: {anzahl}x {urteil}")
    print(f"{unklar} more cannot be judged: the folder or branch no longer exists today")
    print()
    for (urteil, schranke, grund, befehl), anzahl in befunde.most_common(None if args.alle else 40):
        kurz = " ".join(befehl.split())
        print(f"{anzahl}x {urteil} [{schranke}] {grund}\n    {kurz[:300]}")


if __name__ == "__main__":
    main()
