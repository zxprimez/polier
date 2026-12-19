#!/usr/bin/env python3
"""Polier acceptance check (Abnahme): Stop hook that only lets Claude say "done" once the criteria are green.

Reads .polier/abnahme.yaml in the project, runs every command and blocks stopping as long as one of them is red.
After three red attempts in a session it hands over to the human instead of letting Claude go in circles.
For large changes it asks once per session for a review by the subagent "gutachter" (reviewer).
Python standard library only.
"""

import json
import os
import re
import sys
import time

from sprache import t
from tagebuch import ins_bautagebuch

MAX_VERSUCHE = 3
STANDARD_TIMEOUT = 300
GROSSE_AENDERUNG = 150  # changed lines from which the reviewer should take one look
# POLIER_GUTACHTER_AB changes the threshold, 0 turns the reviewer off
PAUSEN = ("grundriss.entwurf", "kolonne.laeuft")
PAUSE_MAX_SEKUNDEN = 2 * 3600  # a forgotten marker does not turn the acceptance check off for good
AUSGABE_ZEILEN = 25
MAX_ZEICHEN = 6000  # upper limit for the error output sent to Claude, about 1,500 tokens
KURZ_ZEILEN = 8
LEERER_BAUM = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git: the tree without files
KONTEXT_AB = 300_000  # tokens in the context from which the person gets a hint at the end of a turn
# Polier writes these files itself; they must not change the working state
OHNE_PROTOKOLL = (
    ".",
    ":(exclude).polier/abnahme_stand.json",
    ":(exclude).polier/bautagebuch.jsonl",
    ":(exclude).polier/kolonne.laeuft",
    ":(exclude).polier/grundriss.entwurf",
    ":(exclude).polier/aenderung.diff",
)


class Unlesbar(ValueError):
    pass


def lies_kriterien(text):
    """Reads the simple YAML form from the template: a list "kriterien" with name, befehl, timeout."""
    kriterien, aktuell = [], None
    for nummer, zeile in enumerate(text.splitlines(), 1):
        inhalt = zeile.split(" #", 1)[0].rstrip()
        if not inhalt.strip() or inhalt.lstrip().startswith("#") or inhalt.strip() == "kriterien:":
            continue
        eintrag = inhalt.strip()
        if eintrag.startswith("- "):
            aktuell = {}
            kriterien.append(aktuell)
            eintrag = eintrag[2:].strip()
        if aktuell is None or ":" not in eintrag:
            raise Unlesbar(
                t(
                    f"Zeile {nummer} passt nicht zum Format: {zeile.strip()}",
                    f"Line {nummer} does not match the format: {zeile.strip()}",
                )
            )
        schluessel, wert = (teil.strip() for teil in eintrag.split(":", 1))
        if len(wert) >= 2 and wert[0] == wert[-1] and wert[0] in "'\"":
            wert = wert[1:-1]
        aktuell[schluessel] = wert
    for k in kriterien:
        if not k.get("befehl"):
            raise Unlesbar(
                t(
                    f"Kriterium {k.get('name', '?')} hat keinen befehl",
                    f"Criterion {k.get('name', '?')} has no befehl",
                )
            )
        k.setdefault("name", k["befehl"])
        try:
            k["timeout"] = int(k.get("timeout", STANDARD_TIMEOUT))
        except ValueError as fehler:
            raise Unlesbar(
                t(f"timeout von {k['name']} ist keine Zahl", f"timeout of {k['name']} is not a number")
            ) from fehler
    return kriterien


def _git(projekt, *args):
    import subprocess  # only here: in projects without an acceptance check the hook should finish at once

    try:
        r = subprocess.run(["git", *args], cwd=projekt, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def fingerabdruck(projekt):
    """Hash of the working state; None outside git (then every stop is checked)."""
    status = _git(projekt, "status", "--porcelain=v1", "-z", "--", *OHNE_PROTOKOLL)
    if status is None:
        return None
    import hashlib

    h = hashlib.sha256(status)
    h.update(_git(projekt, "diff", "HEAD", "--no-color", "--no-ext-diff", "--", *OHNE_PROTOKOLL) or b"")
    neue = _git(projekt, "ls-files", "--others", "--exclude-standard", "-z", "--", *OHNE_PROTOKOLL) or b""
    for name in neue.split(b"\0"):
        try:
            info = os.stat(os.path.join(projekt, name.decode("utf-8", "replace")))
            h.update(name + str((info.st_size, info.st_mtime_ns)).encode())
        except (OSError, ValueError):
            pass
    return h.hexdigest()


def sitzungsbasis(projekt, protokoll):
    """The last commit before the session began, otherwise HEAD.

    If you commit after every step, no open changes are left when the session stops. Measured against HEAD, the
    reviewer would then never see anything. The session start is the timestamp at the beginning of the transcript.
    """
    try:
        with open(protokoll, "rb") as f:
            kopf = f.read(200_000)
    except (OSError, TypeError):
        return "HEAD"
    treffer = re.search(rb'"timestamp"\s*:\s*"([0-9T:.Z+-]+)"', kopf)
    if not treffer:
        return "HEAD"
    from datetime import datetime

    try:
        beginn = datetime.fromisoformat(treffer.group(1).decode().replace("Z", "+00:00")).timestamp()
        wurzeln = [int(w) for w in (_git(projekt, "log", "--max-parents=0", "--format=%ct", "HEAD") or b"").split()]
        stempel = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(beginn))
    except (ValueError, OverflowError, OSError):
        return "HEAD"
    if not wurzeln:
        return "HEAD"
    if min(wurzeln) > beginn:
        return LEERER_BAUM  # the repo was only created in this session: everything in it is new
    davor = (_git(projekt, "rev-list", "-1", f"--before={stempel}", "HEAD") or b"").decode().strip()
    return davor or "HEAD"  # when in doubt, the narrow comparison: better no review than one of the whole repo


def geaenderte_zeilen(projekt, basis="HEAD"):
    zahlen = (_git(projekt, "diff", basis, "--numstat", "--", *OHNE_PROTOKOLL) or b"").decode("utf-8", "replace")
    summe = sum(int(t) for zeile in zahlen.splitlines() for t in zeile.split("\t")[:2] if t.isdigit())
    neue = _git(projekt, "ls-files", "--others", "--exclude-standard", "-z", "--", *OHNE_PROTOKOLL) or b""
    for name in [n for n in neue.split(b"\0") if n][:200]:
        try:
            with open(os.path.join(projekt, name.decode("utf-8", "replace")), "rb") as f:
                summe += f.read(1024 * 1024).count(b"\n")
        except OSError:
            pass
    return summe


def pruefe(kriterium, projekt):
    """Runs one criterion. Returns (green?, last output lines)."""
    import subprocess

    try:
        # The command comes from the project's abnahme.yaml, like an npm script; that is why it goes through the shell.
        r = subprocess.run(
            kriterium["befehl"], shell=True, cwd=projekt, capture_output=True, timeout=kriterium["timeout"]
        )
    except subprocess.TimeoutExpired:
        return False, t(
            f"nach {kriterium['timeout']} Sekunden abgebrochen",
            f"aborted after {kriterium['timeout']} seconds",
        )
    except OSError as fehler:
        return False, str(fehler)
    ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace").strip().splitlines()
    return r.returncode == 0, "\n".join(ausgabe[-AUSGABE_ZEILEN:])


def fasse_zusammen(rot):
    """Error output for Claude, as short as possible without losing information.

    Identical output appears once with all affected criteria. If it is still too long, the last lines of each
    criterion stay, because that is where the error is; Claude can get the rest by running the command itself.
    """
    gruppen = {}
    for k, ausgabe in rot:
        gruppen.setdefault(re.sub(r"\bin \d+\.\d+s\b", "in Xs", ausgabe), []).append(k["name"])
    text = "\n\n".join(f"- {', '.join(namen)}:\n{ausgabe}" for ausgabe, namen in gruppen.items())
    if len(text) <= MAX_ZEICHEN:
        return text
    kurz = "\n\n".join(
        f"- {', '.join(namen)}:\n" + "\n".join(ausgabe.splitlines()[-KURZ_ZEILEN:])
        for ausgabe, namen in gruppen.items()
    )
    return kurz[:MAX_ZEICHEN] + t(
        "\n\n(gekürzt: für die volle Ausgabe den Befehl aus .polier/abnahme.yaml selbst ausführen)",
        "\n\n(truncated: run the command from .polier/abnahme.yaml yourself for the full output)",
    )


def lade_stand(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            stand = json.load(f)
        return stand if isinstance(stand, dict) else {}
    except (OSError, ValueError):
        return {}


def speichere_stand(pfad, stand):
    stand["rot"] = dict(list(stand.get("rot", {}).items())[-20:])
    stand["gutachten"] = stand.get("gutachten", [])[-20:]
    stand["belege"] = stand.get("belege", [])[-20:]
    try:
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(stand, f)
    except OSError:
        pass  # without the state file the hook only loses count, it still checks


def pausiert(ordner):
    """True as long as a fresh marker says that acceptance is not possible right now.

    grundriss.entwurf: the plan is still waiting for the person's yes, nothing has been built yet.
    kolonne.laeuft:    the lots are not merged yet, the crew runs the check itself afterwards.
    """
    for name in PAUSEN:
        try:
            if time.time() - os.path.getmtime(os.path.join(ordner, name)) < PAUSE_MAX_SEKUNDEN:
                return True
        except OSError:
            pass
    return False


def gutachter_ab():
    try:
        return max(0, int(os.environ.get("POLIER_GUTACHTER_AB", GROSSE_AENDERUNG)))
    except ValueError:
        return GROSSE_AENDERUNG


def entscheide(daten, projekt):
    """Returns the hook response as a dict, or None if Claude may stop without a message."""
    ordner = os.path.join(projekt, ".polier")
    try:
        with open(os.path.join(ordner, "abnahme.yaml"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None  # no plan with an acceptance check in this project
    if pausiert(ordner):
        return None
    sitzung = str(daten.get("session_id", "ohne-sitzung"))
    stand_pfad = os.path.join(ordner, "abnahme_stand.json")
    stand = lade_stand(stand_pfad)
    fp = fingerabdruck(projekt)
    if fp and fp == stand.get("gruen"):
        daten["abnahme_gruen"] = True  # nothing has changed since the last green acceptance check
        return None

    try:
        kriterien = lies_kriterien(text)
        ergebnisse = [(k, *pruefe(k, projekt)) for k in kriterien]
        rot = [(k, ausgabe) for k, gruen, ausgabe in ergebnisse if not gruen]
    except Unlesbar as fehler:
        kriterien, rot = [], [({"name": ".polier/abnahme.yaml"}, str(fehler))]
    ins_bautagebuch(
        {
            "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "abnahme": "rot" if rot else "gruen",
            "rot": [k["name"] for k, _ in rot],
            "kriterien": len(kriterien),
        },
        projekt,
        daten,
    )

    if rot:
        versuch = stand.setdefault("rot", {}).get(sitzung, 0) + 1
        stand["rot"][sitzung] = versuch
        speichere_stand(stand_pfad, stand)
        liste = fasse_zusammen(rot)
        if versuch > MAX_VERSUCHE:
            return {
                "systemMessage": t(
                    f"Polier-Abnahme ist nach {MAX_VERSUCHE} Versuchen noch rot "
                    f"({', '.join(k['name'] for k, _ in rot)}). Bitte selbst entscheiden, wie es weitergeht.",
                    f"Polier acceptance check is still red after {MAX_VERSUCHE} attempts "
                    f"({', '.join(k['name'] for k, _ in rot)}). Please decide how to proceed.",
                )
            }
        return {
            "decision": "block",
            "reason": t(
                f"Polier-Abnahme rot (Versuch {versuch} von {MAX_VERSUCHE}). Diese Kriterien aus "
                f".polier/abnahme.yaml sind nicht erfüllt:\n\n{liste}\n\nBehebe die Ursache und melde erst danach, "
                "dass die Aufgabe fertig ist. Ändere die Kriterien nicht, um sie grün zu bekommen.",
                f"Polier acceptance check red (attempt {versuch} of {MAX_VERSUCHE}). These criteria from "
                f".polier/abnahme.yaml are not met:\n\n{liste}\n\nFix the cause and only then report the task "
                "as done. Do not change the criteria to turn them green.",
            ),
        }

    stand["gruen"] = fp
    stand.setdefault("rot", {})[sitzung] = 0
    gutachten = stand.setdefault("gutachten", [])
    schwelle = gutachter_ab()
    basis = sitzungsbasis(projekt, daten.get("transcript_path")) if fp and schwelle else "HEAD"
    if fp and schwelle and sitzung not in gutachten and geaenderte_zeilen(projekt, basis) >= schwelle:
        import gutachten as auftrag

        gutachten.append(sitzung)
        speichere_stand(stand_pfad, stand)
        datei = auftrag.schreibe_auftrag(projekt, OHNE_PROTOKOLL[1:], basis)
        return {
            "decision": "block",
            "reason": t(
                "Polier-Abnahme grün. Die Änderung ist groß, deshalb vor der Fertigmeldung einmal den "
                f"Subagenten 'gutachter' starten, nur mit dem Auftrag: \"Prüfe {datei} gegen .polier/grundriss.md.\" "
                "Gib ihm keine Zusammenfassung des Gesprächs mit. Behebe, was er als Fehler meldet.",
                "Polier acceptance check green. The change is large, so start the subagent 'gutachter' once before "
                f'reporting done, with only this brief: "Review {datei} against .polier/grundriss.md." '
                "Do not give it a summary of the conversation. Fix what it reports as an error.",
            ),
        }
    speichere_stand(stand_pfad, stand)
    daten["abnahme_gruen"] = True
    return {
        "systemMessage": t(
            f"Polier-Abnahme grün: {len(kriterien)} von {len(kriterien)} Kriterien erfüllt.",
            f"Polier acceptance check green: {len(kriterien)} of {len(kriterien)} criteria met.",
        )
    }


def mit_belegen(daten, projekt, antwort):
    """Checks Claude's final message for claims without evidence, unless the acceptance check already blocks.

    Every finding goes into the Polier log. If evidence is missing entirely, the human gets a message. With
    POLIER_BELEGE=sperren Claude has to supply the evidence or correct the claim at the first such finding of a
    session; POLIER_BELEGE=aus turns the check off.
    """
    if antwort and antwort.get("decision") == "block":
        return antwort
    if pausiert(os.path.join(projekt, ".polier")):
        return antwort  # during planning the text contains criteria, not success reports
    import belege

    funde = belege.pruefe(
        daten.get("last_assistant_message"),
        daten.get("transcript_path"),
        projekt,
        daten.get("cwd"),
        bool(daten.get("abnahme_gruen")),
    )
    if not funde:
        return antwort
    modus = os.environ.get("POLIER_MODUS", "scharf").lower()
    strenge = os.environ.get("POLIER_BELEGE", "melden").lower()  # melden | sperren | aus
    if strenge == "aus":
        return antwort
    for art, satz, fehlt, schwere in funde:
        ins_bautagebuch(
            {
                "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "beleg": schwere,
                "art": art,
                "aussage": satz,
                "fehlt": fehlt,
                "modus": modus,
            },
            projekt,
        )
    if modus == "schatten":
        return antwort
    sitzung = str(daten.get("session_id", "ohne-sitzung"))
    stand_pfad = os.path.join(projekt, ".polier", "abnahme_stand.json")
    stand = lade_stand(stand_pfad)
    # Outdated evidence can also be a run that the transcript does not show: it only goes into the Polier log.
    # If evidence is missing entirely, the human is told. Claude only has to supply it if POLIER_BELEGE=sperren
    # is set, and then once per session: in 2,771 real final messages not one finding was a fabrication.
    harte = [f for f in funde if f[3] == belege.FEHLT]
    if not harte:
        return antwort
    if strenge != "sperren" or sitzung in stand.get("belege", []):
        kurz = "; ".join(f"{art} ({fehlt})" for art, _, fehlt, _ in harte)
        text = (
            f"{(antwort or {}).get('systemMessage', '')} "
            + t(f"Polier: Aussage ohne Beleg: {kurz}.", f"Polier: claim without evidence: {kurz}.")
        ).strip()
        return {"systemMessage": text}
    stand.setdefault("belege", []).append(sitzung)
    speichere_stand(stand_pfad, stand)
    liste = "\n".join(f'- {art}: "{satz}" ({fehlt})' for art, satz, fehlt, _ in harte)
    return {
        "decision": "block",
        "reason": t(
            f"Polier-Belege: Für diese Aussagen gibt es keinen Beleg:\n{liste}\n\nFühre den passenden "
            "Befehl aus und nenne sein Ergebnis, oder korrigiere die Aussage. "
            "Behaupte nichts, was du nicht geprüft hast.",
            f"Polier evidence: there is no evidence for these claims:\n{liste}\n\nRun the matching "
            "command and state its result, or correct the claim. Do not claim anything you have not verified.",
        ),
    }


def kontext_ab():
    try:
        return max(0, int(os.environ.get("POLIER_KONTEXT_AB", KONTEXT_AB)))
    except ValueError:
        return KONTEXT_AB


def kontext(protokoll):
    """The input tokens of the main session's last request, from the end of the transcript. 0 if unclear."""
    try:
        with open(protokoll, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 400_000))  # shortcut: if the last request is further up, there is no hint
            zeilen = f.read().splitlines()
    except (OSError, TypeError):
        return 0
    for zeile in reversed(zeilen):
        if b'"usage"' not in zeile or b'"assistant"' not in zeile:
            continue
        try:
            eintrag = json.loads(zeile)
            nachricht = eintrag["message"]
            if eintrag.get("isSidechain") or nachricht.get("model") == "<synthetic>":
                continue
            verbrauch = nachricht["usage"]
            felder = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            return sum(int(verbrauch.get(feld) or 0) for feld in felder)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return 0


def kontext_hinweis(daten, projekt):
    """One sentence for the person if the context is above the threshold at the end of a turn, once per crossing.

    Every request reads the whole context again. In 102 of our own main sessions, a fresh start or a compaction at
    every end of turn above 300k tokens would have saved up to 8.5% of the input tokens (3.9% by price), at 2.8 hints
    per day. The hint only goes to the person and costs no tokens.
    """
    ab = kontext_ab()
    if not ab:
        return None
    ordner = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not ordner:
        import tempfile

        ordner = tempfile.gettempdir()
    pfad = os.path.join(ordner, "polier-kontext.json")
    gemeldet, sitzung = lade_stand(pfad), str(daten.get("session_id", "ohne-sitzung"))
    tokens = kontext(daten.get("transcript_path"))
    if (tokens > ab) == (sitzung in gemeldet):
        return None  # already reported, or nothing to report
    if tokens > ab:
        gemeldet[sitzung] = tokens
    else:
        del gemeldet[sitzung]  # below the threshold again, for example after a compaction: the hint may come back
    try:
        os.makedirs(ordner, exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(dict(list(gemeldet.items())[-50:]), f)
    except OSError:
        return None  # without the state file the hint would come after every turn
    if tokens <= ab:
        return None
    ins_bautagebuch(
        {"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "hinweis": "Kontext", "tokens": tokens}, projekt, daten
    )
    return t(
        f"Polier: Der Kontext liegt bei {tokens // 1000} Tsd. Tokens, und jede weitere Anfrage liest ihn wieder mit. "
        "Ist der Auftrag fertig, lass den Stand in die Notizen schreiben und beginn mit /clear neu, sonst hilft "
        "/compact. Den Stand aus den Notizen im Projekt gibt Polier der neuen Sitzung mit.",
        f"Polier: the context is at {tokens // 1000}k tokens, and every further request reads it again. "
        "If the task is done, have the status written to the notes and start fresh with /clear, otherwise "
        "/compact helps. Polier passes the status from the notes in the project on to the new session.",
    )


def main():
    try:
        daten = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not isinstance(daten, dict):
            raise ValueError
    except ValueError:
        sys.exit(0)  # without readable input, better let Claude stop than block forever
    projekt = os.environ.get("CLAUDE_PROJECT_DIR") or daten.get("cwd") or os.getcwd()
    antwort = mit_belegen(daten, projekt, entscheide(daten, projekt))
    hinweis = None if (antwort or {}).get("decision") == "block" else kontext_hinweis(daten, projekt)
    if hinweis:
        antwort = {**(antwort or {}), "systemMessage": f"{(antwort or {}).get('systemMessage', '')} {hinweis}".strip()}
    if antwort:
        print(json.dumps(antwort))  # ASCII JSON, whatever the console
    sys.exit(0)


if __name__ == "__main__":
    main()
