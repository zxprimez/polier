"""Stock report as lines of text."""


def zeilen(bestand) -> list[str]:
    return [f"{artikel}: {bestand.menge(artikel)}" for artikel in bestand.artikel()]
