"""Tests the acceptance check Stop hook: reading criteria, red blocks, counter, fingerprint, review."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  the tests run without outside settings and in German

WURZEL = Path(__file__).resolve().parent.parent
HOOK = WURZEL / "hooks" / "abnahme_stop.py"
VORLAGE = WURZEL / "skills" / "grundriss" / "vorlagen" / "abnahme.yaml"
sys.path.insert(0, str(WURZEL / "hooks"))

from abnahme_stop import MAX_VERSUCHE, Unlesbar, lies_kriterien  # noqa: E402

GRUEN = "kriterien:\n  - name: Tests\n    befehl: exit 0\n"
ROT = "kriterien:\n  - name: Tests\n    befehl: echo kaputt && exit 1\n"


class Kriterien(unittest.TestCase):
    def test_vorlage_ist_lesbar(self):
        kriterien = lies_kriterien(VORLAGE.read_text(encoding="utf-8"))
        self.assertEqual([k["name"] for k in kriterien], ["Tests", "Lint", "Build"])
        self.assertEqual(kriterien[2]["timeout"], 600)
        self.assertEqual(kriterien[0]["timeout"], 300)

    def test_anfuehrungszeichen_und_kommentare(self):
        text = "# Kopf\nkriterien:\n  - name: \"Unit\"  # Kommentar\n    befehl: 'pytest -q'\n"
        self.assertEqual(lies_kriterien(text), [{"name": "Unit", "befehl": "pytest -q", "timeout": 300}])

    def test_name_faellt_auf_befehl_zurueck(self):
        self.assertEqual(lies_kriterien("kriterien:\n  - befehl: make test\n")[0]["name"], "make test")

    def test_kaputte_dateien(self):
        for text in (
            "kriterien:\n  befehl: x\n",
            "kriterien:\n  - name: ohne Befehl\n",
            "- befehl: x\n  timeout: lang\n",
        ):
            with self.subTest(text=text), self.assertRaises(Unlesbar):
                lies_kriterien(text)


class StopHook(unittest.TestCase):
    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = Path(self._ordner.name)
        (self.projekt / ".polier").mkdir()

    def git_init(self):
        for befehl in (
            ["init", "-q"],
            ["config", "user.email", "max.mustermann@example.com"],
            ["config", "user.name", "Max Mustermann"],
        ):
            subprocess.run(["git", *befehl], cwd=self.projekt, check=True, capture_output=True)
        (self.projekt / ".gitignore").write_text(".polier/bautagebuch.jsonl\n", encoding="utf-8")

    def commit(self):
        subprocess.run(["git", "add", "-A"], cwd=self.projekt, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=self.projekt, check=True, capture_output=True)

    def abnahme(self, text):
        (self.projekt / ".polier" / "abnahme.yaml").write_text(text, encoding="utf-8")

    def stop(self, sitzung="s1", beginn=None):
        umgebung = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.projekt)}
        eingabe = {"session_id": sitzung, "hook_event_name": "Stop", "stop_hook_active": False}
        if beginn:  # a session log whose first line carries the start of the session
            protokoll = Path(self._ordner.name + "-sitzung.jsonl")
            self.addCleanup(protokoll.unlink, missing_ok=True)
            protokoll.write_text(json.dumps({"type": "user", "timestamp": beginn}) + "\n", encoding="utf-8")
            eingabe["transcript_path"] = str(protokoll)
        ergebnis = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(eingabe).encode("utf-8"),
            capture_output=True,
            env=umgebung,
            timeout=60,
        )
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        return json.loads(ergebnis.stdout) if ergebnis.stdout.strip() else None

    def test_hinweis_wenn_der_kontext_gross_ist_einmal_je_ueberschreitung(self):
        protokoll = self.projekt / "sitzung.jsonl"

        def stop(tokens, **umgebung):
            verbrauch = {"input_tokens": 10, "cache_read_input_tokens": tokens - 10, "cache_creation_input_tokens": 0}
            zeilen = [
                {"type": "assistant", "message": {"model": "claude-opus-5-5", "usage": verbrauch}},
                {"type": "assistant", "isSidechain": True, "message": {"model": "x", "usage": {"input_tokens": 9}}},
            ]
            protokoll.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
            eingabe = {"session_id": "s1", "hook_event_name": "Stop", "transcript_path": str(protokoll)}
            ergebnis = subprocess.run(
                [sys.executable, str(HOOK)],
                input=json.dumps(eingabe).encode("utf-8"),
                capture_output=True,
                env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.projekt), **umgebung},
                timeout=60,
            )
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            return json.loads(ergebnis.stdout) if ergebnis.stdout.strip() else None

        daten = {"CLAUDE_PLUGIN_DATA": str(self.projekt / "daten")}
        self.assertIsNone(stop(250_000, **daten))
        meldung = stop(312_400, **daten)["systemMessage"]
        self.assertIn("312 Tsd. Tokens", meldung)
        self.assertIn("/clear", meldung)
        self.assertIsNone(stop(340_000, **daten))  # already reported
        self.assertIsNone(stop(120_000, **daten))  # after a compaction
        self.assertIn("305 Tsd.", stop(305_000, **daten)["systemMessage"])
        self.assertIsNone(stop(900_000, POLIER_KONTEXT_AB="0", **daten))
        self.assertIn(
            "150 Tsd.",
            stop(150_000, POLIER_KONTEXT_AB="100000", **{"CLAUDE_PLUGIN_DATA": str(self.projekt / "d2")})[
                "systemMessage"
            ],
        )
        eintraege = (self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(e)["tokens"] for e in eintraege], [312_400, 305_000, 150_000])
        self.abnahme(GRUEN)
        beides = stop(400_000, **{"CLAUDE_PLUGIN_DATA": str(self.projekt / "d3")})["systemMessage"]
        self.assertIn("grün", beides)
        self.assertIn("400 Tsd.", beides)
        self.abnahme(ROT)
        rot = stop(400_000, **{"CLAUDE_PLUGIN_DATA": str(self.projekt / "d4")})
        self.assertEqual(rot["decision"], "block")
        self.assertNotIn("Tsd. Tokens", json.dumps(rot, ensure_ascii=False))  # acceptance check first

    def test_ohne_abnahme_keine_meldung(self):
        self.assertIsNone(self.stop())

    def test_gruen_meldet_und_prueft_unveraendert_nicht_noch_mal(self):
        self.git_init()
        self.abnahme(GRUEN)
        self.commit()
        self.assertIn("grün", self.stop()["systemMessage"])
        self.assertIsNone(self.stop())  # nothing changed, not even through the Polier log or project status
        (self.projekt / "neu.txt").write_text("x\n", encoding="utf-8")
        self.assertIn("grün", self.stop()["systemMessage"])

    def test_rot_blockiert_mit_ausgabe_und_gibt_nach_drei_versuchen_ab(self):
        self.git_init()
        self.abnahme(ROT)
        for versuch in range(1, MAX_VERSUCHE + 1):
            antwort = self.stop()
            self.assertEqual(antwort["decision"], "block")
            self.assertIn(f"Versuch {versuch} von {MAX_VERSUCHE}", antwort["reason"])
            self.assertIn("kaputt", antwort["reason"])
        antwort = self.stop()
        self.assertNotIn("decision", antwort)
        self.assertIn("selbst entscheiden", antwort["systemMessage"])
        self.assertEqual(self.stop(sitzung="s2")["decision"], "block")  # a new session counts from zero

    def test_gruen_setzt_zaehler_zurueck(self):
        self.git_init()
        self.abnahme(ROT)
        self.stop()
        self.abnahme(GRUEN)
        self.assertIn("grün", self.stop()["systemMessage"])
        self.abnahme(ROT)
        self.assertIn("Versuch 1 von", self.stop()["reason"])

    def test_kaputte_abnahme_blockiert(self):
        self.abnahme("kriterien:\n  befehl ohne Liste\n")
        antwort = self.stop()
        self.assertEqual(antwort["decision"], "block")
        self.assertIn("abnahme.yaml", antwort["reason"])

    def test_ohne_git_wird_jedes_mal_geprueft(self):
        self.abnahme(GRUEN)
        self.assertIn("grün", self.stop()["systemMessage"])
        self.assertIn("grün", self.stop()["systemMessage"])

    def test_grosse_aenderung_verlangt_einmal_ein_gutachten(self):
        self.git_init()
        self.abnahme(GRUEN)
        self.commit()
        (self.projekt / "gross.py").write_text("x = 1\n" * 200, encoding="utf-8")
        antwort = self.stop()
        self.assertEqual(antwort["decision"], "block")
        self.assertIn("gutachter", antwort["reason"])
        auftrag = (self.projekt / ".polier" / "aenderung.diff").read_text(encoding="utf-8")
        self.assertIn("+++ b/gross.py", auftrag)
        self.assertIn("+x = 1", auftrag)
        self.assertNotIn("bautagebuch", auftrag)
        (self.projekt / "gross.py").write_text("x = 2\n" * 200, encoding="utf-8")
        self.assertIn("grün", self.stop()["systemMessage"])  # only once per session

    def test_markierungen_halten_die_abnahme_an(self):
        self.abnahme(ROT)
        for name in ("kolonne.laeuft", "grundriss.entwurf"):
            with self.subTest(markierung=name):
                markierung = self.projekt / ".polier" / name
                markierung.write_text("", encoding="utf-8")
                self.assertIsNone(self.stop(sitzung=name))
                alt = time.time() - 3 * 3600
                os.utime(markierung, (alt, alt))
                self.assertEqual(self.stop(sitzung=name)["decision"], "block")  # does not hold forever
                markierung.unlink()

    def test_gutachter_zaehlt_auch_was_in_der_sitzung_schon_committet_wurde(self):
        self.git_init()
        self.abnahme(GRUEN)
        self.commit()
        (self.projekt / "gross.py").write_text("x = 1\n" * 200, encoding="utf-8")
        self.commit()  # like Claude committing after every step: nothing is left open at the end
        self.assertIn(
            "grün",
            self.stop(sitzung="spaet", beginn=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600)))[
                "systemMessage"
            ],
        )
        (self.projekt / "klein.py").write_text("y = 1\n", encoding="utf-8")  # new state, or no check would run
        antwort = self.stop(sitzung="frueh", beginn="2000-01-01T00:00:00Z")
        self.assertEqual(antwort["decision"], "block")
        self.assertIn("gutachter", antwort["reason"])
        self.assertIn("+++ b/gross.py", (self.projekt / ".polier" / "aenderung.diff").read_text(encoding="utf-8"))

    def test_bautagebuch_protokolliert(self):
        self.abnahme(ROT)
        self.stop()
        eintrag = json.loads((self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((eintrag["abnahme"], eintrag["rot"]), ("rot", ["Tests"]))


if __name__ == "__main__":
    unittest.main()
