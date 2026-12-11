"""Prüft das Skizzen-Skript: gültiges, in sich verlinktes HTML aus der JSON-Beschreibung."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

SKRIPT = Path(__file__).resolve().parent.parent / "skills" / "skizze" / "skizze.py"
sys.path.insert(0, str(SKRIPT.parent))

import skizze  # noqa: E402

BEISPIEL = {
    "projekt": "Leihliste <Test>",
    "ablaeufe": [
        {
            "name": "Werkzeug verleihen",
            "rolle": "Verleiher",
            "schritte": [
                {
                    "titel": "Werkzeug und Person eintragen",
                    "felder": [
                        {"name": "Werkzeug", "wert": 'Bohrmaschine "Profi"'},
                        {"name": "Person", "wert": "Max Mustermann"},
                    ],
                    "aktion": "Ausleihe speichern",
                    "regel": "Ein Werkzeug ist nie an zwei Personen gleichzeitig verliehen.",
                    "fehler": [
                        {
                            "aktion": "Verliehenes Werkzeug wählen",
                            "titel": "Schon verliehen",
                            "meldung": "Die Bohrmaschine ist bei Monika Mustermann.",
                        }
                    ],
                },
                {"titel": "Die Liste zeigt den Eintrag", "text": "Bohrmaschine, Max Mustermann, heute"},
            ],
        },
        {"name": "Zurückgeben", "schritte": [{"titel": "Rückgabe ist eingetragen"}]},
    ],
}


class Bauen(unittest.TestCase):
    def test_alle_ziele_fuehren_zu_einem_bildschirm(self):
        seite, bildschirme, fehler = skizze.baue(BEISPIEL)
        self.assertEqual((bildschirme, fehler), (4, 1))
        kennungen = set(re.findall(r'<section class="bildschirm" id="([^"]+)"', seite))
        self.assertEqual(kennungen, {"a1-s1", "a1-s1-f1", "a1-s2", "a2-s1"})
        self.assertTrue(set(re.findall(r'data-ziel="([^"]+)"', seite)) <= kennungen)
        self.assertIn('class="weiter" data-ziel="a1-s2">Ausleihe speichern<', seite)
        self.assertIn('data-ziel="a1-s1">Erneut versuchen<', seite)  # der Fehlerfall führt zurück zu seinem Schritt
        self.assertIn('data-ziel="a1-s1">Zurück zum Anfang<', seite)  # der letzte Schritt führt zum Anfang

    def test_texte_werden_maskiert_und_die_seite_bleibt_eigenstaendig(self):
        seite, _, _ = skizze.baue(BEISPIEL)
        self.assertIn("Leihliste &lt;Test&gt;", seite)
        self.assertIn('value="Bohrmaschine &quot;Profi&quot;"', seite)
        self.assertNotRegex(seite, r"https?://|<link|<img|src=")
        self.assertEqual(seite.count("<label>"), 2)
        self.assertIn('lang="de"', seite)

    def test_luecken_werden_benannt(self):
        self.assertEqual(skizze.pruefe(BEISPIEL), [])
        kaputt = json.loads(json.dumps(BEISPIEL))
        del kaputt["ablaeufe"][0]["schritte"][0]["aktion"]
        del kaputt["ablaeufe"][0]["schritte"][0]["fehler"][0]["meldung"]
        kaputt["ablaeufe"][1]["schritte"] = []
        befunde = "\n".join(skizze.pruefe(kaputt))
        self.assertIn('Schritt 1: "aktion" fehlt', befunde)
        self.assertIn('Fehlerfall 1: "meldung" fehlt', befunde)
        self.assertIn('"Zurückgeben": "schritte" fehlt', befunde)
        self.assertIn("ablaeufe", skizze.pruefe({})[0])


class Aufruf(unittest.TestCase):
    def test_skript_schreibt_die_seite_oder_nennt_die_luecken(self):
        with tempfile.TemporaryDirectory() as ordner:
            polier = Path(ordner) / ".polier"
            polier.mkdir()
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertEqual(ergebnis.returncode, 1)
            self.assertIn("skizze.json fehlt", ergebnis.stderr)
            (polier / "skizze.json").write_text(
                json.dumps({"projekt": "x", "ablaeufe": [{"name": "A"}]}), encoding="utf-8"
            )
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertEqual(ergebnis.returncode, 1)
            self.assertIn('"schritte" fehlt', ergebnis.stderr)
            (polier / "skizze.json").write_text(json.dumps(BEISPIEL), encoding="utf-8")
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertIn("2 Abläufe, 4 Bildschirme, davon 1 Fehlerfälle", ergebnis.stdout)
            self.assertTrue((polier / "skizze.html").read_text(encoding="utf-8").startswith("<!doctype html>"))

    def test_englische_seite_mit_polier_sprache(self):
        with tempfile.TemporaryDirectory() as ordner:
            polier = Path(ordner) / ".polier"
            polier.mkdir()
            (polier / "skizze.json").write_text(json.dumps(BEISPIEL), encoding="utf-8")
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, "POLIER_SPRACHE": "en"},
            )
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertIn("2 flows, 4 screens, 1 of them error cases", ergebnis.stdout)
            seite = (polier / "skizze.html").read_text(encoding="utf-8")
            self.assertIn('<html lang="en">', seite)
            self.assertIn("Step 1 of", seite)


if __name__ == "__main__":
    unittest.main()
