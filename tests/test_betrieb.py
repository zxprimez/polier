"""Checks the evaluation across all projects: find projects from the history, look up how questions ended."""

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
        self.protokoll("s2", [], ordner=self.projekt / "src")  # a subfolder counts towards the same project
        text = betrieb.auswertung(self.historie)
        self.assertIn("1 projects, 2 working days since the first entry, 3.0 interventions per working day", text)
        self.assertIn("4: 1 declined, 1 allowed, 1 declined automatically, 1 open", text)
        self.assertIn("2 of 2 sessions wanted to stop with red criteria, 1 of them ended green", text)
        self.assertIn("laden", text.splitlines()[-1])

    def test_unterbrechung_und_sperre_durch_claude_code_sind_keine_ablehnung(self):
        frage = {"schranke": "Löschen", "urteil": "ask", "modus": "scharf", "sitzung": "s1", "zeit": "2026-12-06T19:43"}
        self.tagebuch([{**frage, "aufruf": a} for a in ("u1", "u2", "u3")])
        gestoppt = ergebnis("u1", "user-rejected")
        gestoppt["message"]["content"][0]["content"] = "This call was stopped while running, not refused."
        self.protokoll("s1", [gestoppt, ergebnis("u2", "permission-rule"), ergebnis("u3", "user-rejected")])
        text = betrieb.auswertung(self.historie)
        self.assertIn("3: 1 interrupted, 1 blocked by Claude Code, 1 declined", text)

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
        self.assertNotIn("x Deploy: git push auf main", text)  # declined once: the question has its purpose
        self.assertNotIn("x Deploy: npm publish", text)

    def test_dauer_der_hooks_aus_den_protokollen(self):
        def anhang(name, ms, aufruf, **mehr):
            befehl = f'sh "${{CLAUDE_PLUGIN_ROOT}}/hooks/start.sh" {name} 10'
            if aufruf == "a1":  # up to version 1.14
                befehl = f'python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/{name}.py" || python "x"'
            hook = {"type": "hook_success", "command": befehl, "durationMs": ms, "toolUseID": aufruf, **mehr}
            return {
                "type": "attachment",
                "cwd": "C:/arbeit/laden",
                "timestamp": "2026-12-05T08:00:00.000Z",
                "attachment": hook,
            }

        stop = anhang("abnahme_stop", 500, "s1")
        summe = {"type": "system", "subtype": "stop_hook_summary", "toolUseID": "s1", "cwd": "C:/arbeit/laden"}
        summe["hookInfos"] = [{"command": "callback"}, {"command": stop["attachment"]["command"], "durationMs": 520}]
        self.protokoll(
            "s1",
            [
                anhang("agentenbudget", 300, "a1"),
                anhang("agentenbudget", 900, "a2"),
                anhang("agentenbudget", 15200, "a3", timedOut=True),
                anhang("fremd", 4000, "f1"),
                anhang("x", 8700, "n1", command="command hook 4", hookName="PreToolUse:Agent"),
                anhang("x", 140, "n2", command="command hook 2", hookName="PreToolUse:Bash"),
                anhang("x", 999, "n3", command="command hook 1", hookName="PreToolUse:Read"),
                anhang("x", 700, "n4", command="Lade etwas...", hookName="SessionStart:startup"),
                {**anhang("agentenbudget", 9000, "m1"), "cwd": "C:/Users/x/AppData/Local/Temp/lauf"},
                stop,
                summe,
            ],
        )
        genannt, ohne_namen, im_limit = betrieb.dauern(self.historie)
        self.assertEqual(genannt, {"agentenbudget": [300, 900, 15200], "abnahme_stop": [520]})
        self.assertEqual(ohne_namen, {"agentenbudget": [8700], "bauaufsicht": [140]})  # Read has no Polier hook
        self.assertEqual(im_limit, {(0, "agentenbudget"): 1})
        zeilen = betrieb.dauer_zeilen(genannt, ohne_namen, im_limit)
        self.assertIn("3: median 900 ms, 95 % below 15200 ms, 1 times at the time limit", zeilen[1])
        self.assertIn("can also be another plugin", zeilen[3])
        self.assertEqual(betrieb.dauern(self.historie, tage=1)[:2], ({}, {}))
        self.assertEqual(betrieb.dauer_zeilen({}, {}, im_limit)[1::2], ["  none", "  none"])

    def test_ohne_tagebuch_und_mit_genanntem_projekt(self):
        self.assertIn("No Polier log found", betrieb.auswertung(self.historie))
        self.tagebuch([{"zeit": "2026-12-04T10:00:00", "schranke": "Deploy", "urteil": "ask", "modus": "scharf"}])
        self.assertIn("1: 1 open", betrieb.auswertung(self.historie, [self.projekt]))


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
