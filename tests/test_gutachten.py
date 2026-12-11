"""Prüft die aufbereitete Änderungsdatei für den Gutachter und die Erkennung undeklarierter Importe."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import gutachten  # noqa: E402


class Importe(unittest.TestCase):
    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = Path(self._ordner.name)

    @unittest.skipUnless(hasattr(sys, "stdlib_module_names"), "braucht Python 3.10")
    def test_python(self):
        (self.projekt / "requirements.txt").write_text("requests>=2\npython-dateutil\n", encoding="utf-8")
        (self.projekt / "helfer.py").write_text("x = 1\n", encoding="utf-8")
        diff = "+++ b/app.py\n+import os\n+import requests\n+from helfer import x\n+import erfundenes_paket\n"
        diff += "+from dateutil import tz\n+from superschnell.kern import alles\n-import altes_paket\n"
        diff += " print('import nix')\n+++ b/doku.md\n+import kein_code\n"
        self.assertEqual(
            gutachten.undeklarierte_importe(diff, str(self.projekt)),
            ["erfundenes_paket (Python)", "superschnell (Python)"],  # dateutil steckt in python-dateutil
        )

    def test_javascript(self):
        (self.projekt / "package.json").write_text(
            '{"dependencies": {"react": "19", "@scope/paket": "1"}, "devDependencies": {"vitest": "3"}}',
            encoding="utf-8",
        )
        diff = (
            "+++ b/src/app.tsx\n+import React from 'react';\n+import fs from 'node:fs';\n"
            "+const path = require('path');\n"
            "+import { x } from './lokal.js';\n+import a from '@scope/paket/sub';\n+import b from '@anderes/ding';\n"
            "+const c = require(\"left-pad-ultra\");\n+import '@/komponenten/knopf';\n+import { test } from 'vitest';\n"
        )
        self.assertEqual(
            gutachten.undeklarierte_importe(diff, str(self.projekt)),
            ["@anderes/ding (JavaScript)", "left-pad-ultra (JavaScript)"],
        )

    def test_ohne_package_json_keine_javascript_funde(self):
        self.assertEqual(
            gutachten.undeklarierte_importe("+++ b/a.js\n+import x from 'irgendwas';\n", str(self.projekt)), []
        )


class Auftrag(unittest.TestCase):
    def test_datei_enthaelt_aenderung_neue_dateien_und_hinweis(self):
        with tempfile.TemporaryDirectory() as ordner:
            projekt = Path(ordner)
            for befehl in (
                ["init", "-q", "-b", "main"],
                ["config", "user.email", "max.mustermann@example.com"],
                ["config", "user.name", "Max Mustermann"],
            ):
                subprocess.run(["git", *befehl], cwd=projekt, check=True, capture_output=True)
            (projekt / "app.py").write_text("print('alt')\n", encoding="utf-8")
            (projekt / ".polier").mkdir()
            subprocess.run(["git", "add", "-A"], cwd=projekt, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=projekt, check=True, capture_output=True)
            (projekt / "app.py").write_text("import erfundenes_paket\nprint('neu')\n", encoding="utf-8")
            (projekt / "neu.py").write_text("\n".join(f"zeile_{n} = {n}" for n in range(500)) + "\n", encoding="utf-8")
            (projekt / ".polier" / "bautagebuch.jsonl").write_text("{}\n", encoding="utf-8")

            pfad = gutachten.schreibe_auftrag(str(projekt), (":(exclude).polier/bautagebuch.jsonl",))
            text = (projekt / pfad).read_text(encoding="utf-8")

        self.assertEqual(pfad, ".polier/aenderung.diff")
        self.assertIn("+print('neu')", text)
        self.assertIn("+++ b/neu.py", text)
        self.assertIn("+zeile_399 = 399", text)
        self.assertNotIn("zeile_400", text)
        self.assertIn("100 weitere Zeilen", text)
        self.assertNotIn("bautagebuch", text)
        if hasattr(sys, "stdlib_module_names"):
            self.assertIn("- erfundenes_paket (Python)", text)


if __name__ == "__main__":
    unittest.main()
