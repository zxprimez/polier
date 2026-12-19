"""Prices for the invoice."""

from hilfen import runde


def brutto(netto: float, steuersatz: float = 0.19) -> float:
    """Gross price in euros, rounded to the cent."""
    return runde(netto * (1 + steuersatz))
