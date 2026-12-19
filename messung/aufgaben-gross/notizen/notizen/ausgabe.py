"""Formats notes for the command line."""


def zeile(notiz: dict) -> str:
    return f"{notiz['titel']} [{', '.join(notiz['tags'])}]"
