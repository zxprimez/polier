#!/usr/bin/env python3
"""Polier sketch: builds a clickable flow as a single HTML file from .polier/skizze.json.

Claude only describes the flows as JSON. Layout, navigation, keyboard control and dark mode come from here,
so they are equally good in every sketch and cost no tokens.

Usage: python skizze.py [project folder]. Exit code 1 with a list if the description has gaps.

Format of .polier/skizze.json:
{"projekt": "Name", "ablaeufe": [{"name": "…", "rolle": "…", "schritte": [
  {"titel": "What the person sees", "text": "optional", "felder": [{"name": "Field", "wert": "Example"}],
   "aktion": "Verb for the action, leads to the next step", "regel": "optional, rule from the plan",
   "fehler": [{"aktion": "What triggers the error", "titel": "What went wrong", "meldung": "Error text with a way out",
               "zurueck": "optional, label for the way back"}]}]}]}
"""

import html
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))

from sprache import sprache, t  # noqa: E402

STIL = """
:root{--grund:#f6f6f4;--flaeche:#fff;--linie:#d4d4cf;--text:#1d1d1b;--leise:#66665f;--akzent:#1f5fbf;
color-scheme:light dark;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--text);
background:var(--grund)}
@media (prefers-color-scheme:dark){:root{--grund:#161615;--flaeche:#1f1f1d;--linie:#3a3a36;--text:#ececea;
--leise:#a3a39c;--akzent:#8ab4ff}}
body{margin:0;display:grid;grid-template-columns:260px 1fr;min-height:100vh}
nav{border-right:1px solid var(--linie);padding:24px 16px;font-size:14px}
nav h2{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:var(--leise);
margin:24px 8px 8px}
nav button{display:block;width:100%;text-align:left;background:none;border:0;padding:6px 8px;border-radius:6px;
color:inherit;font:inherit;cursor:pointer}
nav button:hover{background:var(--flaeche)}
nav button[aria-current="true"]{background:var(--flaeche);box-shadow:inset 0 0 0 1px var(--linie);font-weight:600}
main{padding:32px 48px}
.bildschirm{display:none;max-width:760px}.bildschirm.aktiv{display:block}
.ort{color:var(--leise);font-size:13px;margin:0 0 4px}
h1{font-size:22px;margin:0 0 16px}
.rahmen{background:var(--flaeche);border:1px dashed var(--linie);border-radius:8px;padding:24px;display:grid;gap:12px}
.rahmen p{margin:0}
label{display:grid;gap:4px;font-size:14px}
input{font:inherit;padding:8px 10px;border:1px solid var(--linie);border-radius:6px;background:var(--grund);
color:inherit}
.aktionen{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}
.weiter{padding:8px 14px;border:1px solid var(--akzent);border-radius:6px;background:var(--akzent);
color:var(--flaeche);font:inherit;cursor:pointer}
.neben{padding:8px 14px;border:1px solid var(--linie);border-radius:6px;background:none;color:inherit;font:inherit;
cursor:pointer}
.fehler{border-left:3px solid #c2410c;padding:8px 12px;background:var(--grund)}
.regel{color:var(--leise);font-size:13px;border-top:1px solid var(--linie);padding-top:12px;margin-top:24px}
:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
@media (max-width:720px){body{grid-template-columns:1fr}nav{border-right:0;border-bottom:1px solid var(--linie)}
main{padding:24px 16px}}
"""
SKRIPT = """
const zeige=(id)=>{const ziel=document.getElementById(id)?id:document.querySelector(".bildschirm").id;
document.querySelectorAll(".bildschirm").forEach((s)=>s.classList.toggle("aktiv",s.id===ziel));
document.querySelectorAll("nav [data-ziel]").forEach((b)=>b.setAttribute("aria-current",String(b.dataset.ziel===ziel)));
history.replaceState(null,"","#"+ziel);document.getElementById(ziel).querySelector("h1").focus({preventScroll:true});};
document.querySelectorAll(".bildschirm h1").forEach((h)=>h.setAttribute("tabindex","-1"));
document.addEventListener("click",(e)=>{const k=e.target.closest("[data-ziel]");if(k)zeige(k.dataset.ziel);});
zeige(location.hash.slice(1));
"""


def pruefe(daten):
    """Returns the gaps in the description, in words that Claude can act on directly."""
    if not isinstance(daten, dict) or not isinstance(daten.get("ablaeufe"), list) or not daten["ablaeufe"]:
        return [
            t(
                'Es fehlt die Liste "ablaeufe" mit mindestens einem Ablauf',
                'The list "ablaeufe" with at least one flow is missing',
            )
        ]
    befunde = []
    if not daten.get("projekt"):
        befunde.append(t('"projekt" fehlt', '"projekt" is missing'))
    for a, ablauf in enumerate(daten["ablaeufe"], 1):
        ort = t(f"Ablauf {a}", f"Flow {a}")
        if not isinstance(ablauf, dict) or not ablauf.get("name"):
            befunde.append(t(f'{ort}: "name" fehlt', f'{ort}: "name" is missing'))
            continue
        ort = t(f'Ablauf "{ablauf["name"]}"', f'Flow "{ablauf["name"]}"')
        schritte = ablauf.get("schritte")
        if not isinstance(schritte, list) or not schritte:
            befunde.append(t(f'{ort}: "schritte" fehlt oder ist leer', f'{ort}: "schritte" is missing or empty'))
            continue
        for s, schritt in enumerate(schritte, 1):
            if not isinstance(schritt, dict) or not schritt.get("titel"):
                befunde.append(t(f'{ort}, Schritt {s}: "titel" fehlt', f'{ort}, step {s}: "titel" is missing'))
                continue
            if s < len(schritte) and not schritt.get("aktion"):
                befunde.append(
                    t(
                        f'{ort}, Schritt {s}: "aktion" fehlt, damit führt nichts zum nächsten Schritt',
                        f'{ort}, step {s}: "aktion" is missing, so nothing leads to the next step',
                    )
                )
            for f, fehler in enumerate(schritt.get("fehler") or [], 1):
                for feld in ("aktion", "titel", "meldung"):
                    if not isinstance(fehler, dict) or not fehler.get(feld):
                        befunde.append(
                            t(
                                f'{ort}, Schritt {s}, Fehlerfall {f}: "{feld}" fehlt',
                                f'{ort}, step {s}, error case {f}: "{feld}" is missing',
                            )
                        )
    return befunde


def baue(daten):
    """Returns (HTML, number of screens, number of error cases)."""
    e = html.escape
    navigation, bildschirme, fehlerzahl = [], [], 0
    for a, ablauf in enumerate(daten["ablaeufe"], 1):
        schritte = ablauf["schritte"]
        rolle = (
            t(f" · Rolle: {e(str(ablauf['rolle']))}", f" · Role: {e(str(ablauf['rolle']))}")
            if ablauf.get("rolle")
            else ""
        )
        navigation.append(f"<h2>{e(str(ablauf['name']))}</h2>")
        for s, schritt in enumerate(schritte, 1):
            kennung = f"a{a}-s{s}"
            fehlerwort = t("Fehler", "Error")
            fehlerort = t(f"Fehlerfall zu Schritt {s}", f"Error case for step {s}")
            schrittort = t(f"Schritt {s} von {len(schritte)}", f"Step {s} of {len(schritte)}")
            navigation.append(f'<button type="button" data-ziel="{kennung}">{s}. {e(str(schritt["titel"]))}</button>')
            inhalt = [f"<p>{e(str(schritt['text']))}</p>"] if schritt.get("text") else []
            for feld in schritt.get("felder") or []:
                wert = e(str(feld.get("wert", "")), quote=True)
                inhalt.append(f'<label>{e(str(feld.get("name", "")))} <input value="{wert}"></label>')
            rahmen = f'<div class="rahmen">{"".join(inhalt)}</div>' if inhalt else ""
            letzter = s == len(schritte)
            ziel = f"a{a}-s1" if letzter else f"a{a}-s{s + 1}"
            text = schritt.get("aktion") or t("Zurück zum Anfang", "Back to start")
            art = "neben" if letzter else "weiter"
            knoepfe = [f'<button type="button" class="{art}" data-ziel="{ziel}">{e(str(text))}</button>']
            for f, fehler in enumerate(schritt.get("fehler") or [], 1):
                fehlerzahl += 1
                fkennung = f"{kennung}-f{f}"
                knoepfe.append(
                    f'<button type="button" class="neben" data-ziel="{fkennung}">{e(str(fehler["aktion"]))}</button>'
                )
                navigation.append(
                    f'<button type="button" data-ziel="{fkennung}">{fehlerwort}: {e(str(fehler["titel"]))}</button>'
                )
                zurueck = e(str(fehler.get("zurueck") or t("Erneut versuchen", "Try again")))
                bildschirme.append(
                    f'<section class="bildschirm" id="{fkennung}" aria-labelledby="{fkennung}-t">'
                    f'<p class="ort">{e(str(ablauf["name"]))} · {fehlerort}</p>'
                    f'<h1 id="{fkennung}-t">{e(str(fehler["titel"]))}</h1>'
                    f'<div class="rahmen"><p class="fehler" role="alert">{e(str(fehler["meldung"]))}</p></div>'
                    f'<div class="aktionen"><button type="button" class="weiter" data-ziel="{kennung}">{zurueck}'
                    "</button></div>"
                    "</section>"
                )
            regel = (
                f'<p class="regel">{t("Regel", "Rule")}: {e(str(schritt["regel"]))}</p>' if schritt.get("regel") else ""
            )
            bildschirme.append(
                f'<section class="bildschirm" id="{kennung}" aria-labelledby="{kennung}-t">'
                f'<p class="ort">{e(str(ablauf["name"]))} · {schrittort}{rolle}</p>'
                f'<h1 id="{kennung}-t">{e(str(schritt["titel"]))}</h1>{rahmen}'
                f'<div class="aktionen">{"".join(knoepfe)}</div>{regel}</section>'
            )
    projekt = e(str(daten["projekt"]))
    stand = e(str(daten.get("stand") or time.strftime("%Y-%m-%d")))
    titel = t("Skizze", "Sketch")
    herkunft = t(f"Skizze aus .polier/grundriss.md, Stand {stand}", f"Sketch from .polier/grundriss.md, as of {stand}")
    seite = (
        f'<!doctype html>\n<html lang="{sprache()}">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{titel}: {projekt}</title>\n'
        f"<style>{STIL}</style>\n</head>\n<body>\n"
        f'<nav aria-label="{t("Abläufe", "Flows")}"><strong>{projekt}</strong>'
        f'<p class="ort">{herkunft}</p>{"".join(navigation)}</nav>\n'
        f"<main>{''.join(bildschirme)}</main>\n<script>{SKRIPT}</script>\n</body>\n</html>\n"
    )
    return seite, len(bildschirme), fehlerzahl


def main():
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")  # Windows consoles otherwise use cp1252 and garble umlauts
    ordner = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve() / ".polier"
    try:
        daten = json.loads((ordner / "skizze.json").read_text(encoding="utf-8"))
    except OSError:
        sys.exit(t(".polier/skizze.json fehlt", ".polier/skizze.json is missing"))
    except ValueError as fehler:
        sys.exit(
            t(
                f".polier/skizze.json ist kein gültiges JSON: {fehler}",
                f".polier/skizze.json is not valid JSON: {fehler}",
            )
        )
    befunde = pruefe(daten)
    if befunde:
        sys.exit("\n".join(f"- {b}" for b in befunde))
    seite, bildschirme, fehler = baue(daten)
    (ordner / "skizze.html").write_text(seite, encoding="utf-8", newline="\n")
    ziel = ordner / "skizze.html"
    print(
        t(
            f"{len(daten['ablaeufe'])} Abläufe, {bildschirme} Bildschirme, davon {fehler} Fehlerfälle: {ziel}",
            f"{len(daten['ablaeufe'])} flows, {bildschirme} screens, {fehler} of them error cases: {ziel}",
        )
    )


if __name__ == "__main__":
    main()
