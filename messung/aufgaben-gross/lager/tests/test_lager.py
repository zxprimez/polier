import json
import tempfile
import unittest
from pathlib import Path

from lager.bericht import zeilen
from lager.bestand import Bestand
from lager.speicher import lade, speichere


def lager():
    bestand = Bestand()
    bestand.einlagern("schraube", 10)
    bestand.einlagern("mutter", 4)
    return bestand


class Reservieren(unittest.TestCase):
    def test_verfuegbar_ist_bestand_minus_reservierungen(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        bestand.reservieren("schraube", 3, "Monika Mustermann")
        self.assertEqual(bestand.verfuegbar("schraube"), 3)
        self.assertEqual(bestand.menge("schraube"), 10)
        self.assertEqual(bestand.verfuegbar("mutter"), 4)
        self.assertEqual(bestand.verfuegbar("unbekannt"), 0)

    def test_nur_verfuegbares_laesst_sich_reservieren(self):
        bestand = lager()
        bestand.reservieren("schraube", 8, "Max Mustermann")
        with self.assertRaises(ValueError):
            bestand.reservieren("schraube", 3, "Monika Mustermann")
        for menge in (0, -1):
            with self.assertRaises(ValueError):
                bestand.reservieren("schraube", menge, "Monika Mustermann")
        self.assertEqual(bestand.verfuegbar("schraube"), 2)

    def test_zweite_reservierung_desselben_kunden_kommt_dazu(self):
        bestand = lager()
        bestand.reservieren("schraube", 2, "Max Mustermann")
        bestand.reservieren("schraube", 3, "Max Mustermann")
        self.assertEqual(bestand.freigeben("schraube", "Max Mustermann"), 5)

    def test_freigeben_gibt_die_menge_zurueck(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        self.assertEqual(bestand.freigeben("schraube", "Monika Mustermann"), 0)
        self.assertEqual(bestand.freigeben("schraube", "Max Mustermann"), 4)
        self.assertEqual(bestand.freigeben("schraube", "Max Mustermann"), 0)
        self.assertEqual(bestand.verfuegbar("schraube"), 10)


class Entnehmen(unittest.TestCase):
    def test_ohne_kunde_nur_verfuegbare_ware(self):
        bestand = lager()
        bestand.reservieren("schraube", 7, "Max Mustermann")
        with self.assertRaises(ValueError):
            bestand.entnehmen("schraube", 4)
        bestand.entnehmen("schraube", 3)
        self.assertEqual((bestand.menge("schraube"), bestand.verfuegbar("schraube")), (7, 0))

    def test_mit_kunde_zuerst_die_reservierung(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        bestand.reservieren("schraube", 3, "Monika Mustermann")
        bestand.entnehmen("schraube", 2, kunde="Max Mustermann")
        self.assertEqual((bestand.menge("schraube"), bestand.verfuegbar("schraube")), (8, 3))
        bestand.entnehmen("schraube", 4, kunde="Max Mustermann")  # 2 reserved, 2 from the available goods
        self.assertEqual((bestand.menge("schraube"), bestand.verfuegbar("schraube")), (4, 1))
        self.assertEqual(bestand.freigeben("schraube", "Max Mustermann"), 0)
        self.assertEqual(bestand.freigeben("schraube", "Monika Mustermann"), 3)

    def test_reicht_es_nicht_aendert_sich_nichts(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        bestand.reservieren("schraube", 5, "Monika Mustermann")
        with self.assertRaises(ValueError):
            bestand.entnehmen("schraube", 6, kunde="Max Mustermann")  # 4 reserved + 1 available
        self.assertEqual((bestand.menge("schraube"), bestand.verfuegbar("schraube")), (10, 1))
        self.assertEqual(bestand.freigeben("schraube", "Max Mustermann"), 4)


class BerichtUndSpeicher(unittest.TestCase):
    def test_bericht_nennt_reserviertes_nur_wenn_es_welches_gibt(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        bestand.reservieren("schraube", 1, "Monika Mustermann")
        self.assertEqual(zeilen(bestand), ["mutter: 4", "schraube: 10 (reserviert: 5)"])
        bestand.freigeben("schraube", "Max Mustermann")
        bestand.freigeben("schraube", "Monika Mustermann")
        self.assertEqual(zeilen(bestand), ["mutter: 4", "schraube: 10"])

    def test_speichern_und_laden_behalten_reservierungen(self):
        bestand = lager()
        bestand.reservieren("schraube", 4, "Max Mustermann")
        pfad = str(Path(tempfile.mkdtemp()) / "lager.json")
        speichere(bestand, pfad)
        geladen = lade(pfad)
        self.assertEqual((geladen.menge("schraube"), geladen.verfuegbar("schraube")), (10, 6))
        self.assertEqual(geladen.freigeben("schraube", "Max Mustermann"), 4)

    def test_altes_format_laedt_weiter(self):
        pfad = Path(tempfile.mkdtemp()) / "alt.json"
        pfad.write_text(json.dumps({"menge": {"schraube": 5}}), encoding="utf-8")
        geladen = lade(str(pfad))
        self.assertEqual((geladen.menge("schraube"), geladen.verfuegbar("schraube")), (5, 5))


if __name__ == "__main__":
    unittest.main()
