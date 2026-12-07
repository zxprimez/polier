"""Prüft die Auswertung über alle Projekte: Projekte aus der Historie finden, Ausgang der Rückfragen nachlesen."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from test_schreibschutz import Projekt, hook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "messung"))

import betrieb  # noqa: E402


def ergebnis(aufruf, ablehnung=None):
    zeile = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": aufruf, "content": "x"}]}}
    return {**zeile, "toolDenialKind": ablehnung} if ablehnung else zeile


class Betrieb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.historie = Path(self.tmp.name) / "historie"
        self.projekt = Path(self.tmp.name) / "laden"
        (self.projekt / ".polier").mkdir(parents=True)
        (self.projekt / "src").mkdir()

    def protokoll(self, sitzung, zeilen, ordner=None):
        pfad = self.historie / "C--laden" / f"{sitzung}.jsonl"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        kopf = {"type": "user", "cwd": str(ordner or self.projekt), "timestamp": "2026-12-05T08:00:00.000Z"}
        pfad.write_text("\n".join(json.dumps(z) for z in [kopf, *zeilen]) + "\n", encoding="utf-8")

    def tagebuch(self, eintraege):
        text = "\n".join(json.dumps(e, ensure_ascii=False) for e in eintraege) + "\n"
        (self.projekt / ".polier" / "bautagebuch.jsonl").write_text(text, encoding="utf-8")

    def test_ausgang_der_rueckfragen_und_geheilte_abnahmen(self):
        frage = {"schranke": "Deploy", "urteil": "ask", "modus": "scharf", "sitzung": "s1"}
        self.tagebuch(
            [
                {**frage, "zeit": "2026-12-04T10:00:00", "aufruf": "t1"},
                {**frage, "zeit": "2026-12-04T10:01:00", "aufruf": "t2"},
                {**frage, "zeit": "2026-12-04T10:02:00", "aufruf": "t3"},
                {**frage, "zeit": "2026-12-04T10:03:00", "aufruf": "weg"},
                {**frage, "zeit": "2026-12-04T10:04:00", "aufruf": "t1", "modus": "schatten"},
                {"zeit": "2026-12-04T10:05:00", "schranke": "Löschen", "urteil": "deny", "modus": "scharf"},
                {"zeit": "2026-12-04T11:00:00", "abnahme": "rot", "rot": ["Tests"], "sitzung": "s1"},
                {"zeit": "2026-12-04T11:05:00", "abnahme": "gruen", "rot": [], "sitzung": "s1"},
                {"zeit": "2026-12-04T12:00:00", "abnahme": "rot", "rot": ["Tests"], "sitzung": "s2"},
            ]
        )
        self.protokoll("s1", [ergebnis("t1", "user-rejected"), ergebnis("t2"), ergebnis("t3", "automode-blocked")])
        self.protokoll("s2", [], ordner=self.projekt / "src")  # Unterordner zählt zum selben Projekt
        text = betrieb.auswertung(self.historie)
        self.assertIn("1 Projekte, 2 Arbeitstage seit dem ersten Eintrag, 3.0 Eingriffe je Arbeitstag", text)
        self.assertIn("4: 1 abgelehnt, 1 erlaubt, 1 automatisch abgelehnt, 1 offen", text)
        self.assertIn("2 von 2 Sitzungen wollten mit roten Kriterien aufhören, 1 davon endeten grün", text)
        self.assertIn("laden", text.splitlines()[-1])

    def test_unterbrechung_und_sperre_durch_claude_code_sind_keine_ablehnung(self):
        frage = {"schranke": "Löschen", "urteil": "ask", "modus": "scharf", "sitzung": "s1", "zeit": "2026-12-06T19:43"}
        self.tagebuch([{**frage, "aufruf": a} for a in ("u1", "u2", "u3")])
        gestoppt = ergebnis("u1", "user-rejected")
        gestoppt["message"]["content"][0]["content"] = "This call was stopped while running, not refused."
        self.protokoll("s1", [gestoppt, ergebnis("u2", "permission-rule"), ergebnis("u3", "user-rejected")])
        text = betrieb.auswertung(self.historie)
        self.assertIn("3: 1 unterbrochen, 1 von Claude Code gesperrt, 1 abgelehnt", text)

    def test_immer_erlaubte_rueckfragen_werden_kandidaten(self):
        frage = {"schranke": "Deploy", "urteil": "ask", "modus": "scharf", "sitzung": "s1", "zeit": "2026-12-04T10:00"}
        oft = [{**frage, "grund": "ssh auf server.example", "aufruf": f"a{n}"} for n in range(betrieb.AB_IMMER)]
        gemischt = [{**frage, "grund": "git push auf main", "aufruf": f"b{n}"} for n in range(betrieb.AB_IMMER + 1)]
        selten = [{**frage, "grund": "npm publish", "aufruf": "c0"}]
        self.tagebuch(oft + gemischt + selten)
        zeilen = [ergebnis(e["aufruf"]) for e in oft + gemischt[1:] + selten]
        self.protokoll("s1", [*zeilen, ergebnis("b0", "user-rejected")])
        text = betrieb.auswertung(self.historie)
        self.assertIn(f"   {betrieb.AB_IMMER}x Deploy: ssh auf server.example", text)
        self.assertNotIn("x Deploy: git push auf main", text)  # einmal abgelehnt: die Rückfrage hat ihren Zweck
        self.assertNotIn("x Deploy: npm publish", text)

    def test_ohne_tagebuch_und_mit_genanntem_projekt(self):
        self.assertIn("Kein Bautagebuch", betrieb.auswertung(self.historie))
        self.tagebuch([{"zeit": "2026-12-04T10:00:00", "schranke": "Deploy", "urteil": "ask", "modus": "scharf"}])
        self.assertIn("1: 1 offen", betrieb.auswertung(self.historie, [self.projekt]))


class Verknuepfung(Projekt):
    def test_eintrag_nennt_sitzung_und_aufruf(self):
        eingabe = {
            "tool_name": "Write",
            "tool_input": {"file_path": ".env", "content": "x"},
            "session_id": "s-17",
            "tool_use_id": "toolu_17",
        }
        self.assertEqual(hook("schreibschutz.py", eingabe, self.projekt)["permissionDecision"], "ask")
        eintrag = json.loads((self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((eintrag["sitzung"], eintrag["aufruf"]), ("s-17", "toolu_17"))


if __name__ == "__main__":
    unittest.main()
