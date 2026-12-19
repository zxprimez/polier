"""Shared helpers for preis.py and statistik.py."""


def runde(wert: float, stellen: int = 2) -> float:
    return round(wert, stellen)
