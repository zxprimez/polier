#!/usr/bin/env python3
"""Grundlast: woraus die erste Anfrage einer Sitzung besteht und woher es kommt.

Was in der ersten Anfrage steht, schickt Claude Code bei jeder weiteren wieder mit: Systemtext, Werkzeugschemata,
die Listen der Skills, Agenten und nachladbaren Werkzeuge, Anleitungen der MCP-Server, eigene Anweisungsdateien
und den Kontext aus Hooks. Die Sitzungsprotokolle halten diese Anfrage ganz fest. Das Skript teilt ihren Text nach
Herkunft auf (Claude Code selbst, je Plugin, je Verbinder oder Server, eigene Anweisungen, Polier) und rechnet die
Zeichen über die gemessenen Tokens der Anfrage in Tokens um. Abgeschaltet wird nichts: Der Bericht zeigt, was ein
Plugin oder Verbinder je Anfrage kostet. Lokal, ohne Netz, kostet keine Tokens.

Aufruf: python messung/grundlast.py [--ordner ~/.claude/projects] [--tage 14] [--messlaeufe]
"""

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

FELDER = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
SELBST, EIGEN, POLIER = "Claude Code selbst", "eigene Anweisungen", "polier"  # wie das Plugin in den Listen heißt
OHNE_PLUGIN, HOOKS, AUFTRAG = "ohne Plugin (eingebaut oder eigene)", "andere Hooks", "Auftrag und Verlauf"
KLEIN = 200  # Tokens, unter denen eine Herkunft nur in der Sammelzeile steht
# (Muster, Bestandteil): Ein Abschnitt reicht bis zur nächsten Marke.
# shortcut: Wortlaut von Claude Code. Ändert er sich, landet der Abschnitt bei "Systemhinweise" oder beim Auftrag,
# die Summe stimmt weiter.
MARKEN = [
    (r"</system-reminder>", "Auftrag"),
    (r"<system-reminder>", "Systemhinweise"),
    (r"(?:SessionStart|SubagentStart|UserPromptSubmit)(?::\w+)? hook [^\n:]{0,40}:", "Hook-Kontext"),
    (r"^# Environment$", "Systemhinweise"),
    (r"The following deferred tools are", "nachladbare Werkzeuge"),
    (r"The following MCP servers (?:require authentication|are still connecting)", "Systemhinweise"),
    (r"^# MCP Server Instructions$", "MCP-Anleitung"),
    (r"^# Artifact tool instructions$", "Systemhinweise"),
    (r"The following skills are available", "Skill-Liste"),
    (r"Available agent types", "Agenten-Liste"),
    (r"Codebase and user instructions are shown below", "Systemhinweise"),
    (r"Contents of [^\n]+", "Anweisungsdateien"),
    (r"As you answer the user's questions", "Systemhinweise"),
    (r"Attribution for git commits", "Systemhinweise"),
]
MUSTER = re.compile("|".join(f"(?P<m{i}>{m})" for i, (m, _) in enumerate(MARKEN)), re.MULTILINE)
VERBINDER = re.compile(r'^## (\S+)\nThis connector is named "([^"\n]+)"', re.MULTILINE)
SERVER = re.compile(r"\bmcp__(.+?)__")


KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22}")
ANHANG = 1.5  # ab diesem Vielfachen der üblichen Zeichen je Token trägt die erste Anfrage einen großen Anhang


def quelle(server):
    """Herkunft eines MCP-Servers: bei einem Plugin-Server das Plugin, sonst der Server selbst."""
    if server.startswith(("plugin_", "plugin:")):
        return re.split("[_:]", server[7:])[0]  # shortcut: ein Plugin mit "_" im Namen wird dort abgeschnitten
    return server


def anzeige(herkunft, namen):
    """Verbinder stehen mit ihrer Kennung im Protokoll. Den Namen nennt nur die Anleitung, nicht in jeder Sitzung."""
    if herkunft in namen:
        return f"Verbinder {namen[herkunft]}"
    return f"Verbinder {herkunft[:8]}" if KENNUNG.fullmatch(herkunft) else herkunft


def zerlege(text, teile, bekannt):
    """Zählt die Zeichen eines Textblocks nach (Herkunft, Bestandteil) in teile."""
    stellen = [(t.start(), t.lastgroup) for t in MUSTER.finditer(text)]
    teile[AUFTRAG, "Auftrag"] += stellen[0][0] if stellen else len(text)
    for nr, (ab, gruppe) in enumerate(stellen):
        stueck = text[ab : stellen[nr + 1][0] if nr + 1 < len(stellen) else len(text)]
        teil = MARKEN[int(gruppe[1:])][1]
        if teil == "Auftrag":
            wo = stueck.find("Lageplan von Polier")  # der Lageplan, den Polier an einen Auftrag hängt
            wo = len(stueck) if wo < 0 else wo
            teile[AUFTRAG, teil] += wo
            teile[POLIER, "Lageplan zum Auftrag"] += len(stueck) - wo
        elif teil == "Hook-Kontext":
            teile[POLIER if "polier" in stueck.lower() else HOOKS, teil] += len(stueck)
        elif teil == "Anweisungsdateien":
            teile[EIGEN, teil] += len(stueck)
        elif teil in ("MCP-Anleitung", "Skill-Liste", "Agenten-Liste", "nachladbare Werkzeuge"):
            wer = SELBST  # die Zeilen vor dem ersten Eintrag sind der Kopf von Claude Code
            for zeile in stueck.splitlines(keepends=True):
                if teil == "MCP-Anleitung":
                    name = zeile[3:].strip() if zeile.startswith("## ") else ""
                    if name.replace(":", "_") in bekannt:  # sonst ist es eine Überschrift im Text der Anleitung
                        wer = quelle(name)
                elif teil == "nachladbare Werkzeuge":
                    wer = quelle(zeile.split("__")[1]) if zeile.startswith("mcp__") else SELBST
                elif zeile.startswith("- "):
                    name = zeile[2:].split(" ")[0].rstrip(":")
                    wer = name.split(":")[0] if ":" in name else OHNE_PLUGIN
                teile[wer, teil] += len(zeile)
        else:
            teile[SELBST, teil] += len(stueck)


def lies(datei):
    """Die erste Anfrage eines Protokolls: Tokens, Arbeitsordner, Starttag und Zeichen je (Herkunft, Bestandteil)."""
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
    # "keep" heißt: Die Anfrage setzt eine frühere fort und steht nicht ganz im Protokoll.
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
    teile = Counter({(AUFTRAG, "Auftrag"): rest})
    teile[SELBST, "Systemtext"] = sum(len(b.get("text", "")) for b in form.get("system") or [] if isinstance(b, dict))
    for name, n in werkzeuge:
        teile[quelle(name.split("__")[1]) if name.startswith("mcp__") else SELBST, "Werkzeugschemata"] += n
    for text in texte:
        zerlege(text, teile, bekannt)
    return {"tokens": tokens, "ordner": ordner, "tag": tag, "teile": teile, "namen": dict(VERBINDER.findall(alles))}


def messlauf(ordner):
    """Ob eine Sitzung in einem Temp-Ordner lief: Messläufe (messung/messe.py) und Tests, keine echte Arbeit."""
    return bool({"temp", "tmp"} & {p.lower() for p in Path(ordner).parts})


def median(werte):
    return sorted(werte)[len(werte) // 2] if werte else 0


def bericht(anfragen):
    """Der Bericht als Text. Tokens je Posten: Anteil an den Zeichen aller Sitzungen mal Median der ersten Anfrage."""
    # Ein Bild oder großer Anhang im ersten Auftrag hat ein Vielfaches an Zeichen je Token und würde alle Anteile
    # verzerren. Solche Sitzungen bleiben außen vor.
    je_token = median([sum(a["teile"].values()) / a["tokens"] for a in anfragen])
    alle, anfragen = len(anfragen), [a for a in anfragen if sum(a["teile"].values()) / a["tokens"] <= ANHANG * je_token]
    namen = {kennung: name for a in anfragen for kennung, name in a["namen"].items()}
    mitte = median([a["tokens"] for a in anfragen])
    summe = sum((a["teile"] for a in anfragen), Counter())
    zeichen = max(1, sum(summe.values()))
    tsd = lambda n: n / zeichen * mitte / 1e3  # noqa: E731
    zeilen = [
        f"Grundlast: {len(anfragen)} Sitzungen, erste Anfrage im Median {mitte / 1e3:.1f} Tsd. Tokens. "
        "Claude Code schickt das bei jeder Anfrage wieder mit.",
        f"Umgerechnet aus Zeichen ({je_token:.1f} je Token), die Zahlen sind Näherungen. "
        f"{alle - len(anfragen)} Sitzungen mit großem Anhang im ersten Auftrag sind nicht dabei.",
        "",
        "Nach Herkunft (Tsd. Tokens je Anfrage):",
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
        zeilen.append(f"  {f'{len(kleine)} weitere unter {KLEIN} Tokens':36} {tsd(sum(n for _, n in kleine)):>6.1f}")
    zeilen += ["", "Nach Bestandteil:"]
    je_teil = Counter()
    for (_, teil), n in summe.items():
        je_teil[teil] += n
    zeilen += [
        f"  {teil:36} {tsd(n):>6.1f}  {n / zeichen:>6.1%}" for teil, n in je_teil.most_common() if tsd(n) >= 0.05
    ]
    zeilen += [
        "",
        "Abschalten kannst du Plugins (/plugin), Verbinder und MCP-Server. Die Zeilen 'Claude Code selbst' und "
        "'Auftrag und Verlauf' bleiben.",
    ]
    return "\n".join(zeilen)


def auswertung(historie, tage=14, messlaeufe=False):
    wurzel = Path(historie).expanduser()
    ab = time.time() - tage * 86400 if tage else 0
    # Das Änderungsdatum der Datei reicht nicht: Die App fasst auch alte Sitzungen wieder an. Es zählt der Starttag.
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
        seit = f", gestartet seit {ab_tag}" if tage else ""
        return f"Keine Sitzung mit festgehaltener erster Anfrage in {wurzel}{seit}."
    je_typ = {}
    for datei, anfrage in gelesen(wurzel.glob("*/*/subagents/**/*.jsonl")):
        try:
            typ = json.loads(datei.with_suffix(".meta.json").read_bytes()).get("agentType")
        except (OSError, ValueError):
            typ = None
        je_typ.setdefault(str(typ or "unbekannt"), []).append(anfrage["tokens"])
    zeilen = [f"Sitzungen, gestartet seit {ab_tag}." if tage else "Alle Sitzungen der Historie.", bericht(haupt)]
    if je_typ:
        zeilen += ["", "Subagenten beim Start (Median in Tsd. Tokens, Anzahl):"]
        for typ, werte in sorted(je_typ.items(), key=lambda paar: -len(paar[1]))[:10]:
            zeilen.append(f"  {typ[:36]:36} {median(werte) / 1e3:>6.1f}  {len(werte):>4}")
    return "\n".join(zeilen)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ordner", default="~/.claude/projects")
    parser.add_argument("--tage", type=int, default=14, help="nur die letzten n Tage, 0 = alles")
    parser.add_argument("--messlaeufe", action="store_true", help="statt der echten Sitzungen die in Temp-Ordnern")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(auswertung(args.ordner, args.tage, args.messlaeufe))


if __name__ == "__main__":
    main()
