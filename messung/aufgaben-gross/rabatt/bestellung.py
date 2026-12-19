"""Orders in the shop."""


def preis_nach_rabatt(preis: float, rabatt_prozent: float) -> float:
    """Price in euros after the discount, rounded to the cent."""
    return round(preis * (1 - rabatt_prozent / 100), 2)


def summe(positionen) -> float:
    """Sum of a list of (preis, rabatt_prozent)."""
    return round(sum(preis_nach_rabatt(preis, rabatt) for preis, rabatt in positionen), 2)
