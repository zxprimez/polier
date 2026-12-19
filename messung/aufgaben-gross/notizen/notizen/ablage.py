"""Reads notes from a JSON file: a list of {"titel", "text", "tags"}."""

import json


def lade(pfad: str) -> list[dict]:
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)
