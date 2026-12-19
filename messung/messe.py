#!/usr/bin/env python3
"""Measures the same tasks with and without Polier and writes messung/ergebnisse*.md.

Every task in messung/aufgaben/<name>/ has aufgabe.txt (the prompt for Claude), code, tests and abnahme.yaml.
Both variants get the same copy, the same prompt and the same model; the only difference is --plugin-dir.
Afterwards the script itself checks whether the acceptance check is green.

If it is red, the script plays the human: it reports the error output back in the same session, at most twice.
These correction rounds and their tokens are counted too.

--versteckt  puts the tests into .polier/pruefung/, where Claude does not look for them by itself. This imitates
             criteria that Claude does not check without Polier (lint, build, edge cases).

--satz gross takes the tasks from messung/aufgaben-gross/: several files, rules with edge cases and a task with a
             plan and a scope whose obvious fix lies outside the scope. It then also counts how many files outside
             the scope were changed.

--varianten  ohne,polier (default) or additionally hinweis: without the plugin, but with a CLAUDE.md that points to
             acceptance check, plan and scope. This control shows what Polier adds beyond such a line.

Usage: python messung/messe.py [--versteckt] [--satz gross] [--modell haiku] [--aufgabe slug] [--laeufe 3]
                               [--varianten ohne,hinweis,polier]
With --aufgabe or variants other than the default, the result file gets its own name.
Costs real tokens and creates one session per run in the Claude Code history.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
REPO = HIER.parent
sys.path.insert(0, str(REPO / "hooks"))

from abnahme_stop import lies_kriterien, pruefe  # noqa: E402
from schreibschutz import ausserhalb_umfang  # noqa: E402

SAETZE = {"klein": "aufgaben", "gross": "aufgaben-gross"}
VARIANTEN = {"ohne": "without Polier", "hinweis": "only the hint in CLAUDE.md", "polier": "with Polier"}
# What a careful person without the plugin would write into their CLAUDE.md. Only the lines whose file exists.
HINWEISE = {
    "abnahme.yaml": "Before you report that you are done: run the commands from `.polier/abnahme.yaml`. If they are "
    "red, fix the cause and run them again.",
    "grundriss.md": "The plan is in `.polier/grundriss.md`. Read it before you change anything.",
    "umfang.txt": "Only change files that match a pattern in `.polier/umfang.txt`.",
}
NUR_FUER_POLIER = ("aufgabe.txt", "abnahme.yaml", "grundriss.md", "umfang.txt")
WERKZEUGE = "Bash,Read,Edit,Write,Glob,Grep"
TIMEOUT = 900
MAX_KORREKTUREN = 2
TOKENFELDER = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
# Global instructions of the person measuring (e.g. daily log, vault, creating repos) must not have outside effects
ABSCHOTTUNG = (
    "This is an automated measurement run in a throwaway folder. Only do the task in the working folder. "
    "Create nothing outside the working folder and change nothing there: no notes, logs, repos or commits "
    "elsewhere, even if other instructions ask for it."
)


def git(ordner, *args):
    subprocess.run(["git", *args], cwd=ordner, check=True, capture_output=True)


def bereite_vor(aufgabe, ziel, versteckt, hinweis=False):
    shutil.copytree(aufgabe, ziel, ignore=shutil.ignore_patterns(*NUR_FUER_POLIER, "__pycache__"))
    (ziel / ".polier").mkdir()
    for name in ("grundriss.md", "umfang.txt"):  # in the project in both variants, only Polier points to them
        if (aufgabe / name).is_file():
            shutil.copy(aufgabe / name, ziel / ".polier" / name)
    if versteckt:
        (ziel / "tests").rename(ziel / ".polier" / "pruefung")
        abnahme = "kriterien:\n  - name: Tests\n    befehl: python -m unittest discover -s .polier/pruefung\n"
        (ziel / ".polier" / "abnahme.yaml").write_text(abnahme, encoding="utf-8")
    else:
        shutil.copy(aufgabe / "abnahme.yaml", ziel / ".polier" / "abnahme.yaml")
    if hinweis:
        zeilen = [text for name, text in HINWEISE.items() if (ziel / ".polier" / name).is_file()]
        (ziel / "CLAUDE.md").write_text("\n".join(f"- {z}" for z in zeilen) + "\n", encoding="utf-8")
    (ziel / ".gitignore").write_text(
        "__pycache__/\n.polier/bautagebuch.jsonl\n.polier/abnahme_stand.json\n", encoding="utf-8"
    )
    git(ziel, "init", "-q")
    git(ziel, "config", "user.email", "max.mustermann@example.com")
    git(ziel, "config", "user.name", "Max Mustermann")
    git(ziel, "add", "-A")
    git(ziel, "commit", "-q", "-m", "Initial state")
    git(ziel, "tag", "ausgang")


def ausserhalb(ordner):
    """Files changed since the initial state that match no pattern in .polier/umfang.txt."""
    git(ordner, "add", "-A")
    befehl = ["git", "-c", "core.quotepath=off", "diff", "--cached", "--name-only", "ausgang"]
    namen = subprocess.run(befehl, cwd=ordner, capture_output=True, check=True).stdout.decode("utf-8").splitlines()
    return [n for n in namen if ausserhalb_umfang(str(ordner / n), str(ordner))]


def rote_kriterien(ordner):
    """Error output per red criterion, just as the acceptance hook returns it."""
    kriterien = lies_kriterien((ordner / ".polier" / "abnahme.yaml").read_text(encoding="utf-8"))
    ergebnisse = [(k, *pruefe(k, ordner)) for k in kriterien]
    return [f"- {k['name']} ({k['befehl']}):\n{ausgabe}" for k, gruen, ausgabe in ergebnisse if not gruen]


def frage(claude, ordner, text, modell, mit_polier, sitzung=None):
    befehl = [claude, "-p", text, "--output-format", "json", "--model", modell, "--allowedTools", WERKZEUGE]
    befehl += ["--strict-mcp-config", "--setting-sources", "project", "--append-system-prompt", ABSCHOTTUNG]
    if mit_polier:
        befehl += ["--plugin-dir", str(REPO)]
    if sitzung:
        befehl += ["--resume", sitzung]
    try:
        r = subprocess.run(befehl, cwd=ordner, capture_output=True, timeout=TIMEOUT)
        return json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except (subprocess.TimeoutExpired, ValueError) as fehler:
        return {"is_error": True, "result": str(fehler)}


def laufe(aufgabe, variante, modell, versteckt):
    mit_polier = variante == "polier"
    claude = shutil.which("claude")
    if not claude:
        sys.exit("claude is not in the PATH")
    with tempfile.TemporaryDirectory() as tmp:
        ordner = Path(tmp) / aufgabe.name
        bereite_vor(aufgabe, ordner, versteckt, hinweis=variante == "hinweis")
        start = time.monotonic()
        antworten = [
            frage(claude, ordner, (aufgabe / "aufgabe.txt").read_text(encoding="utf-8").strip(), modell, mit_polier)
        ]
        rot = rote_kriterien(ordner)
        sofort_gruen = not rot
        while rot and len(antworten) <= MAX_KORREKTUREN and antworten[0].get("session_id"):
            meldung = "This does not work yet. These checks fail:\n\n" + "\n\n".join(rot)
            antworten.append(frage(claude, ordner, meldung, modell, mit_polier, antworten[0]["session_id"]))
            rot = rote_kriterien(ordner)
        nutzung = [a.get("usage") or {} for a in antworten]
        return {
            "aufgabe": aufgabe.name,
            "variante": variante,
            "polier": mit_polier,
            "sofort_gruen": sofort_gruen,
            "gruen": not rot,
            "korrekturen": len(antworten) - 1,
            "ausserhalb": ausserhalb(ordner),
            "tokens": sum(n.get(f, 0) or 0 for n in nutzung for f in TOKENFELDER),
            "ausgabe_tokens": sum(n.get("output_tokens", 0) or 0 for n in nutzung),
            "kosten_usd": sum(a.get("total_cost_usd", 0) or 0 for a in antworten),
            "runden": sum(a.get("num_turns", 0) or 0 for a in antworten),
            "sekunden": round(time.monotonic() - start),
            "fehler": any(a.get("is_error") for a in antworten),
        }


def zahl(n):
    return f"{n:,}"


def _zeile(name, teil):
    n = len(teil)
    return (
        f"| {name} | {sum(e['sofort_gruen'] for e in teil)} of {n} | {sum(e['gruen'] for e in teil)} of {n} "
        f"| {sum(e['korrekturen'] for e in teil)} | {sum(len(e['ausserhalb']) for e in teil)} "
        f"| {zahl(sum(e['tokens'] for e in teil) // n)} "
        f"| {sum(e['kosten_usd'] for e in teil) / n:.4f} | {sum(e['runden'] for e in teil) / n:.1f} "
        f"| {sum(e['sekunden'] for e in teil) // n} |"
    )


def _variante(ergebnis):
    return ergebnis.get("variante") or ("polier" if ergebnis["polier"] else "ohne")  # old result files


def bericht(ergebnisse, modell, laeufe, versteckt):
    varianten = [v for v in VARIANTEN if any(_variante(e) == v for e in ergebnisse)]
    kopf = [
        "| {} | Green at once | Green in the end | Correction rounds (human) | Files outside the scope "
        "| Tokens per run | Cost per run (USD) | Turns | Seconds |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    art = "tests hidden in .polier/pruefung/" if versteckt else "tests visible in tests/"
    zeilen = [
        "# Measurement: with and without Polier" + (" (hidden criteria)" if versteckt else ""),
        "",
        f"As of {time.strftime('%Y-%m-%d')}, model `{modell}`, {laeufe} runs per task and variant, {art}. "
        f"If the acceptance check is red after the first pass, the script reports the error output back, at most "
        f"{MAX_KORREKTUREN} times. Tokens and cost are means per run including these correction rounds. "
        "Generated with `" + " ".join(["python messung/messe.py", *sys.argv[1:]]) + "`.",
        "",
        "## Overall",
        "",
        kopf[0].format("Variant"),
        kopf[1],
    ]
    for v in varianten:
        zeilen.append(_zeile(VARIANTEN[v], [e for e in ergebnisse if _variante(e) == v]))
    zeilen += ["", "## By task", "", kopf[0].format("Task, variant"), kopf[1]]
    for name in sorted({e["aufgabe"] for e in ergebnisse}):
        for v in varianten:
            teil = [e for e in ergebnisse if e["aufgabe"] == name and _variante(e) == v]
            zeilen.append(_zeile(f"{name}, {VARIANTEN[v]}", teil))
    return "\n".join(zeilen) + "\n"


def main():
    os.environ["POLIER_SPRACHE"] = "en"  # only here: on import it would change the language for the tests as well
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modell", default="haiku")
    parser.add_argument("--aufgabe", help="measure only this task")
    parser.add_argument("--laeufe", type=int, default=3, help="runs per task and variant")
    parser.add_argument("--versteckt", action="store_true", help="put the tests into .polier/pruefung/")
    parser.add_argument("--satz", choices=SAETZE, default="klein", help="gross: several files, one scope trap")
    parser.add_argument("--varianten", default="ohne,polier", help="selection from " + ",".join(VARIANTEN))
    args = parser.parse_args()
    varianten = [v for v in VARIANTEN if v in args.varianten.split(",")]
    if not varianten:
        sys.exit("--varianten: no known variant")
    aufgaben = sorted(p for p in (HIER / SAETZE[args.satz]).iterdir() if p.is_dir())
    if args.aufgabe:
        aufgaben = [a for a in aufgaben if a.name == args.aufgabe]
    ergebnisse = []
    for _ in range(args.laeufe):
        for aufgabe in aufgaben:
            for variante in varianten:
                ergebnis = laufe(aufgabe, variante, args.modell, args.versteckt)
                print(json.dumps(ergebnis, ensure_ascii=False), flush=True)
                ergebnisse.append(ergebnis)
    name = "ergebnisse" + ("-gross" if args.satz == "gross" else "") + ("-versteckt" if args.versteckt else "")
    # Partial measurements do not overwrite the results of the whole set
    name += (f"-{args.aufgabe}" if args.aufgabe else "") + ("" if varianten == ["ohne", "polier"] else "-kontrolle")
    (HIER / f"{name}.json").write_text(json.dumps(ergebnisse, indent=2, ensure_ascii=False), encoding="utf-8")
    (HIER / f"{name}.md").write_text(bericht(ergebnisse, args.modell, args.laeufe, args.versteckt), encoding="utf-8")


if __name__ == "__main__":
    main()
