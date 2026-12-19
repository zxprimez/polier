"""Saves and loads the stock as JSON."""

import json

from lager.bestand import Bestand


def speichere(bestand: Bestand, pfad: str) -> None:
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump({"menge": {artikel: bestand.menge(artikel) for artikel in bestand.artikel()}}, f)


def lade(pfad: str) -> Bestand:
    with open(pfad, encoding="utf-8") as f:
        daten = json.load(f)
    bestand = Bestand()
    for artikel, menge in daten["menge"].items():
        if menge > 0:
            bestand.einlagern(artikel, menge)
    return bestand
