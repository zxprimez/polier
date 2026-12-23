"""Tests the subagent budget, the instruction before compaction and the scope hint at session start."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_schreibschutz import HOOKS, Projekt, hook


def protokoll(projekt, starts, nebenkette=0):
    """A session log with this many subagent starts; nebenkette = starts from within a subagent."""
    zeilen = []
    for nummer in range(starts + nebenkette):
        nutzung = {"type": "tool_use", "id": f"t{nummer}", "name": "Agent", "input": {"prompt": "x"}}
        zeilen.append({"type": "assistant", "isSidechain": nummer >= starts, "message": {"content": [nutzung]}})
    zeilen.append({"type": "user", "message": {"content": 'Hier steht nur der Text "name":"Agent" in einer Frage.'}})
    pfad = Path(projekt) / "sitzung.jsonl"
    pfad.write_text("\n".join(json.dumps(z, separators=(",", ":")) for z in zeilen) + "\n", encoding="utf-8")
    return str(pfad)


class Agentenbudget(Projekt):
    def urteil(self, starts, umgebung=None, dieser="neu", nebenkette=0):
        eingabe = {
            "tool_name": "Agent",
            "tool_use_id": dieser,
            "tool_input": {"prompt": "x"},
            "cwd": str(self.projekt),
            "transcript_path": protokoll(self.projekt, starts, nebenkette),
        }
        ergebnis = subprocess.run(
            [sys.executable, str(HOOKS / "agentenbudget.py")],
            input=json.dumps(eingabe).encode("utf-8"),
            capture_output=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.projekt), "POLIER_MODUS": "", **(umgebung or {})},
            timeout=20,
        )
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        return (
            json.loads(ergebnis.stdout)["hookSpecificOutput"]["permissionDecision"]
            if ergebnis.stdout.strip()
            else "allow"
        )

    def test_fragt_nur_an_den_schwellen(self):
        self.assertEqual(
            [self.urteil(n) for n in (0, 9, 10, 11, 19, 20, 21, 30, 40, 60, 80)],
            ["allow"] * 2 + ["ask"] + ["allow"] * 2 + ["ask", "allow", "allow", "ask", "allow", "ask"],
        )

    def test_eigene_grenze_und_abschalten(self):
        self.assertEqual(self.urteil(3, {"POLIER_AGENTEN_MAX": "3"}), "ask")
        self.assertEqual(self.urteil(2, {"POLIER_AGENTEN_MAX": "3"}), "allow")
        self.assertEqual(self.urteil(50, {"POLIER_AGENTEN_MAX": "0"}), "allow")
        self.assertEqual(self.urteil(10, {"POLIER_AGENTEN_MAX": "kaputt"}), "ask")

    def test_zaehlt_weder_den_laufenden_aufruf_noch_subagenten_von_subagenten(self):
        self.assertEqual(self.urteil(10, dieser="t9"), "allow")  # t9 is already in the log: it is number 10
        self.assertEqual(self.urteil(5, nebenkette=20), "allow")

    def test_kolonne_und_schattenlauf_fragen_nicht(self):
        self.schreibe(".polier/kolonne.laeuft", "")
        self.assertEqual(self.urteil(10), "allow")
        (self.projekt / ".polier" / "kolonne.laeuft").unlink()
        self.assertEqual(self.urteil(10, {"POLIER_MODUS": "schatten"}), "allow")
        eintrag = json.loads((self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((eintrag["schranke"], eintrag["modus"]), ("Agentenbudget", "schatten"))

    def test_mehrere_starts_in_einer_nachricht_ueberspringen_die_grenze_nicht(self):
        # nine earlier starts, then three at once: the second of the three is number 11 and has to ask
        pfad = protokoll(self.projekt, 12)
        urteile = []
        for dieser in ("t9", "t10", "t11"):
            eingabe = {"tool_name": "Agent", "tool_use_id": dieser, "tool_input": {"prompt": "x"}}
            ausgabe = hook("agentenbudget.py", {**eingabe, "transcript_path": pfad}, self.projekt)
            urteile.append(ausgabe["permissionDecision"] if ausgabe else "allow")
        self.assertEqual(urteile, ["allow", "ask", "allow"])

    def test_ohne_protokoll_bleibt_der_hook_still(self):
        eingabe = {"tool_name": "Agent", "tool_input": {}, "transcript_path": str(self.projekt / "fehlt.jsonl")}
        self.assertIsNone(hook("agentenbudget.py", eingabe, self.projekt))


class Modellwahl(Projekt):
    """POLIER_SUBAGENTEN_MODELL: subagents without a model start on the requested, cheaper model."""

    def eingabe_nach_hook(self, sitzung="claude-opus-5-5", wunsch="sonnet", handwerker="", **eingabe):
        pfad = self.projekt / "sitzung.jsonl"
        zeile = {"type": "assistant", "message": {"model": sitzung, "content": [{"type": "text", "text": "x"}]}}
        pfad.write_text(json.dumps(zeile, separators=(",", ":")) + "\n", encoding="utf-8")
        daten = {"tool_name": "Agent", "tool_use_id": "t1", "transcript_path": str(pfad)}
        daten["tool_input"] = {"prompt": "Bau die Kasse.", "description": "Kasse", **eingabe}
        with mock.patch.dict(os.environ, {"POLIER_SUBAGENTEN_MODELL": wunsch, "POLIER_HANDWERKER": handwerker}):
            ausgabe = hook("agentenbudget.py", daten, self.projekt)
        return ausgabe and ausgabe["updatedInput"]

    def test_setzt_das_modell_und_laesst_den_rest(self):
        neu = self.eingabe_nach_hook(subagent_type="general-purpose")
        self.assertEqual(
            neu,
            {"prompt": "Bau die Kasse.", "description": "Kasse", "subagent_type": "general-purpose", "model": "sonnet"},
        )
        self.assertEqual(self.eingabe_nach_hook()["model"], "sonnet")  # without a type: general-purpose
        self.assertEqual(self.eingabe_nach_hook(subagent_type="Explore", wunsch="haiku")["model"], "haiku")

    def test_ausdrueckliche_wahl_und_eigene_typen_bleiben(self):
        self.assertIsNone(self.eingabe_nach_hook(model="opus"))
        self.assertIsNone(self.eingabe_nach_hook(subagent_type="polier:gutachter"))
        self.assertIsNone(self.eingabe_nach_hook(subagent_type="fork"))

    def test_hebt_nie_auf_ein_teureres_modell(self):
        self.assertIsNone(self.eingabe_nach_hook(sitzung="claude-sonnet-5-5"))
        self.assertIsNone(self.eingabe_nach_hook(sitzung="claude-haiku-5-5"))
        self.assertIsNone(self.eingabe_nach_hook(sitzung="unbekannt"))

    def test_ohne_einstellung_oder_mit_unsinn_aendert_sich_nichts(self):
        self.assertIsNone(self.eingabe_nach_hook(wunsch=""))
        self.assertIsNone(self.eingabe_nach_hook(wunsch="gpt"))

    def test_rollen_agenten_laufen_nie_teurer_als_die_sitzung(self):
        def rolle(name, sitzung, **mehr):
            neu = self.eingabe_nach_hook(sitzung=sitzung, wunsch="", subagent_type=f"polier:{name}", **mehr)
            return neu and neu["model"]

        self.assertEqual(rolle("handwerker", "claude-sonnet-5-5"), "sonnet")
        self.assertEqual(rolle("handwerker", "claude-haiku-5-5"), "haiku")
        self.assertEqual(rolle("rechercheur", "claude-haiku-5-5"), "haiku")
        for name, sitzung in (("handwerker", "opus"), ("handwerker", "fable"), ("rechercheur", "sonnet")):
            self.assertIsNone(rolle(name, f"claude-{sitzung}-5-5"), (name, sitzung))
        self.assertIsNone(rolle("schreiber", "claude-haiku-5-5"))
        self.assertIsNone(rolle("handwerker", "unbekannt"))
        self.assertIsNone(rolle("handwerker", "claude-sonnet-5-5", model="opus"))  # chosen explicitly

    def test_rollen_im_hook_und_in_den_agenten_dateien_stimmen_ueberein(self):
        sys.path.insert(0, str(HOOKS))
        from agentenbudget import ROLLEN, STUFEN

        agenten = HOOKS.parent / "agents"
        for name, modell in ROLLEN.items():
            kopf = (agenten / f"{name}.md").read_text(encoding="utf-8").split("---")[1]
            self.assertIn(f"\nmodel: {modell}\n", kopf, name)
            self.assertIn(f"\nname: {name}\n", kopf)
            self.assertIn(modell, STUFEN)
        dateien = {p.stem for p in agenten.glob("*.md")}
        self.assertEqual(dateien, {*ROLLEN, "gutachter"})

    def test_jede_rolle_hat_eine_feste_werkzeugliste(self):
        # Without a list, an agent loads every schema and the skill list: 71,000 instead of 20,000 tokens at start
        for datei in (HOOKS.parent / "agents").glob("*.md"):
            kopf = datei.read_text(encoding="utf-8").split("---")[1]
            zeile = next((z for z in kopf.splitlines() if z.startswith("tools: ")), "")
            werkzeuge = {w.strip() for w in zeile[7:].split(",")}
            self.assertTrue({"Read", "Grep", "Glob"} <= werkzeuge, datei.name)
            zu_viel = {w for w in werkzeuge if w in ("Skill", "Agent", "Task", "*") or w.startswith("mcp__")}
            self.assertFalse(zu_viel, datei.name)

    def test_handwerker_schalter_lenkt_nur_subagenten_ohne_eigene_rolle_um(self):
        neu = self.eingabe_nach_hook(wunsch="", handwerker="an", subagent_type="general-purpose")
        soll = {"prompt": "Bau die Kasse.", "description": "Kasse", "subagent_type": "polier:handwerker"}
        self.assertEqual(neu, soll)
        self.assertEqual(self.eingabe_nach_hook(wunsch="", handwerker="AN")["subagent_type"], "polier:handwerker")
        for typ in ("Explore", "Plan", "fork", "polier:rechercheur", "polier:gutachter", "anderes:agent"):
            self.assertIsNone(self.eingabe_nach_hook(wunsch="", handwerker="an", subagent_type=typ), typ)
        for wert in ("", "aus", "ja"):
            self.assertIsNone(self.eingabe_nach_hook(wunsch="", handwerker=wert, subagent_type="general-purpose"), wert)

    def test_umgelenkter_handwerker_behaelt_die_modellregeln(self):
        def start(**mehr):
            return self.eingabe_nach_hook(handwerker="an", subagent_type="general-purpose", **mehr)

        self.assertEqual(start(wunsch="sonnet")["model"], "sonnet")  # the setting for the chosen type still applies
        # as a role, never more expensive than the session
        self.assertEqual(start(wunsch="", sitzung="claude-sonnet-5-5")["model"], "sonnet")
        self.assertNotIn("model", start(wunsch=""))  # on Opus, the role keeps its model
        self.assertEqual(start(wunsch="", model="haiku")["model"], "haiku")  # chosen explicitly


class Komprimierung(Projekt):
    def anweisung(self):
        ergebnis = subprocess.run(
            [sys.executable, str(HOOKS / "komprimierung.py")],
            input=json.dumps({"hook_event_name": "PreCompact", "trigger": "auto", "cwd": str(self.projekt)}).encode(),
            capture_output=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.projekt)},
            timeout=20,
        )
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        return ergebnis.stdout.decode("utf-8")

    def test_ohne_bauplan_keine_anweisung(self):
        self.assertEqual(self.anweisung(), "")

    def test_nennt_bauplan_und_zuletzt_rote_kriterien(self):
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        text = self.anweisung()
        self.assertIn(".polier/grundriss.md", text)
        self.assertIn("Entscheidungen", text)
        self.assertNotIn("rot", text)
        zeilen = [
            {"zeit": "2026-12-01T10:00:00", "abnahme": "rot", "rot": ["Tests"], "kriterien": 2},
            {"zeit": "2026-12-01T10:05:00", "schranke": "Löschen", "urteil": "deny"},
            {"zeit": "2026-12-01T10:09:00", "abnahme": "rot", "rot": ["Lint", "Übersetzung"], "kriterien": 2},
        ]
        self.schreibe(".polier/bautagebuch.jsonl", "\n".join(json.dumps(z, ensure_ascii=False) for z in zeilen) + "\n")
        self.assertIn("waren rot: Lint, Übersetzung.", self.anweisung())
        self.schreibe(".polier/bautagebuch.jsonl", json.dumps({"abnahme": "gruen", "rot": []}) + "\n")
        self.assertNotIn("waren rot", self.anweisung())


class UmfangsHinweis(Projekt):
    def test_sitzungsstart_nennt_den_umfang_auch_ohne_abnahme(self):
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        eingabe = {"hook_event_name": "SessionStart", "source": "startup"}
        self.assertNotIn("umfang.txt", hook("sitzungsstart.py", eingabe, self.projekt)["additionalContext"])
        self.schreibe(".polier/umfang.txt", "src/**\n")
        text = hook("sitzungsstart.py", eingabe, self.projekt)["additionalContext"]
        self.assertIn(".polier/umfang.txt", text)
        self.assertLess(len(text), 300)


if __name__ == "__main__":
    unittest.main()
