#!/usr/bin/env python3
"""Polier subagent budget: asks when a session starts very many subagents.

PreToolUse hook for the Agent tool. A fresh subagent does not know the conversation and has to read everything
again; many of them are one of the biggest cost drivers. The hook counts the starts in the session transcript and
asks at number GRENZE+1, 2*GRENZE+1, 4*GRENZE+1 and so on, twice as far apart each time: whoever has allowed 20
wants many. In between it stays silent.

Of 887 real sessions only 56 started subagents at all (median 5, a few over 100). With a limit of 10 that came to
about one question per working day. POLIER_AGENTEN_MAX changes the limit, 0 turns the hook off.
A running crew (Kolonne) does not count: there, parallel subagents are the task.

In large projects the same hook appends the code map for the task to the subagent's prompt (mit_lageplan):
two hooks on the same call run in parallel, and only one may change the input. For the same reason it also sets
the model from POLIER_SUBAGENTEN_MODELL here and caps the role agents (wunschmodell), and with
POLIER_HANDWERKER=an it redirects subagents without a role of their own to the builder (als_handwerker).
Python standard library only.
"""

import json
import os
import sys
import time

from sprache import t

GRENZE = 10
WERKZEUGE = ("Agent", "Task")
STUFEN = ("haiku", "sonnet", "opus", "fable")  # cheap to expensive
ERBEN = ("general-purpose", "Explore", "Plan")  # types that inherit the session's model unless told otherwise
# Polier's role agents and their model. Must match model in agents/<name>.md, a test checks it.
ROLLEN = {"handwerker": "opus", "rechercheur": "sonnet", "schreiber": "haiku"}


def grenze():
    try:
        return max(0, int(os.environ.get("POLIER_AGENTEN_MAX", GRENZE)))
    except ValueError:
        return GRENZE


def bisherige_starts(protokoll, dieser=None):
    """Counts the session's subagent starts before the call that is being checked.

    If several start in one message, the whole batch is already in the transcript. If the later ones counted too,
    none would get the number at the limit, and the question would never be asked.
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
        return 0  # without a readable transcript, better stay silent than count wrong
    return starts


def rueckfrage(daten, projekt):
    """The reason for a question if this start crosses the limit, otherwise None."""
    maximum = grenze()
    if not maximum:
        return None
    nummer = bisherige_starts(daten.get("transcript_path"), daten.get("tool_use_id")) + 1
    vielfaches, rest = divmod(nummer - 1, maximum)
    if rest or not vielfaches or vielfaches & (vielfaches - 1):  # only 1, 2, 4, 8 … times the limit
        return None
    from abnahme_stop import pausiert

    if pausiert(os.path.join(projekt, ".polier")):
        return None  # a crew is running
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
    """The input of the call with the code map for the task added to the prompt, or None.

    A subagent's task is only visible here, not at SubagentStart. In large projects that do not get a full code
    map, lageplan.zum_auftrag therefore picks the files for the task at this point.
    """
    from sitzungsstart import an

    eingabe = daten.get("tool_input")
    if not isinstance(eingabe, dict) or not isinstance(eingabe.get("prompt"), str):
        return None
    if not (an("POLIER_SUBAGENTEN") and an("POLIER_LAGEPLAN")):
        return None
    if str(eingabe.get("subagent_type")).rsplit(":", 1)[-1] == "gutachter":
        return None  # the reviewer checks cold
    from lageplan import zum_auftrag

    plan = zum_auftrag(projekt, eingabe["prompt"])
    return {**eingabe, "prompt": f"{eingabe['prompt']}\n\n{plan}"} if plan else None


def sitzungsmodell(protokoll):
    """The model family the session last ran on, from the end of the transcript. None if unclear."""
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
    """The model from POLIER_SUBAGENTEN_MODELL if the call names none and the session runs on a more expensive one.

    In our own history 73% of the subagent tokens ran on Opus, because a subagent without a setting inherits the
    session's model. With this setting the expensive model becomes a deliberate choice: if a task needs it, set
    model in the call. Types with a model of their own (other plugins' agents, the reviewer) stay as they are.

    Polier's role agents have a fixed model. If the session runs on a cheaper one, they get the session's model:
    someone working on Sonnet should not end up on Opus through a subagent.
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
        return None  # never raise to a more expensive model
    return wunsch


def als_handwerker(daten):
    """Whether this subagent should start as the builder: POLIER_HANDWERKER=an and no type of its own in the call.

    A general-purpose agent loads every tool schema, the skill list and the list of deferred tools at start and
    sends them with every request: 71,000 tokens in a session with a browser and MCP servers.
    The builder has a fixed tool list and starts much lighter. In our own history 89% of 437 general-purpose
    agents got by with this list. A word list meant to tell from the task who needs a browser or MCP exempted
    235 agents needlessly and still redirected 7 wrongly: that is why there is none.
    Whatever the builder lacks, it reports as open.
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
        sys.exit(0)  # neither the counter nor the code map is a reason to hold up a subagent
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
    modell = wunschmodell(daten)  # before redirecting: POLIER_SUBAGENTEN_MODELL applies to the type Claude chose
    if als_handwerker(daten):
        eingabe = {**(eingabe or daten["tool_input"]), "subagent_type": "polier:handwerker"}
        modell = modell or wunschmodell({**daten, "tool_input": eingabe})  # as a role, never above the session
    if modell:
        eingabe = {**(eingabe or daten["tool_input"]), "model": modell}
    if eingabe:
        antwort["updatedInput"] = eingabe  # replaces the whole input, hence all fields
    if antwort:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **antwort}}))  # ASCII JSON
    sys.exit(0)


if __name__ == "__main__":
    main()
