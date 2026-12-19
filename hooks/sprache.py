"""Polier speaks English, or German with POLIER_SPRACHE=de.

Every text stands in both languages right where it is used, t("deutsch", "english"): no tables, no keys, and whoever
reads the code sees both versions side by side. Deliberately tiny, so that every hook can load it cheaply.
"""

import os


def sprache():
    """'de' or 'en'."""
    return "de" if os.environ.get("POLIER_SPRACHE", "").strip().lower().startswith("de") else "en"


def t(de, en):
    return de if sprache() == "de" else en
