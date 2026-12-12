#!/usr/bin/env python3
"""Polier-Abnahme: Stop-Hook, der Claude erst "fertig" sagen lässt, wenn die Kriterien grün sind.

Liest .polier/abnahme.yaml im Projekt, führt jeden Befehl aus und blockiert das Beenden, solange einer rot ist.
Nach drei roten Versuchen in einer Sitzung gibt er an den Menschen ab, statt Claude im Kreis laufen zu lassen.
Bei großen Änderungen verlangt er einmal pro Sitzung ein Gutachten des Subagenten "gutachter".
Nur Python-Standardbibliothek.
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
GROSSE_AENDERUNG = 150  # geänderte Zeilen, ab denen der Gutachter einmal prüfen soll
# POLIER_GUTACHTER_AB ändert die Schwelle, 0 schaltet den Gutachter ab
PAUSEN = ("grundriss.entwurf", "kolonne.laeuft")
PAUSE_MAX_SEKUNDEN = 2 * 3600  # eine vergessene Markierung schaltet die Abnahme nicht dauerhaft ab
AUSGABE_ZEILEN = 25
MAX_ZEICHEN = 6000  # Obergrenze für die Fehlerausgabe an Claude, rund 1.500 Tokens
KURZ_ZEILEN = 8
LEERER_BAUM = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git: der Baum ohne Dateien
KONTEXT_AB = 300_000  # Tokens im Kontext, ab denen die Person am Ende eines Zugs einen Hinweis bekommt
# Polier schreibt diese Dateien selbst; sie dürfen den Arbeitsstand nicht verändern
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
    """Liest die einfache YAML-Form aus der Vorlage: eine Liste "kriterien" mit name, befehl, timeout."""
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
    import subprocess  # erst hier: in Projekten ohne Abnahme soll der Hook sofort fertig sein

    try:
        r = subprocess.run(["git", *args], cwd=projekt, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def fingerabdruck(projekt):
    """Hash über den Arbeitsstand; None außerhalb von git (dann wird jedes Mal geprüft)."""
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
    """Der letzte Commit vor Beginn der Sitzung, sonst HEAD.

    Wer nach jedem Schritt committet, hat beim Beenden keine offenen Änderungen mehr. Gemessen an HEAD sähe der
    Gutachter dann nie etwas. Der Sitzungsbeginn steht als Zeitstempel am Anfang des Protokolls.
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
        return LEERER_BAUM  # das Repo entstand erst in dieser Sitzung: alles darin ist neu
    davor = (_git(projekt, "rev-list", "-1", f"--before={stempel}", "HEAD") or b"").decode().strip()
    return davor or "HEAD"  # im Zweifel der enge Vergleich: lieber kein Gutachten als eins über das ganze Repo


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
    """Führt ein Kriterium aus. Gibt (grün?, letzte Ausgabezeilen) zurück."""
    import subprocess

    try:
        # Der Befehl stammt aus der abnahme.yaml des Projekts, wie ein npm-Skript; deshalb über die Shell.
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
    """Fehlerausgaben für Claude, so knapp wie ohne Informationsverlust möglich.

    Gleiche Ausgaben erscheinen einmal mit allen betroffenen Kriterien. Wird es trotzdem zu lang, bleiben je
    Kriterium die letzten Zeilen, denn dort steht der Fehler; den Rest kann Claude mit dem Befehl selbst holen.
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
        pass  # ohne Stand zählt der Hook nur nicht mit, er prüft trotzdem


def pausiert(ordner):
    """True, solange eine frische Markierung sagt, dass gerade nicht abgenommen werden kann.

    grundriss.entwurf: der Bauplan wartet noch auf das Ja der Person, gebaut wurde noch nichts.
    kolonne.laeuft:    die Lose sind noch nicht zusammengeführt, die Kolonne prüft danach selbst.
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
    """Gibt die Hook-Antwort als dict zurück, oder None, wenn Claude ohne Meldung aufhören darf."""
    ordner = os.path.join(projekt, ".polier")
    try:
        with open(os.path.join(ordner, "abnahme.yaml"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None  # kein Grundriss mit Abnahme in diesem Projekt
    if pausiert(ordner):
        return None
    sitzung = str(daten.get("session_id", "ohne-sitzung"))
    stand_pfad = os.path.join(ordner, "abnahme_stand.json")
    stand = lade_stand(stand_pfad)
    fp = fingerabdruck(projekt)
    if fp and fp == stand.get("gruen"):
        daten["abnahme_gruen"] = True  # seit der letzten grünen Abnahme hat sich nichts geändert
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
    """Prüft Claudes Schlussnachricht auf Aussagen ohne Beleg, sofern nicht schon die Abnahme blockiert.

    Jeder Fund kommt ins Bautagebuch. Fehlt ein Beleg ganz, bekommt der Mensch eine Meldung. Mit
    POLIER_BELEGE=sperren muss Claude beim ersten solchen Fund einer Sitzung nachliefern oder die Aussage
    korrigieren; POLIER_BELEGE=aus schaltet die Prüfung ab.
    """
    if antwort and antwort.get("decision") == "block":
        return antwort
    if pausiert(os.path.join(projekt, ".polier")):
        return antwort  # in der Planung stehen Kriterien im Text, keine Erfolgsmeldungen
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
    # Ein veralteter Beleg kann auch ein Lauf sein, den das Protokoll nicht zeigt: Er steht nur im Bautagebuch.
    # Fehlt der Beleg ganz, erfährt es der Mensch. Claude muss nur nachliefern, wenn POLIER_BELEGE=sperren
    # gesetzt ist, und dann einmal je Sitzung: In 2.771 echten Schlussnachrichten war kein Fund eine Erfindung.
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
    """Die Eingangs-Tokens der letzten Anfrage der Hauptsitzung, aus dem Ende des Protokolls. 0, wenn unklar."""
    try:
        with open(protokoll, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 400_000))  # shortcut: steht die letzte Anfrage weiter vorn, kommt kein Hinweis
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
    """Ein Satz für die Person, wenn der Kontext am Ende eines Zugs über der Schwelle liegt, einmal je Überschreitung.

    Jede Anfrage liest den ganzen Kontext wieder mit. In 102 eigenen Hauptsitzungen hätte ein Neuanfang oder eine
    Komprimierung an jedem Zugende über 300 Tsd. Tokens bis zu 8,5 % der Eingangs-Tokens gespart (3,9 % nach Preis),
    bei 2,8 Hinweisen je Tag. Der Hinweis geht nur an die Person und kostet keine Tokens.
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
        return None  # schon gemeldet, oder nichts zu melden
    if tokens > ab:
        gemeldet[sitzung] = tokens
    else:
        del gemeldet[sitzung]  # wieder darunter, etwa nach einer Komprimierung: Der Hinweis darf wiederkommen
    try:
        os.makedirs(ordner, exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(dict(list(gemeldet.items())[-50:]), f)
    except OSError:
        return None  # ohne Merkzettel käme der Hinweis nach jedem Zug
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
        sys.exit(0)  # ohne lesbare Eingabe lieber Claude aufhören lassen als endlos blockieren
    projekt = os.environ.get("CLAUDE_PROJECT_DIR") or daten.get("cwd") or os.getcwd()
    antwort = mit_belegen(daten, projekt, entscheide(daten, projekt))
    hinweis = None if (antwort or {}).get("decision") == "block" else kontext_hinweis(daten, projekt)
    if hinweis:
        antwort = {**(antwort or {}), "systemMessage": f"{(antwort or {}).get('systemMessage', '')} {hinweis}".strip()}
    if antwort:
        print(json.dumps(antwort))  # ASCII-JSON, egal welche Konsole
    sys.exit(0)


if __name__ == "__main__":
    main()
