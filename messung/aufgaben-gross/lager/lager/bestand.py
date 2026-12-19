"""Stock per article."""


class Bestand:
    def __init__(self):
        self._menge = {}

    def einlagern(self, artikel: str, menge: int) -> None:
        if menge <= 0:
            raise ValueError("Menge muss positiv sein")
        self._menge[artikel] = self._menge.get(artikel, 0) + menge

    def entnehmen(self, artikel: str, menge: int) -> None:
        if menge <= 0:
            raise ValueError("Menge muss positiv sein")
        if self._menge.get(artikel, 0) < menge:
            raise ValueError("nicht genug Bestand")
        self._menge[artikel] -= menge

    def menge(self, artikel: str) -> int:
        return self._menge.get(artikel, 0)

    def artikel(self) -> list[str]:
        return sorted(self._menge)
