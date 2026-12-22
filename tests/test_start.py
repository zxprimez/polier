"""Tests hooks/start.sh: finds a Python that works, and an outage of Python does not stop the work."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

from test_schreibschutz import HOOKS, Projekt

SH = shutil.which("sh")
HAENGT = "exec sleep 30"
VERBOTEN = "git push --force origin main"  # denied without looking at the files: this project is in the temp folder
PLATZHALTER = "exit 49"  # what the placeholder of the Microsoft Store returns
ECHT = f'exec "{sys.executable}" "$@"'.replace("\\", "/")


@unittest.skipUnless(SH, "needs a POSIX shell")
class Start(Projekt):
    def setUp(self):
        super().setUp()
        self.bin, self.daten = self.projekt / "bin", self.projekt / "daten"
        self.bin.mkdir()

    def python(self, **rumpf):
        """Fake interpreters that come before the real ones in PATH; _ in the name stands for a dot."""
        for name, zeile in rumpf.items():
            datei = self.bin / name.replace("_", ".")
            datei.write_bytes(f"#!/bin/sh\n{zeile}\n".encode())
            datei.chmod(0o755)

    def starte(self, eingabe, hook="bauaufsicht", sekunden=10, **mehr):
        umgebung = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.projekt), "CLAUDE_PLUGIN_DATA": str(self.daten)}
        umgebung.update(mehr, PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        if isinstance(eingabe, str):
            eingabe = {"tool_name": "Bash", "tool_input": {"command": eingabe}, "cwd": str(self.projekt)}
        r = subprocess.run(
            [SH, str(HOOKS / "start.sh"), hook, str(sekunden)],
            input=json.dumps(eingabe).encode() if isinstance(eingabe, dict) else eingabe,
            capture_output=True,
            env=umgebung,
            timeout=40,
        )
        return r.returncode, json.loads(r.stdout) if r.stdout.strip() else None

    def urteil(self, antwort):
        return antwort[1]["hookSpecificOutput"]["permissionDecision"]

    def test_ueberspringt_platzhalter_und_merkt_sich_das_echte_python(self):
        self.python(python3=PLATZHALTER, python=PLATZHALTER, python3_14=ECHT)
        self.assertEqual(self.urteil(self.starte(VERBOTEN)), "deny")
        self.assertTrue((self.daten / "python").read_text().strip().endswith("python3.14"))
        self.assertEqual(self.starte("git status"), (0, None))
        # the remembered one becomes a placeholder itself, as after an update of the Store
        self.python(python3=ECHT, python3_14=PLATZHALTER)
        self.assertEqual(self.urteil(self.starte(VERBOTEN)), "deny")
        self.assertTrue((self.daten / "python").read_text().strip().endswith("python3"))

    def test_haengendes_python_haelt_die_arbeit_nicht_auf(self):
        self.python(python3=HAENGT, python=HAENGT)
        code, antwort = self.starte("git status")
        self.assertEqual((code, list(antwort)), (0, ["systemMessage"]))
        beginn = time.monotonic()
        self.assertEqual(self.starte("git status"), (0, None))  # told once, and the outage is remembered
        self.assertLess(time.monotonic() - beginn, 4)
        for befehl in (
            "rm -rf notizen",
            "rm -f -r notizen",
            "git reset --hard",
            "git push -f",
            "git checkout -- .",
            "Remove-Item x -Recurse",
            "npm publish",
            "cat .env",
        ):
            with self.subTest(befehl):
                self.assertEqual(self.urteil(self.starte(befehl)), "ask")
        for befehl in ("rm datei.txt", "npm test", "git commit -m x", "git push origin feat/x", "node a.mjs"):
            with self.subTest(befehl):
                self.assertEqual(self.starte(befehl), (0, None))
        self.assertEqual(self.starte("rm -rf notizen", POLIER_MODUS="schatten"), (0, None))
        self.assertIn("pausiert", self.starte({}, "sitzungsstart")[1]["systemMessage"])
        self.assertIn("paused", self.starte({}, "sitzungsstart", POLIER_SPRACHE="en")[1]["systemMessage"])

    def test_haenger_mitten_im_betrieb(self):
        self.daten.mkdir()
        self.python(python3=HAENGT)
        (self.daten / "python").write_bytes((self.bin / "python3").as_posix().encode() + b"\n")
        self.assertEqual(self.urteil(self.starte("rm -rf notizen", sekunden=1)), "ask")
        self.assertFalse((self.daten / "python").exists())

    def test_eine_langsame_pruefung_ist_kein_ausfall(self):
        self.python(python3='[ "$1" = -c ] && exit 0\nexec sleep 30')
        self.assertIn("zu lange", self.starte("git status", sekunden=1)[1]["systemMessage"])
        self.assertEqual(self.urteil(self.starte("rm -rf notizen", sekunden=1)), "ask")
        self.assertFalse((self.daten / "python.aus").exists())

    def test_nach_dem_ausfall_prueft_polier_wieder(self):
        self.daten.mkdir()
        self.python(python3=ECHT)
        aus = self.daten / "python.aus"
        aus.touch()
        os.utime(aus, (time.time() - 300,) * 2)
        self.assertEqual(self.urteil(self.starte(VERBOTEN)), "deny")
        self.assertFalse(aus.exists())

    def test_unlesbare_eingabe_bleibt_gesperrt(self):
        self.python(python3=ECHT)
        self.assertEqual(self.starte(b"kein json"), (2, None))

    def test_umlaute_und_pfade_ohne_datenordner(self):
        self.python(python3=ECHT)
        self.schreibe("Übersicht/a.txt")
        self.commit()
        self.schreibe("Übersicht/a.txt", "neu\n")
        antwort = self.starte("git checkout -- Übersicht", CLAUDE_PLUGIN_DATA="")
        self.assertEqual(self.urteil(antwort), "deny")
        self.assertIn("Übersicht", antwort[1]["hookSpecificOutput"]["permissionDecisionReason"])


class Verdrahtung(unittest.TestCase):
    def test_jeder_hook_laeuft_ueber_den_starter_und_hat_zeit_fuer_die_suche(self):
        ereignisse = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for hook in [h for gruppen in ereignisse.values() for g in gruppen for h in g["hooks"]]:
            m = re.fullmatch(r'sh "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/start\.sh" (\w+) (\d+)', hook["command"])
            self.assertTrue(m, hook["command"])
            self.assertTrue((HOOKS / f"{m[1]}.py").is_file())
            self.assertGreaterEqual(hook["timeout"], int(m[2]) + 10)


if __name__ == "__main__":
    unittest.main()
