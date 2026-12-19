"""Tests the scope guard: Edit and Write outside the patterns in .polier/umfang.txt ask first."""

import json
import unittest

from test_schreibschutz import Projekt, hook


class Umfang(Projekt):
    def urteil(self, pfad, modus=None):
        eingabe = {"tool_name": "Write", "tool_input": {"file_path": pfad}}
        ausgabe = hook("schreibschutz.py", eingabe, self.projekt, modus)
        return (ausgabe["permissionDecision"], ausgabe["permissionDecisionReason"]) if ausgabe else ("allow", "")

    def test_ohne_umfangsdatei_ist_die_regel_aus(self):
        self.assertEqual(self.urteil("irgendwo/datei.py")[0], "allow")

    def test_muster_wie_in_gitignore(self):
        self.schreibe(".polier/umfang.txt", "# Bauplan Leihliste\nsrc/**\ntests/\n*.md\n./pyproject.toml\n\n")
        erlaubt = (
            "src/app.py",
            "src/tief/unten/x.py",
            "tests/test_app.py",
            "README.md",
            "docs/plan.md",
            "pyproject.toml",
        )
        for pfad in erlaubt:
            with self.subTest(pfad=pfad):
                self.assertEqual(self.urteil(pfad)[0], "allow")
        for pfad in ("andere/modul.py", "setup.cfg", "srcx/app.py", "docs/bild.png"):
            with self.subTest(pfad=pfad):
                urteil, grund = self.urteil(pfad)
                self.assertEqual(urteil, "ask")
                self.assertIn("umfang.txt", grund)
        self.assertEqual(self.urteil(str(self.projekt / "src" / "absolut.py"))[0], "allow")
        self.assertEqual(self.urteil(str(self.projekt / "woanders" / "absolut.py"))[0], "ask")

    def test_ausserhalb_des_projekts_und_polier_ordner_bleiben_frei(self):
        self.schreibe(".polier/umfang.txt", "src/**\n")
        self.assertEqual(self.urteil(str(self.projekt.parent / "notiz-ausserhalb.md"))[0], "allow")
        self.assertEqual(self.urteil(".polier/grundriss.md")[0], "allow")
        self.assertEqual(self.urteil(".polier/kolonne.md")[0], "allow")

    def test_leere_datei_und_schattenlauf(self):
        self.schreibe(".polier/umfang.txt", "# noch nichts festgelegt\n")
        self.assertEqual(self.urteil("andere/modul.py")[0], "allow")
        self.schreibe(".polier/umfang.txt", "src/**\n")
        self.assertEqual(self.urteil("andere/modul.py", modus="schatten")[0], "allow")
        eintrag = json.loads((self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(eintrag["schranke"], "Schreibschutz Umfang")

    def test_committeter_umfang_laesst_sich_nicht_still_erweitern(self):
        self.schreibe(".polier/umfang.txt", "src/**\n")
        self.assertEqual(self.urteil(".polier/umfang.txt")[0], "allow")  # still a draft
        self.commit()
        urteil, grund = self.urteil(".polier/umfang.txt")
        self.assertEqual(urteil, "ask")
        self.assertIn("Umfang", grund)

    def test_fuehrender_schraegstrich_meint_den_projektordner(self):
        self.schreibe(".polier/umfang.txt", "/README.md\n./src/**\n")
        for name, urteil in (("README.md", "allow"), ("src/app.py", "allow"), ("docs/README.txt", "ask")):
            with self.subTest(name=name):
                self.assertEqual(self.urteil(name)[0], urteil)


if __name__ == "__main__":
    unittest.main()
