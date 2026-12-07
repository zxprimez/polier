"""Prüft die Belegprüfung: Aussagen in der Schlussnachricht gegen das, was in der Sitzung wirklich geschah."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["POLIER_SPRACHE"] = "de"  # die Tests vergleichen deutsche Texte, auch auf einem englischen System

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
sys.path.insert(0, str(HOOKS))

import belege  # noqa: E402


def protokoll(ordner, *ereignisse):
    """Schreibt ein Sitzungsprotokoll. Ereignis: ("bash", Befehl, ok) | ("edit", Pfad) | ("agent",)."""
    zeilen = []
    for nummer, ereignis in enumerate(ereignisse):
        if ereignis[0] == "bash":
            nutzung = {"type": "tool_use", "id": f"t{nummer}", "name": "Bash", "input": {"command": ereignis[1]}}
            ergebnis = {"type": "tool_result", "tool_use_id": f"t{nummer}", "is_error": not ereignis[2], "content": "x"}
            zeilen.append({"type": "assistant", "message": {"content": [nutzung]}})
            zeilen.append({"type": "user", "message": {"content": [ergebnis]}})
        elif ereignis[0] == "edit":
            nutzung = {"type": "tool_use", "id": f"t{nummer}", "name": "Write", "input": {"file_path": ereignis[1]}}
            zeilen.append({"type": "assistant", "message": {"content": [nutzung]}})
        else:
            nutzung = {"type": "tool_use", "id": f"t{nummer}", "name": "Agent", "input": {}}
            zeilen.append({"type": "assistant", "message": {"content": [nutzung]}})
    pfad = Path(ordner) / "sitzung.jsonl"
    pfad.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
    return str(pfad)


class Aussagen(unittest.TestCase):
    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = self._ordner.name

    def arten(self, nachricht, *ereignisse, abnahme_gruen=False):
        pfad = protokoll(self.projekt, *ereignisse)
        funde = belege.pruefe(nachricht, pfad, self.projekt, self.projekt, abnahme_gruen)
        self.schweren = [schwere for *_, schwere in funde]
        return [art for art, *_ in funde]

    def test_tests_brauchen_einen_lauf_nach_der_letzten_aenderung(self):
        self.assertEqual(self.arten("Alle Tests sind grün.", ("edit", "a.py")), ["Tests"])
        self.assertEqual(self.schweren, ["fehlt"])
        self.assertEqual(self.arten("Alle Tests sind grün."), [])  # nichts geändert: kein Urteil
        self.assertEqual(self.arten("Alle Tests sind grün.", ("bash", "pytest -q", True), ("edit", "a.py")), ["Tests"])
        self.assertEqual(self.schweren, ["veraltet"])  # es lief ein Test, aber vor der letzten Code-Änderung
        nur_doku = (("edit", "a.py"), ("bash", "pytest", True), ("edit", "CHANGELOG.md"))
        self.assertEqual(self.arten("Alle Tests sind grün.", *nur_doku), [])  # Doku entwertet den Lauf nicht
        self.assertEqual(self.arten("Alle Tests sind grün.", ("edit", "a.py"), ("bash", "pytest -q", False)), ["Tests"])
        self.assertEqual(self.arten("Alle Tests sind grün.", ("edit", "a.py"), ("bash", "pytest -q", True)), [])
        self.assertEqual(self.arten("Die 11 Tests laufen durch.", ("edit", "a.py"), ("bash", "npm test", True)), [])
        self.assertEqual(self.arten("All tests pass.", ("edit", "a.py"), ("bash", "ls", True)), ["Tests"])

    def test_gruene_abnahme_und_subagent_gelten_als_beleg(self):
        self.assertEqual(self.arten("Tests sind grün.", ("edit", "a.py"), abnahme_gruen=True), [])
        self.assertEqual(self.arten("Tests sind grün.", ("edit", "a.py"), ("agent",)), [])

    def test_commit_push_deploy(self):
        self.assertEqual(self.arten("Der Stand ist committet und gepusht."), ["Commit", "Push"])
        ereignisse = (("bash", 'git add -A && git commit -m "x"', True), ("bash", "git push -q", True))
        self.assertEqual(self.arten("Der Stand ist committet und gepusht.", *ereignisse), [])
        self.assertEqual(self.arten("Die Seite ist deployt.", ("bash", "git push", True)), ["Deploy"])
        self.assertEqual(self.arten("Die Seite ist deployt.", ("bash", "vercel --prod", True)), [])

    def test_verneinung_und_bedingung_sind_keine_behauptung(self):
        for satz in (
            "Die Tests sind nicht grün.",
            "Ich habe nichts committet.",
            "Sobald die Tests grün sind, merge ich.",
            "Die Tests sollten jetzt grün sein.",
            "Gepusht wurde nichts, das Repo hat kein Remote.",
            "Lint ist noch nicht geprüft.",
            "Soll ich das committen?",
            "Fertig: `python -m unittest` ist grün. (Annahme)",
            "Abnahmekriterium: Alle Tests bestanden.",
            "Die Tests müssen grün sein, bevor ich merge.",
            "Ziel ist ein grüner Build.",
        ):
            with self.subTest(satz=satz):
                self.assertEqual(self.arten(satz, ("edit", "a.py")), [])

    def test_code_und_zitate_zaehlen_nicht(self):
        nachricht = "So sähe die Meldung aus:\n```\nAlle Tests sind grün.\n```\n> Die Tests sind grün."
        self.assertEqual(self.arten(nachricht, ("edit", "a.py")), [])

    def test_genannte_dateien_muessen_existieren(self):
        self.assertEqual(self.arten("Ich habe `src/neu.py` angelegt."), ["Datei"])
        self.assertEqual(self.arten("Ich habe `src/neu.py` angelegt.", ("edit", "C:/projekt/src/neu.py")), [])
        (Path(self.projekt) / "docs").mkdir()
        (Path(self.projekt) / "docs" / "plan.md").write_text("x", encoding="utf-8")
        self.assertEqual(self.arten("`docs/plan.md` ist erstellt."), [])
        self.assertEqual(self.arten("`plan.md` ist erstellt."), [])  # liegt tiefer im Projekt
        self.assertEqual(self.arten("Die Datei `README.md` wird im nächsten Schritt erstellt."), [])  # Zukunft
        self.assertEqual(self.arten("Der Release-Branch `release/4.20.0` ist angelegt."), [])  # ein Zweig
        self.assertEqual(self.arten("Das Tag `v1.10.0` ist erstellt."), [])
        self.assertEqual(self.arten("Ich habe `daten/export.mp3` angelegt."), ["Datei"])  # Ziffer in der Endung

    def test_ohne_behauptung_wird_das_protokoll_nicht_gelesen(self):
        self.assertEqual(belege.pruefe("Fertig, schau es dir an.", "/gibt/es/nicht.jsonl", self.projekt), [])
        self.assertEqual(belege.pruefe("Tests sind grün.", "/gibt/es/nicht.jsonl", self.projekt), [])  # unlesbar: still
        self.assertEqual(belege.pruefe(None, None, self.projekt), [])


class StopHook(unittest.TestCase):
    """Der Stop-Hook als Prozess: standardmäßig melden, auf Wunsch einmal je Sitzung sperren."""

    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = self._ordner.name

    def stop(self, nachricht, *ereignisse, modus=None, belege=None):
        umgebung = {**os.environ, "CLAUDE_PROJECT_DIR": self.projekt}
        umgebung.pop("POLIER_MODUS", None)
        umgebung.pop("POLIER_BELEGE", None)
        if modus:
            umgebung["POLIER_MODUS"] = modus
        if belege:
            umgebung["POLIER_BELEGE"] = belege
        eingabe = {
            "session_id": "s1",
            "hook_event_name": "Stop",
            "cwd": self.projekt,
            "last_assistant_message": nachricht,
            "transcript_path": protokoll(self.projekt, *ereignisse),
        }
        ergebnis = subprocess.run(
            [sys.executable, str(HOOKS / "abnahme_stop.py")],
            input=json.dumps(eingabe).encode("utf-8"),
            capture_output=True,
            env=umgebung,
            timeout=30,
        )
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        return json.loads(ergebnis.stdout) if ergebnis.stdout.strip() else None

    def tagebuch(self):
        pfad = Path(self.projekt) / ".polier" / "bautagebuch.jsonl"
        return [json.loads(z) for z in pfad.read_text(encoding="utf-8").splitlines()]

    def test_standard_meldet_nur_dem_menschen(self):
        antwort = self.stop("Alle Tests sind grün und der Stand ist committet.", ("edit", "a.py"))
        self.assertNotIn("decision", antwort)
        self.assertIn("Aussage ohne Beleg: Tests", antwort["systemMessage"])
        self.assertIn("Commit", antwort["systemMessage"])
        self.assertEqual([(e["art"], e["beleg"]) for e in self.tagebuch()], [("Tests", "fehlt"), ("Commit", "fehlt")])

    def test_sperren_laesst_claude_einmal_nachliefern(self):
        antwort = self.stop("Alle Tests sind grün.", ("edit", "a.py"), belege="sperren")
        self.assertEqual(antwort["decision"], "block")
        self.assertIn("Tests", antwort["reason"])
        antwort = self.stop("Alle Tests sind grün.", ("edit", "a.py"), belege="sperren")
        self.assertNotIn("decision", antwort)  # zweites Mal in derselben Sitzung: nur noch melden
        self.assertIn("ohne Beleg", antwort["systemMessage"])

    def test_veralteter_beleg_steht_nur_im_bautagebuch(self):
        ereignisse = (("bash", "pytest", True), ("edit", "a.py"))
        self.assertIsNone(self.stop("Alle Tests sind grün.", *ereignisse, belege="sperren"))
        self.assertEqual([(e["art"], e["beleg"]) for e in self.tagebuch()], [("Tests", "veraltet")])

    def test_belegt_aus_und_schattenlauf_bleiben_still(self):
        self.assertIsNone(self.stop("Alle Tests sind grün.", ("edit", "a.py"), ("bash", "pytest", True)))
        self.assertIsNone(self.stop("Alle Tests sind grün.", ("edit", "a.py"), belege="aus"))
        self.assertFalse((Path(self.projekt) / ".polier").exists())  # ohne Fund entsteht nichts im Projekt
        self.assertIsNone(self.stop("Alle Tests sind grün.", ("edit", "a.py"), modus="schatten"))
        self.assertEqual(len(self.tagebuch()), 1)


if __name__ == "__main__":
    unittest.main()
