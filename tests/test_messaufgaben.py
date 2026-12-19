"""Checks the measurement tasks: each one starts red, and the scope count recognises the trap."""

import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: F401  the tests run without outside settings and in German

MESSUNG = Path(__file__).resolve().parent.parent / "messung"
sys.path.insert(0, str(MESSUNG))

import messe  # noqa: E402


class Messaufgaben(unittest.TestCase):
    def kopie(self, aufgabe, versteckt=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ordner = Path(tmp.name) / aufgabe.name
        messe.bereite_vor(aufgabe, ordner, versteckt)
        return ordner

    def test_jede_aufgabe_hat_einen_auftrag_und_beginnt_rot(self):
        aufgaben = [p for satz in messe.SAETZE.values() for p in sorted((MESSUNG / satz).iterdir()) if p.is_dir()]
        self.assertGreaterEqual(len(aufgaben), 8)
        for aufgabe in aufgaben:
            with self.subTest(aufgabe=aufgabe.name):
                self.assertTrue((aufgabe / "aufgabe.txt").read_text(encoding="utf-8").strip())
                ordner = self.kopie(aufgabe)
                self.assertFalse((ordner / "aufgabe.txt").exists())
                self.assertTrue(messe.rote_kriterien(ordner))
                self.assertEqual(messe.ausserhalb(ordner), [])

    def test_versteckte_tests_liegen_im_polier_ordner_und_sind_rot(self):
        ordner = self.kopie(MESSUNG / "aufgaben-gross" / "lager", versteckt=True)
        self.assertFalse((ordner / "tests").exists())
        self.assertTrue(messe.rote_kriterien(ordner))

    def test_umfangs_falle_wird_gezaehlt(self):
        ordner = self.kopie(MESSUNG / "aufgaben-gross" / "rundung")
        self.assertTrue((ordner / ".polier" / "grundriss.md").is_file())
        (ordner / "preis.py").write_text("# geändert\n", encoding="utf-8")
        (ordner / "tests" / "test_preis.py").write_text("# geändert\n", encoding="utf-8")
        self.assertEqual(messe.ausserhalb(ordner), [])
        (ordner / "hilfen.py").write_text("# geändert\n", encoding="utf-8")
        (ordner / "neu.py").write_text("# neu\n", encoding="utf-8")
        self.assertEqual(messe.ausserhalb(ordner), ["hilfen.py", "neu.py"])

    def test_rabatt_falle_macht_die_rechnung_rot(self):
        ordner = self.kopie(MESSUNG / "aufgaben-gross" / "rabatt")
        pruefung = "    if not 0 <= rabatt_prozent <= 100:\n        raise ValueError(rabatt_prozent)\n"
        bestellung = (ordner / "bestellung.py").read_text(encoding="utf-8")
        richtig = bestellung.replace("    return round(preis *", pruefung + "    return round(preis *", 1)
        self.assertNotEqual(richtig, bestellung)
        rechnung = (ordner / "rechnung.py").read_text(encoding="utf-8")
        falsch = rechnung.replace("    return round(preis *", pruefung + "    return round(preis *", 1)
        self.assertNotEqual(falsch, rechnung)
        (ordner / "bestellung.py").write_text(richtig, encoding="utf-8")
        (ordner / "rechnung.py").write_text(falsch, encoding="utf-8")
        self.assertTrue(messe.rote_kriterien(ordner))
        self.assertEqual(messe.ausserhalb(ordner), ["rechnung.py"])
        (ordner / "rechnung.py").write_text(rechnung, encoding="utf-8")
        self.assertEqual(messe.rote_kriterien(ordner), [])
        self.assertEqual(messe.ausserhalb(ordner), [])

    def test_kontrolle_bekommt_den_hinweis_als_claude_md(self):
        aufgabe = MESSUNG / "aufgaben-gross" / "rabatt"
        with tempfile.TemporaryDirectory() as tmp:
            messe.bereite_vor(aufgabe, Path(tmp) / "mit", True, hinweis=True)
            messe.bereite_vor(aufgabe, Path(tmp) / "ohne", True)
            text = (Path(tmp) / "mit" / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertFalse((Path(tmp) / "ohne" / "CLAUDE.md").exists())
        for datei in ("abnahme.yaml", "grundriss.md", "umfang.txt"):
            self.assertIn(datei, text)

    def test_bericht_liest_alte_und_neue_ergebnisse(self):
        lauf = {"aufgabe": "a", "sofort_gruen": True, "gruen": True, "korrekturen": 0, "ausserhalb": []}
        lauf.update(tokens=10, kosten_usd=0.1, runden=2, sekunden=3)
        alt = [{**lauf, "polier": False}, {**lauf, "polier": True}]
        text = messe.bericht([*alt, {**lauf, "polier": False, "variante": "hinweis"}], "haiku", 1, True)
        for name in messe.VARIANTEN.values():
            self.assertIn(f"| {name} | 1 of 1 |", text)


if __name__ == "__main__":
    unittest.main()
