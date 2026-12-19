"""Invoice lines."""


def zeilenbetrag(preis: float, menge: int, rabatt_prozent: float) -> float:
    """Amount of an invoice line in euros."""
    return round(preis * menge * (1 - rabatt_prozent / 100), 2)


def rechnungssumme(zeilen) -> float:
    """Sum of a list of (preis, menge, rabatt_prozent)."""
    return round(sum(zeilenbetrag(preis, menge, rabatt) for preis, menge, rabatt in zeilen), 2)
