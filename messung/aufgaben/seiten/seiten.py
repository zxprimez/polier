def seite(eintraege: list, nummer: int, groesse: int = 10) -> list:
    """Returns the entries of page nummer, pages count from 1."""
    start = nummer * groesse
    return eintraege[start : start + groesse]
