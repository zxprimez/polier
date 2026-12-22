"""Polier design decisions: which variants the person chose and which rules they confirmed.

skills/varianten/entscheidung.py writes them, the session start passes an excerpt to sessions and subagents. The file
lives in the main checkout, so that work in several Git worktrees shares it.
"""

import os
import re

from sprache import t

GRENZE = 900  # characters, about 250 tokens
REGELN = ("- Regel:", "- Rule:")


def hauptordner(projekt):
    """The main checkout for a Git worktree, otherwise the folder itself."""
    try:
        with open(os.path.join(projekt, ".git"), encoding="utf-8") as f:
            ziel = f.read().strip()
    except OSError:
        return projekt  # a normal checkout has a folder there
    m = re.match(r"gitdir: (.+)[/\\]\.git[/\\]worktrees[/\\][^/\\]+$", ziel)
    haupt = os.path.join(projekt, m.group(1)) if m else projekt
    return haupt if os.path.isdir(haupt) else projekt


def datei(projekt):
    return os.path.join(hauptordner(projekt), ".polier", "entscheidungen.md")


def lies(projekt):
    try:
        with open(datei(projekt), encoding="utf-8", errors="replace") as f:
            return [z.strip() for z in f if z.startswith("- ")]
    except OSError:
        return []


def entscheidungen(projekt):
    """Rules first, then the latest decisions, at most GRENZE characters. None if there are none."""
    zeilen = lies(projekt)
    regeln = [z for z in zeilen if z.startswith(REGELN)]
    kopf = t(
        "Design-Entscheidungen des Nutzers (.polier/entscheidungen.md im Haupt-Checkout). Regeln gelten für neue UI:",
        "The person's design decisions (.polier/entscheidungen.md in the main checkout). Rules apply to new UI:",
    )
    auswahl, platz = [], GRENZE - len(kopf)
    for z in regeln[::-1] + [z for z in zeilen if z not in regeln][::-1]:  # the latest first
        z = z[:240]
        if len(z) + 1 > platz:
            break
        auswahl.append(z)
        platz -= len(z) + 1
    return "\n".join([kopf, *auswahl]) if auswahl else None
