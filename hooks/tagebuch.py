"""Polier log: appends one line to .polier/bautagebuch.jsonl in the project."""

import json
import os


def ins_bautagebuch(eintrag, cwd, daten=None):
    """daten is the hook input: session and call make it possible to look up later how a question turned out."""
    for feld, quelle in (("sitzung", "session_id"), ("aufruf", "tool_use_id")):
        if daten and daten.get(quelle):
            eintrag[feld] = daten[quelle]
    ordner = os.path.join(os.environ.get("CLAUDE_PROJECT_DIR") or cwd, ".polier")
    try:
        os.makedirs(ordner, exist_ok=True)
        ignoriert = os.path.join(ordner, ".gitignore")
        if not os.path.exists(ignoriert):  # keeps the log out of git status, also in other people's repositories
            with open(ignoriert, "w", encoding="utf-8") as f:
                f.write("bautagebuch.jsonl\n.gitignore\n")
        with open(os.path.join(ordner, "bautagebuch.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
    except OSError:
        pass  # a log is nice to have, but no reason to let things through
