"""Checks the choice of language and that the hooks really speak English in English."""

import os
import sys
import unittest
from unittest import mock

from test_schreibschutz import HOOKS, Projekt, hook

sys.path.insert(0, str(HOOKS))

import sprache  # noqa: E402

DEUTSCH = ("ä", "ö", "ü", "ß", " nicht ", " und ", " wird ", " der ", " die ", " das ", "Hinweis", "Sicherer Weg")


def wahl(**umgebung):
    with mock.patch.dict(os.environ, umgebung, clear=True):
        return sprache.sprache()


class Wahl(unittest.TestCase):
    def test_deutsch_nur_mit_einstellung(self):
        self.assertEqual(wahl(POLIER_SPRACHE="DE"), "de")
        self.assertEqual(wahl(POLIER_SPRACHE="deutsch"), "de")
        self.assertEqual(wahl(POLIER_SPRACHE="en"), "en")

    def test_sonst_englisch_auch_auf_einem_deutschen_system(self):
        self.assertEqual(wahl(LANG="de_DE.UTF-8", LC_ALL="de_DE.UTF-8"), "en")
        self.assertEqual(wahl(POLIER_SPRACHE="xx", LANG="de_DE.UTF-8"), "en")  # nonsense does not count as a setting


class Englisch(Projekt):
    """The other tests run in German, so the hooks run here as subprocesses with their own environment."""

    def englisch(self, name, eingabe):
        with mock.patch.dict(os.environ, {"POLIER_SPRACHE": "en"}):
            return hook(name, eingabe, self.projekt)

    def pruefe(self, text):
        for wort in DEUTSCH:
            self.assertNotIn(wort, text)

    def test_schranke_nennt_grund_und_ausweg_englisch(self):
        self.schreibe("arbeit.txt", "ungesichert\n")
        ausgabe = self.englisch("bauaufsicht.py", {"tool_name": "Bash", "tool_input": {"command": "git push --force"}})
        self.assertTrue(ausgabe["permissionDecisionReason"].startswith("Polier gate "))
        self.assertIn("Safe alternative:", ausgabe["permissionDecisionReason"])
        self.pruefe(ausgabe["permissionDecisionReason"])

    def test_schreibschutz_und_sitzungsstart_englisch(self):
        ausgabe = self.englisch("schreibschutz.py", {"tool_name": "Write", "tool_input": {"file_path": ".env"}})
        self.pruefe(ausgabe["permissionDecisionReason"])
        self.schreibe(".polier/grundriss.md", "# Plan\n")
        self.schreibe(".polier/umfang.txt", "kasse/**\n")
        for n in range(8):
            self.schreibe(f"kasse/part{n}.py", f"def do_{n}():\n    pass\n")
        for ereignis in ("SessionStart", "SubagentStart"):
            with self.subTest(ereignis=ereignis):
                eingabe = {"hook_event_name": ereignis, "agent_type": "general-purpose"}
                self.pruefe(self.englisch("sitzungsstart.py", eingabe)["additionalContext"])

    def test_umgehung_und_pruefungen_englisch(self):
        befehl = {"tool_name": "Bash", "tool_input": {"command": "git commit --no-verify -m x"}}
        grund = self.englisch("bauaufsicht.py", befehl)["permissionDecisionReason"]
        self.assertTrue(grund.startswith("Polier gate Bypass"))
        self.pruefe(grund)
        eingabe = {
            "file_path": "tests/test_a.py",
            "old_string": "def test_a():",
            "new_string": "@pytest.mark.skip\ndef test_a():",
        }
        grund = self.englisch("schreibschutz.py", {"tool_name": "Edit", "tool_input": eingabe})[
            "permissionDecisionReason"
        ]
        self.assertIn("checks", grund)
        self.pruefe(grund)

    def test_tagebuch_behaelt_die_kennung_der_schranke(self):
        self.englisch("bauaufsicht.py", {"tool_name": "Bash", "tool_input": {"command": "terraform apply"}})
        eintrag = (self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8")
        self.assertIn('"schranke": "Deploy"', eintrag)


if __name__ == "__main__":
    unittest.main()
