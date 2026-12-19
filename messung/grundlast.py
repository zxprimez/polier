#!/usr/bin/env python3
"""Base load: what the first request of a session consists of and where it comes from.

Whatever is in the first request, Claude Code sends again with every further one: system text, tool schemas, the
lists of skills, agents and deferred tools, instructions from MCP servers, your own instruction files and the context
from hooks. The session records hold this request in full. The script splits its text by origin (Claude Code itself,
per plugin, per connector or server, own instructions, Polier) and converts the characters into tokens using the
measured tokens of the request. Nothing is switched off: the report shows what a plugin or connector costs per
request. Local, no network, costs no tokens.

Usage: python messung/grundlast.py [--ordner ~/.claude/projects] [--tage 14] [--messlaeufe]
"""

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

FELDER = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
SELBST, EIGEN, POLIER = "Claude Code itself", "own instructions", "polier"  # the plugin's name in the lists
OHNE_PLUGIN, HOOKS, AUFTRAG = "no plugin (built in or your own)", "other hooks", "prompt and history"
KLEIN = 200  # tokens below which an origin only appears in the collective line
# (pattern, component): a section reaches to the next marker.
# shortcut: Claude Code's wording. If it changes, the section ends up under "system reminders" or the prompt, the
# total is still right.
MARKEN = [
    (r"</system-reminder>", "prompt"),
    (r"<system-reminder>", "system reminders"),
    (r"(?:SessionStart|SubagentStart|UserPromptSubmit)(?::\w+)? hook [^\n:]{0,40}:", "hook context"),
    (r"^# Environment$", "system reminders"),
    (r"The following deferred tools are", "deferred tools"),
    (r"The following MCP servers (?:require authentication|are still connecting)", "system reminders"),
    (r"^# MCP Server Instructions$", "MCP instructions"),
    (r"^# Artifact tool instructions$", "system reminders"),
    (r"The following skills are available", "skill list"),
    (r"Available agent types", "agent list"),
    (r"Codebase and user instructions are shown below", "system reminders"),
    (r"Contents of [^\n]+", "instruction files"),
    (r"As you answer the user's questions", "system reminders"),
    (r"Attribution for git commits", "system reminders"),
]
MUSTER = re.compile("|".join(f"(?P<m{i}>{m})" for i, (m, _) in enumerate(MARKEN)), re.MULTILINE)
VERBINDER = re.compile(r'^## (\S+)\nThis connector is named "([^"\n]+)"', re.MULTILINE)
SERVER = re.compile(r"\bmcp__(.+?)__")


KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22}")
ANHANG = 1.5  # from this multiple of the usual characters per token on, the first request carries a large attachment


def quelle(server):
    """Origin of an MCP server: for a plugin's server the plugin, otherwise the server itself."""
    if server.startswith(("plugin_", "plugin:")):
        return re.split("[_:]", server[7:])[0]  # shortcut: a plugin with "_" in its name is cut off there
    return server


def anzeige(herkunft, namen):
    """Connectors appear in the record by their ID. Only the instructions give the name, and not in every session."""
    if herkunft in namen:
        return f"Connector {namen[herkunft]}"
    return f"Connector {herkunft[:8]}" if KENNUNG.fullmatch(herkunft) else herkunft


def zerlege(text, teile, bekannt):
    """Counts the characters of a text block by (origin, component) into teile."""
    stellen = [(t.start(), t.lastgroup) for t in MUSTER.finditer(text)]
    teile[AUFTRAG, "prompt"] += stellen[0][0] if stellen else len(text)
    for nr, (ab, gruppe) in enumerate(stellen):
        stueck = text[ab : stellen[nr + 1][0] if nr + 1 < len(stellen) else len(text)]
        teil = MARKEN[int(gruppe[1:])][1]
        if teil == "prompt":
            # the code map Polier appends to a prompt, in either language
            marke = re.search(r"Lageplan von Polier|Code map from Polier", stueck)
            wo = marke.start() if marke else len(stueck)
            teile[AUFTRAG, teil] += wo
            teile[POLIER, "code map for the task"] += len(stueck) - wo
        elif teil == "hook context":
            teile[POLIER if "polier" in stueck.lower() else HOOKS, teil] += len(stueck)
        elif teil == "instruction files":
            teile[EIGEN, teil] += len(stueck)
        elif teil in ("MCP instructions", "skill list", "agent list", "deferred tools"):
            wer = SELBST  # the lines before the first entry are Claude Code's own header
            for zeile in stueck.splitlines(keepends=True):
                if teil == "MCP instructions":
                    name = zeile[3:].strip() if zeile.startswith("## ") else ""
                    if name.replace(":", "_") in bekannt:  # otherwise it is a heading inside the instructions
                        wer = quelle(name)
                elif teil == "deferred tools":
                    wer = quelle(zeile.split("__")[1]) if zeile.startswith("mcp__") else SELBST
                elif zeile.startswith("- "):
                    name = zeile[2:].split(" ")[0].rstrip(":")
                    wer = name.split(":")[0] if ":" in name else OHNE_PLUGIN
                teile[wer, teil] += len(zeile)
        else:
            teile[SELBST, teil] += len(stueck)


def lies(datei):
    """The first request of a record: tokens, working folder, start day and characters per (origin, component)."""
    formen, bloecke, erste, tokens, ordner, tag = {}, {}, None, 0, "", ""
    try:
        with datei.open("rb") as strom:
            for nr, zeile in enumerate(strom):
                if nr > 4000:
                    break
                if ordner and tag and b'"usage"' not in zeile and b'"api-request' not in zeile:
                    continue
                try:
                    e = json.loads(zeile)
                except ValueError:
                    continue
                art = e.get("type")
                if art == "api-request-shape":
                    formen[e.get("shapeHash")] = e.get("shape") or {}
                elif art == "api-request-blob":
                    bloecke[e.get("hash")] = e.get("message") or {}
                elif art == "api-request":
                    erste = erste or e
                ordner = ordner or str(e.get("cwd") or "")
                tag = tag or str(e.get("timestamp") or "")[:10]
                m = e.get("message") or {}
                u = m.get("usage") if isinstance(m, dict) else None
                if art == "assistant" and isinstance(u, dict) and m.get("model") != "<synthetic>":
                    tokens = sum(u.get(f) or 0 for f in FELDER)
                    break
    except OSError:
        return None
    # "keep" means: the request continues an earlier one and is not fully in the record.
    if not erste or not tokens or erste.get("keep") or erste.get("shapeHash") not in formen:
        return None
    if any(h not in bloecke for h in erste.get("tail") or []):
        return None
    form = formen[erste["shapeHash"]]
    werkzeuge = [(str(w.get("name")), len(json.dumps(w, ensure_ascii=False))) for w in form.get("tools") or []]
    texte, rest = [], 0
    for h in erste.get("tail") or []:
        inhalt = bloecke[h].get("content")
        for b in inhalt if isinstance(inhalt, list) else [{"type": "text", "text": str(inhalt)}]:
            if isinstance(b, dict) and b.get("type") == "text":
                texte.append(b.get("text") or "")
            else:
                rest += len(json.dumps(b, ensure_ascii=False))
    alles = "\n".join(texte)
    bekannt = {n.split("__")[1] for n, _ in werkzeuge if n.startswith("mcp__")} | set(SERVER.findall(alles))
    teile = Counter({(AUFTRAG, "prompt"): rest})
    teile[SELBST, "system text"] = sum(len(b.get("text", "")) for b in form.get("system") or [] if isinstance(b, dict))
    for name, n in werkzeuge:
        teile[quelle(name.split("__")[1]) if name.startswith("mcp__") else SELBST, "tool schemas"] += n
    for text in texte:
        zerlege(text, teile, bekannt)
    return {"tokens": tokens, "ordner": ordner, "tag": tag, "teile": teile, "namen": dict(VERBINDER.findall(alles))}


def messlauf(ordner):
    """Whether a session ran in a temp folder: measurement runs (messung/messe.py) and tests, not real work."""
    return bool({"temp", "tmp"} & {p.lower() for p in Path(ordner).parts})


def median(werte):
    return sorted(werte)[len(werte) // 2] if werte else 0


def bericht(anfragen):
    """The report as text. Tokens per item: share of the characters of all sessions times the median first request."""
    # An image or large attachment in the first prompt has many times the characters per token and would distort all
    # shares. Such sessions are left out.
    je_token = median([sum(a["teile"].values()) / a["tokens"] for a in anfragen])
    alle, anfragen = len(anfragen), [a for a in anfragen if sum(a["teile"].values()) / a["tokens"] <= ANHANG * je_token]
    namen = {kennung: name for a in anfragen for kennung, name in a["namen"].items()}
    mitte = median([a["tokens"] for a in anfragen])
    summe = sum((a["teile"] for a in anfragen), Counter())
    zeichen = max(1, sum(summe.values()))
    tsd = lambda n: n / zeichen * mitte / 1e3  # noqa: E731
    zeilen = [
        f"Base load: {len(anfragen)} sessions, first request {mitte / 1e3:.1f}k tokens in the median. "
        "Claude Code sends this again with every request.",
        f"Converted from characters ({je_token:.1f} per token), the numbers are approximations. "
        f"{alle - len(anfragen)} sessions with a large attachment in the first prompt are left out.",
        "",
        "By origin (thousand tokens per request):",
    ]
    je_herkunft = Counter()
    for (herkunft, _), n in summe.items():
        je_herkunft[herkunft] += n
    klein = lambda h, n: tsd(n) * 1e3 < KLEIN and h != POLIER  # noqa: E731, Polier nennt seinen eigenen Anteil immer
    kleine = [(h, n) for h, n in je_herkunft.items() if klein(h, n)]
    for herkunft, n in je_herkunft.most_common():
        if klein(herkunft, n):
            continue
        woraus = Counter({teil: k for (h, teil), k in summe.items() if h == herkunft}).most_common(3)
        einzeln = ", ".join(f"{teil} {tsd(k):.1f}" for teil, k in woraus if tsd(k) >= 0.05)
        zeilen.append(f"  {anzeige(herkunft, namen)[:36]:36} {tsd(n):>6.1f}  {n / zeichen:>6.1%}  {einzeln}")
    if kleine:
        zeilen.append(f"  {f'{len(kleine)} more below {KLEIN} tokens':36} {tsd(sum(n for _, n in kleine)):>6.1f}")
    zeilen += ["", "By component:"]
    je_teil = Counter()
    for (_, teil), n in summe.items():
        je_teil[teil] += n
    zeilen += [
        f"  {teil:36} {tsd(n):>6.1f}  {n / zeichen:>6.1%}" for teil, n in je_teil.most_common() if tsd(n) >= 0.05
    ]
    zeilen += [
        "",
        "You can switch off plugins (/plugin), connectors and MCP servers. The lines 'Claude Code itself' and "
        "'prompt and history' stay.",
    ]
    return "\n".join(zeilen)


def auswertung(historie, tage=14, messlaeufe=False):
    wurzel = Path(historie).expanduser()
    ab = time.time() - tage * 86400 if tage else 0
    # The file's modification date is not enough: the app also touches old sessions again. The start day counts.
    ab_tag = time.strftime("%Y-%m-%d", time.gmtime(ab)) if tage else ""

    def gelesen(dateien):
        for datei in dateien:
            try:
                frisch = datei.stat().st_mtime >= ab
            except OSError:
                continue
            anfrage = lies(datei) if frisch else None
            if anfrage and anfrage["tag"] >= ab_tag and messlauf(anfrage["ordner"]) == messlaeufe:
                yield datei, anfrage

    haupt = [a for _, a in gelesen(wurzel.glob("*/*.jsonl"))]
    if not haupt:
        seit = f", started since {ab_tag}" if tage else ""
        return f"No session with a recorded first request in {wurzel}{seit}."
    je_typ = {}
    for datei, anfrage in gelesen(wurzel.glob("*/*/subagents/**/*.jsonl")):
        try:
            typ = json.loads(datei.with_suffix(".meta.json").read_bytes()).get("agentType")
        except (OSError, ValueError):
            typ = None
        je_typ.setdefault(str(typ or "unknown"), []).append(anfrage["tokens"])
    zeilen = [f"Sessions started since {ab_tag}." if tage else "All sessions of the history.", bericht(haupt)]
    if je_typ:
        zeilen += ["", "Subagents at the start (median in thousand tokens, count):"]
        for typ, werte in sorted(je_typ.items(), key=lambda paar: -len(paar[1]))[:10]:
            zeilen.append(f"  {typ[:36]:36} {median(werte) / 1e3:>6.1f}  {len(werte):>4}")
    return "\n".join(zeilen)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ordner", default="~/.claude/projects")
    parser.add_argument("--tage", type=int, default=14, help="only the last n days, 0 = everything")
    parser.add_argument("--messlaeufe", action="store_true", help="the sessions in temp folders instead of real ones")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(auswertung(args.ordner, args.tage, args.messlaeufe))


if __name__ == "__main__":
    main()
