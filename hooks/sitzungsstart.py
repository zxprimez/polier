#!/usr/bin/env python3
"""Polier session start: tells Claude that there is a plan, where the project stands and what already exists.

SessionStart and SubagentStart hook. The note about the plan costs about 50 tokens and only appears with
.polier/grundriss.md. The project status from stand.py costs at most about 400 tokens and only appears if there are
notes with a status (POLIER_STAND=aus turns it off). The code map from lageplan.py also costs at most about
400 tokens and only appears in projects whose source files fit its limit (POLIER_LAGEPLAN=aus turns it off).
Design decisions from .polier/entscheidungen.md come with the status, at most about 250 tokens.
In return, Claude does not have to find and read plan, notes and structure itself, not even after the
conversation has been compacted.

Subagents start without any of this and explore the project anew every time. So they get scope, project status and
code map at the start (POLIER_SUBAGENTEN=aus turns that off). The reviewer is excluded: it should check the change
cold.
Python standard library only.
"""

import json
import os
import sys

from sprache import t


def an(name):
    return os.environ.get(name, "an").lower() != "aus"


def kontext(projekt):
    """Project status, design decisions and code map, depending on the settings."""
    teile = []
    if an("POLIER_STAND"):
        from entscheidungen import entscheidungen
        from stand import stand

        teile += [stand(projekt), entscheidungen(projekt)]
    if an("POLIER_LAGEPLAN"):
        from lageplan import lageplan

        teile.append(lageplan(projekt))
    return teile


def modellwahl():
    """Tells the session that subagents no longer inherit its model: otherwise it never picks the expensive one."""
    from agentenbudget import STUFEN

    wunsch = os.environ.get("POLIER_SUBAGENTEN_MODELL", "").lower()
    if wunsch not in STUFEN:
        return None
    return t(
        f"Hinweis von Polier: Subagenten ohne Modellangabe starten auf {wunsch} (POLIER_SUBAGENTEN_MODELL). Braucht "
        "ein Auftrag das Modell dieser Sitzung, etwa knifflige Code- oder Architekturarbeit, setz model im Aufruf.",
        f"Note from Polier: subagents without a model setting start on {wunsch} (POLIER_SUBAGENTEN_MODELL). If a "
        "brief needs this session's model, for example tricky code or architecture work, set model in the call.",
    )


def hinweis(projekt):
    return "\n".join(x for x in [bauplan(projekt), modellwahl(), *kontext(projekt)] if x) or None


def bauplan(projekt):
    ordner = os.path.join(projekt, ".polier")
    if not os.path.isfile(os.path.join(ordner, "grundriss.md")):
        return None
    from abnahme_stop import Unlesbar, lies_kriterien  # only here: without a plan the hook is done at once

    text = t(
        "Hinweis von Polier: Für dieses Projekt gibt es einen Bauplan in .polier/grundriss.md.",
        "Note from Polier: this project has a plan in .polier/grundriss.md.",
    )
    try:
        with open(os.path.join(ordner, "abnahme.yaml"), encoding="utf-8") as f:
            namen = [k["name"] for k in lies_kriterien(f.read())]
    except (OSError, Unlesbar):
        namen = []
    if namen:
        text += t(
            f" Beim Beenden prüft die Abnahme {len(namen)} Kriterien aus .polier/abnahme.yaml: {', '.join(namen[:8])}.",
            f" On finishing, the acceptance check runs {len(namen)} criteria from .polier/abnahme.yaml: "
            f"{', '.join(namen[:8])}.",
        )
    if os.path.isfile(os.path.join(ordner, "umfang.txt")):
        text += t(
            " Der Umfang steht in .polier/umfang.txt: Was darüber hinausgeht, wird genannt statt gebaut.",
            " The scope is in .polier/umfang.txt: anything beyond it is reported instead of built.",
        )
    return text


def fuer_subagent(projekt, art=""):
    """What a subagent gets at the start. It sees neither the session start nor the session's CLAUDE.md notes."""
    if not an("POLIER_SUBAGENTEN") or str(art).rsplit(":", 1)[-1] == "gutachter":
        return None
    from schreibschutz import umfangsmuster

    muster = umfangsmuster(projekt)
    umfang = (
        t(
            f"Der Bauplan sieht Änderungen nur an diesen Dateien vor (.polier/umfang.txt): {', '.join(muster[:12])}. "
            "Was darüber hinausgeht, nennst du im Ergebnis, statt es zu ändern.",
            f"The plan provides for changes only to these files (.polier/umfang.txt): {', '.join(muster[:12])}. "
            "Anything beyond that you report in your result instead of changing it.",
        )
        if muster
        else None
    )
    teile = [x for x in [umfang, *kontext(projekt)] if x]
    if not teile:
        return None
    # The status lists open items of the project: without this sentence a subagent could take them for its task
    kopf = t(
        "Hinweis von Polier, nur zur Einordnung des Projekts. Dein Auftrag bleibt der aus der Anweisung.",
        "Note from Polier, only to orient you in the project. Your brief remains the one from the instruction.",
    )
    return "\n".join([kopf, *teile])


def main():
    try:
        daten = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        projekt = os.environ.get("CLAUDE_PROJECT_DIR") or daten.get("cwd") or os.getcwd()
        ereignis = "SubagentStart" if daten.get("hook_event_name") == "SubagentStart" else "SessionStart"
    except (ValueError, AttributeError):
        sys.exit(0)  # a note is no reason to hold up the session
    text = fuer_subagent(projekt, daten.get("agent_type")) if ereignis == "SubagentStart" else hinweis(projekt)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": ereignis, "additionalContext": text}}))
    sys.exit(0)


if __name__ == "__main__":
    main()
