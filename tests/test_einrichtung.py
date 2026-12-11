"""Prüft die Einrichtung: Übersicht, Vorschau, Schreiben mit Sicherung und die Sperre für lockernde Schalter."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

WURZEL = Path(__file__).resolve().parent.parent
SKRIPT = WURZEL / "skills" / "einrichtung" / "einrichtung.py"
sys.path.insert(0, str(SKRIPT.parent))

import einrichtung  # noqa: E402

VORHER = {"hooks": {"PreToolUse": [{"matcher": "Bash"}]}, "env": {"ANDERES": "<<GEHEIM>>"}, "theme": "dark"}


class Einrichtung(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.datei = Path(self.tmp.name) / "settings.json"
        self.datei.write_text(json.dumps(VORHER, indent=4) + "\n", encoding="utf-8")

    def lauf(self, *argumente, **umgebung):
        ergebnis = subprocess.run(
            [sys.executable, str(SKRIPT), "--datei", str(self.datei), *argumente],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            env={**os.environ, **umgebung},
            timeout=20,
        )
        return ergebnis.returncode, ergebnis.stdout.decode("utf-8")

    def inhalt(self):
        return json.loads(self.datei.read_text(encoding="utf-8"))

    def sicherungen(self):
        return list(self.datei.parent.glob("settings.json.*.polier.bak"))

    def test_liste_deckt_sich_mit_hooks_und_beiden_readmes(self):
        in_hooks = set()
        for datei in (WURZEL / "hooks").glob("*.py"):
            in_hooks |= set(re.findall(r"POLIER_[A-Z_]+", datei.read_text(encoding="utf-8")))
        self.assertEqual(set(einrichtung.NAMEN), in_hooks)
        for readme in ("README.md", "README.en.md"):
            text = (WURZEL / readme).read_text(encoding="utf-8")
            for name in einrichtung.NAMEN:
                self.assertIn(f"| `{name}` |", text, readme)

    def test_uebersicht_zeigt_datei_und_wirkenden_wert(self):
        self.datei.write_text(json.dumps({"env": {"POLIER_MODUS": "schatten"}}), encoding="utf-8")
        code, ausgabe = self.lauf(POLIER_HANDWERKER="an")
        self.assertEqual(code, 0)
        self.assertRegex(ausgabe, r"\* POLIER_MODUS +schatten +– +scharf")  # steht in der Datei, wirkt noch nicht
        self.assertRegex(ausgabe, r"  POLIER_HANDWERKER +– +an +aus")
        self.assertNotIn("GEHEIM", self.lauf()[1])
        self.assertIn("Polier settings in", self.lauf(POLIER_SPRACHE="en")[1])

    def test_vorschau_schreibt_nichts(self):
        vorher = self.datei.read_bytes()
        code, ausgabe = self.lauf("POLIER_HANDWERKER=an")
        self.assertEqual(code, 0)
        self.assertIn("POLIER_HANDWERKER: (nicht gesetzt) -> an", ausgabe)
        self.assertIn("nichts geschrieben", ausgabe)
        self.assertNotIn("GEHEIM", ausgabe)
        self.assertEqual(self.datei.read_bytes(), vorher)
        self.assertEqual(self.sicherungen(), [])

    def test_schreiben_sichert_und_laesst_alles_andere(self):
        vorher = self.datei.read_bytes()
        code, ausgabe = self.lauf("polier_handwerker=AN", "POLIER_SUBAGENTEN_MODELL=sonnet", "--schreiben")
        self.assertEqual(code, 0, ausgabe)
        soll = {
            **VORHER,
            "env": {"POLIER_HANDWERKER": "an", "POLIER_SUBAGENTEN_MODELL": "sonnet", "ANDERES": "<<GEHEIM>>"},
        }
        self.assertEqual(self.inhalt(), soll)
        self.assertEqual(list(self.inhalt()), list(VORHER))  # die Reihenfolge der Schlüssel bleibt
        self.assertIn('\n    "hooks"', self.datei.read_text(encoding="utf-8"))  # die Einrückung auch
        self.assertEqual([s.read_bytes() for s in self.sicherungen()], [vorher])
        self.assertNotIn("GEHEIM", ausgabe)
        self.assertEqual(self.lauf("POLIER_HANDWERKER=an", "--schreiben")[1].strip()[:17], "Nichts zu ändern:")

    def test_entfernen_und_neue_datei(self):
        self.lauf("POLIER_HANDWERKER=an", "--schreiben")
        self.assertEqual(self.lauf("POLIER_HANDWERKER=", "--schreiben")[0], 0)
        self.assertEqual(self.inhalt(), VORHER)
        self.datei = Path(self.tmp.name) / "neu" / "settings.json"
        self.assertEqual(self.lauf("POLIER_SPRACHE=en", "--schreiben")[0], 0)
        self.assertEqual(self.inhalt(), {"env": {"POLIER_SPRACHE": "en"}})
        self.assertEqual(self.sicherungen(), [])  # es gab nichts zu sichern
        self.assertEqual(self.lauf("POLIER_SPRACHE=", "--schreiben")[0], 0)
        self.assertEqual(self.inhalt(), {})

    def test_falsche_angaben_und_kaputte_datei_aendern_nichts(self):
        vorher = self.datei.read_bytes()
        for angabe in (
            "POLIER_HANDWERKER=vielleicht",
            "POLIER_AGENTEN_MAX=viele",
            "POLIER_GIBTSNICHT=1",
            "ANDERES=x",
            "ohne",
        ):
            code, ausgabe = self.lauf(angabe, "--schreiben")
            self.assertEqual((code, self.datei.read_bytes()), (1, vorher), angabe)
            self.assertIn("Nichts geändert", ausgabe)
        kaputt = '{"hooks": {\n{"env": {}}'
        self.datei.write_text(kaputt, encoding="utf-8")
        for argumente in ((), ("POLIER_HANDWERKER=an", "--schreiben")):
            code, ausgabe = self.lauf(*argumente)
            self.assertEqual((code, self.datei.read_text(encoding="utf-8")), (1, kaputt))
            self.assertIn("kein gültiges JSON", ausgabe)

    def test_lockernde_schalter_schreibt_nur_ein_mensch_im_terminal(self):
        vorher = self.datei.read_bytes()
        for angabe in ("POLIER_MODUS=schatten", "POLIER_FREIGEGEBEN=gh release create", "POLIER_GUTACHTER_AB=0"):
            code, ausgabe = self.lauf(angabe, "--schreiben")  # der Testlauf hat wie das Modell kein Terminal
            self.assertEqual((code, self.datei.read_bytes()), (2, vorher), angabe)
            self.assertIn("lockert eine Prüfung", ausgabe)
            self.assertIn("selbst im Terminal", ausgabe)
        self.assertEqual(self.lauf("POLIER_MODUS=schatten")[0], 0)  # die Vorschau geht immer
        # Strenger stellen und zurück auf den Standard geht ohne Rückfrage
        self.assertEqual(self.lauf("POLIER_BELEGE=sperren", "POLIER_GUTACHTER_AB=100", "--schreiben")[0], 0)
        self.datei.write_text(json.dumps({"env": {"POLIER_MODUS": "schatten"}}), encoding="utf-8")
        self.assertEqual(self.lauf("POLIER_MODUS=", "--schreiben")[0], 0)
        self.assertEqual(self.inhalt(), {})

    def test_was_lockert(self):
        for name, wert, soll in (
            ("POLIER_MODUS", "scharf", False),
            ("POLIER_MODUS", "fragen", True),
            ("POLIER_BELEGE", "aus", True),
            ("POLIER_BELEGE", "sperren", False),
            ("POLIER_VERTRAUTE_HOSTS", "server.example.com", True),
            ("POLIER_AGENTEN_MAX", "0", True),
            ("POLIER_AGENTEN_MAX", "20", True),
            ("POLIER_AGENTEN_MAX", "5", False),
            ("POLIER_HANDWERKER", "an", False),
            ("POLIER_STAND", "aus", False),
            ("POLIER_MODUS", "", False),
        ):
            self.assertEqual(einrichtung.lockert(name, wert), soll, (name, wert))


if __name__ == "__main__":
    unittest.main()
