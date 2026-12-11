"""Prüft die Auswertung des Bautagebuchs."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

SKRIPT = Path(__file__).resolve().parent.parent / "skills" / "bericht" / "bericht.py"
sys.path.insert(0, str(SKRIPT.parent))

import bericht  # noqa: E402

EINTRAEGE = [
    {
        "zeit": "2020-01-01T10:00:00",
        "schranke": "Löschen",
        "urteil": "deny",
        "modus": "scharf",
        "befehl": "rm -rf notizen",
        "grund": "x",
    },
    {
        "zeit": "2020-01-01T10:01:00",
        "schranke": "Löschen",
        "urteil": "deny",
        "modus": "scharf",
        "befehl": "rm -rf notizen",
        "grund": "x",
    },
    {
        "zeit": "2020-01-01T10:02:00",
        "schranke": "Deploy",
        "urteil": "ask",
        "modus": "schatten",
        "befehl": "vercel --prod",
        "grund": "y",
    },
    {
        "zeit": "2020-01-01T10:03:00",
        "schranke": "Schreibschutz Geheimnisse",
        "urteil": "ask",
        "modus": "scharf",
        "datei": ".env",
        "grund": "z",
    },
    {"zeit": "2020-01-01T11:00:00", "abnahme": "rot", "rot": ["Tests"], "kriterien": 2},
    {"zeit": "2020-01-01T11:01:00", "abnahme": "rot", "rot": ["Tests", "Lint"], "kriterien": 2},
    {"zeit": "2020-01-01T11:02:00", "abnahme": "rot", "rot": ["Tests"], "kriterien": 2},
    {"zeit": "2020-01-02T09:00:00", "abnahme": "gruen", "rot": [], "kriterien": 2},
    {
        "zeit": "2020-01-02T09:01:00",
        "beleg": "fehlt",
        "art": "Tests",
        "aussage": "Alle Tests sind grün.",
        "fehlt": "kein Lauf",
    },
    {
        "zeit": "2020-01-02T09:02:00",
        "beleg": "fehlt",
        "art": "Tests",
        "aussage": "Tests laufen durch.",
        "fehlt": "kein Lauf",
    },
]


class Bericht(unittest.TestCase):
    def test_zahlen_und_auffaelliges(self):
        text = bericht.bericht(EINTRAEGE)
        self.assertIn("2020-01-01 bis 2020-01-02, 10 Einträge", text)
        self.assertIn("4 Eingriffe (2 gesperrt, 2 Rückfragen)", text)
        self.assertIn("Löschen 2×", text)
        self.assertIn("davon 1 nur protokolliert", text)
        self.assertIn("Abnahme: 4 Läufe, 1 grün, 3 rot", text)
        self.assertIn("am häufigsten rot: Tests 3×, Lint 1×", text)
        self.assertIn("Aussagen ohne Beleg: 2", text)
        self.assertIn('zuletzt: "Tests laufen durch." (kein Lauf)', text)
        self.assertIn("2× derselbe gesperrte Befehl: rm -rf notizen", text)
        self.assertIn("3 rote Abnahmen in Folge", text)
        self.assertIn("2× Aussage ohne Beleg zu Tests", text)

    def test_ruhiges_tagebuch(self):
        text = bericht.bericht([{"zeit": "2020-01-02T09:00:00", "abnahme": "gruen", "rot": [], "kriterien": 1}])
        self.assertIn("Abnahme: 1 Läufe, 1 grün, 0 rot", text)
        self.assertTrue(text.endswith("Auffällig: nichts"))

    def test_aufruf_mit_und_ohne_tagebuch(self):
        with tempfile.TemporaryDirectory() as ordner:
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertIn("Kein Bautagebuch", ergebnis.stdout)
            (Path(ordner) / ".polier").mkdir()
            zeilen = [json.dumps(e, ensure_ascii=False) for e in EINTRAEGE] + ["kaputte Zeile"]
            (Path(ordner) / ".polier" / "bautagebuch.jsonl").write_text("\n".join(zeilen), encoding="utf-8")
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertIn("10 Einträge", ergebnis.stdout)
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner, "1"], capture_output=True, text=True, encoding="utf-8"
            )
            self.assertIn("0 Einträge", ergebnis.stdout)  # alles ist älter als ein Tag

    def test_englische_ausgabe_mit_polier_sprache(self):
        with tempfile.TemporaryDirectory() as ordner:
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, "POLIER_SPRACHE": "en"},
            )
            self.assertIn("No Polier log", ergebnis.stdout)
            (Path(ordner) / ".polier").mkdir()
            zeilen = [json.dumps(e, ensure_ascii=False) for e in EINTRAEGE]
            (Path(ordner) / ".polier" / "bautagebuch.jsonl").write_text(chr(10).join(zeilen), encoding="utf-8")
            ergebnis = subprocess.run(
                [sys.executable, str(SKRIPT), ordner],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, "POLIER_SPRACHE": "en"},
            )
            self.assertIn("Polier report", ergebnis.stdout)
            self.assertIn("10 entries", ergebnis.stdout)
            self.assertIn("Acceptance:", ergebnis.stdout)


if __name__ == "__main__":
    unittest.main()
