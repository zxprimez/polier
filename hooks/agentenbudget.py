#!/usr/bin/env python3
"""Polier-Agentenbudget: fragt nach, wenn eine Sitzung sehr viele Subagenten startet.

PreToolUse-Hook für das Agent-Werkzeug. Ein frischer Subagent kennt das Gespräch nicht und liest sich neu ein;
viele davon sind einer der größten Kostentreiber. Der Hook zählt die Starts im Sitzungsprotokoll und fragt bei
Nummer GRENZE+1, 2*GRENZE+1 und so weiter nach. Dazwischen bleibt er still.

In 887 echten Sitzungen starteten nur 56 überhaupt Subagenten (Median 5, einzelne über 100). Mit der Grenze 10
ergab das rund eine Rückfrage pro Arbeitstag. POLIER_AGENTEN_MAX ändert die Grenze, 0 schaltet den Hook ab.
Eine laufende Kolonne zählt nicht: Dort sind parallele Subagenten der Auftrag.

Derselbe Hook hängt in großen Projekten den Lageplan zum Auftrag an den Auftrag des Subagenten (mit_lageplan):
Zwei Hooks am selben Aufruf laufen parallel, und nur einer darf die Eingabe ändern. Aus demselben Grund setzt er
hier auch das Modell aus POLIER_SUBAGENTEN_MODELL und deckelt die Rollen-Agenten (wunschmodell), und er lenkt mit
POLIER_HANDWERKER=an Subagenten ohne eigene Rolle zum Handwerker (als_handwerker).
Nur Python-Standardbibliothek.
"""

import json
import os
import sys
import time

from sprache import t

GRENZE = 10
WERKZEUGE = ("Agent", "Task")
STUFEN = ("haiku", "sonnet", "opus", "fable")  # billig nach teuer
ERBEN = ("general-purpose", "Explore", "Plan")  # Typen, die ohne Angabe das Modell der Sitzung erben
# Die Rollen-Agenten von Polier und ihr Modell. Muss zu model in agents/<name>.md passen, ein Test prüft es.
ROLLEN = {"handwerker": "opus", "rechercheur": "sonnet", "schreiber": "haiku"}


def grenze():
    try:
        return max(0, int(os.environ.get("POLIER_AGENTEN_MAX", GRENZE)))
    except ValueError:
        return GRENZE


def bisherige_starts(protokoll, dieser=None):
    """Zählt die Subagenten-Starts der Sitzung vor dem Aufruf, der gerade geprüft wird.

    Starten mehrere in einer Nachricht, steht der ganze Stapel schon im Protokoll. Würden die späteren
    mitzählen, bekäme keiner die Nummer an der Grenze, und die Rückfrage fiele aus.
    """
    starts = 0
    try:
        with open(protokoll, "rb") as f:
            for zeile in f:
                if b'"tool_use"' not in zeile or not any(b'"name":"' + w.encode() + b'"' in zeile for w in WERKZEUGE):
                    continue
                try:
                    eintrag = json.loads(zeile)
                    inhalt = (eintrag.get("message") or {}).get("content")
                except (ValueError, AttributeError):
                    continue
                if eintrag.get("isSidechain"):
                    continue
                for teil in inhalt if isinstance(inhalt, list) else []:
                    if isinstance(teil, dict) and teil.get("type") == "tool_use" and teil.get("name") in WERKZEUGE:
                        if dieser is not None and teil.get("id") == dieser:
                            return starts
                        starts += 1
    except (OSError, TypeError):
        return 0  # ohne lesbares Protokoll lieber still bleiben als falsch zählen
    return starts


def rueckfrage(daten, projekt):
    """Der Grund für eine Rückfrage, wenn dieser Start die Grenze überschreitet, sonst None."""
    maximum = grenze()
    if not maximum:
        return None
    nummer = bisherige_starts(daten.get("transcript_path"), daten.get("tool_use_id")) + 1
    if nummer <= maximum or (nummer - 1) % maximum:
        return None
    from abnahme_stop import pausiert

    if pausiert(os.path.join(projekt, ".polier")):
        return None  # eine Kolonne läuft
    from tagebuch import ins_bautagebuch

    modus = os.environ.get("POLIER_MODUS", "scharf").lower()
    grund = t(
        f"das wäre Subagent Nummer {nummer} in dieser Sitzung",
        f"this would be subagent number {nummer} in this session",
    )
    ins_bautagebuch(
        {
            "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "schranke": "Agentenbudget",
            "urteil": "ask",
            "modus": modus,
            "grund": grund,
        },
        projekt,
        daten,
    )
    return None if modus == "schatten" else grund


def mit_lageplan(daten, projekt):
    """Die Eingabe des Aufrufs, den Auftrag um den Lageplan zum Auftrag ergänzt, oder None.

    Nur hier ist der Auftrag eines Subagenten zu sehen, beim SubagentStart nicht. In großen Projekten, die keinen
    ganzen Lageplan bekommen, wählt lageplan.zum_auftrag deshalb an dieser Stelle die Dateien zum Auftrag.
    """
    from sitzungsstart import an

    eingabe = daten.get("tool_input")
    if not isinstance(eingabe, dict) or not isinstance(eingabe.get("prompt"), str):
        return None
    if not (an("POLIER_SUBAGENTEN") and an("POLIER_LAGEPLAN")):
        return None
    if str(eingabe.get("subagent_type")).rsplit(":", 1)[-1] == "gutachter":
        return None  # der Gutachter prüft kalt
    from lageplan import zum_auftrag

    plan = zum_auftrag(projekt, eingabe["prompt"])
    return {**eingabe, "prompt": f"{eingabe['prompt']}\n\n{plan}"} if plan else None


def sitzungsmodell(protokoll):
    """Die Modellfamilie, auf der die Sitzung zuletzt lief, aus dem Ende des Protokolls. None, wenn unklar."""
    import re

    try:
        with open(protokoll, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 400_000))
            modelle = re.findall(rb'"model":"claude-([a-z]+)', f.read())
    except (OSError, TypeError):
        return None
    return modelle[-1].decode() if modelle and modelle[-1].decode() in STUFEN else None


def wunschmodell(daten):
    """Das Modell aus POLIER_SUBAGENTEN_MODELL, wenn der Aufruf keins nennt und die Sitzung auf einem teureren läuft.

    In der eigenen Historie liefen 73 % der Subagenten-Tokens auf Opus, weil ein Subagent ohne Angabe das Modell
    der Sitzung erbt. Mit der Einstellung wird das teure Modell zur bewussten Wahl: Wer es für einen Auftrag braucht,
    setzt model im Aufruf. Typen mit eigenem Modell (fremde Plugin-Agenten, der Gutachter) bleiben, wie sie sind.

    Die Rollen-Agenten von Polier haben ein festes Modell. Läuft die Sitzung auf einem billigeren, bekommen sie
    das Modell der Sitzung: Wer auf Sonnet arbeitet, soll nicht über einen Subagenten bei Opus landen.
    """
    eingabe = daten.get("tool_input")
    if not isinstance(eingabe, dict) or eingabe.get("model"):
        return None
    typ = str(eingabe.get("subagent_type") or "general-purpose")
    fest = ROLLEN.get(typ[7:]) if typ.startswith("polier:") else None
    if fest:
        laufend = sitzungsmodell(daten.get("transcript_path"))
        return laufend if laufend and STUFEN.index(laufend) < STUFEN.index(fest) else None
    wunsch = os.environ.get("POLIER_SUBAGENTEN_MODELL", "").lower()
    if wunsch not in STUFEN or typ not in ERBEN:
        return None
    laufend = sitzungsmodell(daten.get("transcript_path"))
    if laufend is None or STUFEN.index(laufend) <= STUFEN.index(wunsch):
        return None  # nie auf ein teureres Modell heben
    return wunsch


def als_handwerker(daten):
    """Ob dieser Subagent als Handwerker starten soll: POLIER_HANDWERKER=an und kein eigener Typ im Aufruf.

    Ein general-purpose-Agent lädt beim Start jedes Werkzeugschema, die Skill-Liste und die Liste nachladbarer
    Werkzeuge und schickt das bei jeder Anfrage mit: 71.000 Tokens in einer Sitzung mit Browser und MCP-Servern.
    Der Handwerker hat eine feste Werkzeugliste und startet deutlich leichter. In der eigenen Historie kamen 89 %
    von 437 general-purpose-Agenten mit dieser Liste aus. Eine Wortliste, die am Auftrag erkennen sollte, wer
    Browser oder MCP braucht, nahm 235 Agenten ohne Not aus und lenkte trotzdem 7 falsch um: deshalb keine.
    Was dem Handwerker fehlt, meldet er als offen.
    """
    eingabe = daten.get("tool_input")
    if os.environ.get("POLIER_HANDWERKER", "").lower() != "an" or not isinstance(eingabe, dict):
        return False
    return str(eingabe.get("subagent_type") or "general-purpose") == "general-purpose"


def main():
    try:
        daten = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        projekt = os.environ.get("CLAUDE_PROJECT_DIR") or daten.get("cwd") or os.getcwd()
    except (ValueError, AttributeError):
        sys.exit(0)  # weder Zähler noch Lageplan sind ein Grund, einen Subagenten aufzuhalten
    antwort = {}
    grund = rueckfrage(daten, projekt)
    if grund:
        antwort["permissionDecision"] = "ask"
        antwort["permissionDecisionReason"] = t(
            f"Polier-Agentenbudget: {grund}. Jeder Subagent startet ohne Kontext und "
            "liest sich neu ein. Lohnt sich nur für Arbeit, die wirklich unabhängig ist.",
            f"Polier subagent budget: {grund}. Every subagent starts without context and "
            "reads up from scratch. Only worth it for work that is truly independent.",
        )
    eingabe = mit_lageplan(daten, projekt)
    modell = wunschmodell(daten)  # vor dem Umlenken: POLIER_SUBAGENTEN_MODELL gilt für den Typ, den Claude gewählt hat
    if als_handwerker(daten):
        eingabe = {**(eingabe or daten["tool_input"]), "subagent_type": "polier:handwerker"}
        modell = modell or wunschmodell({**daten, "tool_input": eingabe})  # als Rolle nie teurer als die Sitzung
    if modell:
        eingabe = {**(eingabe or daten["tool_input"]), "model": modell}
    if eingabe:
        antwort["updatedInput"] = eingabe  # ersetzt die ganze Eingabe, deshalb alle Felder
    if antwort:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **antwort}}))  # ASCII-JSON
    sys.exit(0)


if __name__ == "__main__":
    main()
