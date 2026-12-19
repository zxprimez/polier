"""Checks the base load report: read the first request from the record and split it by origin."""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "messung"))

import grundlast  # noqa: E402

KENNUNG = "11111111-2222-3333-4444-555555555555"
SYSTEM = "Du bist ein Assistent. " * 40
WERKZEUGE = [
    {"name": "Read", "description": "Liest eine Datei. " * 30},
    {"name": f"mcp__{KENNUNG}__suche", "description": "Sucht im Musterdienst. " * 20},
    {"name": "mcp__plugin_beispiel_server__tu", "description": "Tut etwas. " * 20},
]
HINWEISE = f"""<system-reminder>
The following skills are available for use with the Skill tool:

- beispiel:bauen: Baut etwas nach Vorgabe
- eigener-skill: Tut etwas Eigenes
</system-reminder>
<system-reminder>
Available agent types for the Agent tool:
- polier:gutachter: Kalter Prüfer
- general-purpose: Für alles
</system-reminder>
<system-reminder>
The following deferred tools are available via ToolSearch:
mcp__{KENNUNG}__lies
WebSearch
</system-reminder>
<system-reminder>
# MCP Server Instructions

The following MCP servers have provided instructions:

## {KENNUNG}
{{name}}Nutze die Suche sparsam.

## Hinweise
Diese Überschrift gehört zur Anleitung des Musterdienstes.
</system-reminder>
<system-reminder>
SessionStart hook additional context: Lageplan von Polier, per Skript gelesen: hooks/ kasse.py
</system-reminder>
<system-reminder>
Contents of C:\\Projekte\\laden\\CLAUDE.md (project instructions):

Antworte kurz.
</system-reminder>
"""

VERBRAUCH = {"input_tokens": 100, "cache_read_input_tokens": 900}


def text(inhalt):
    return {"type": "text", "text": inhalt}


def protokoll(datei, ordner="C:\\Projekte\\laden", name=True, anhang="", tag="2026-01-05", **anfrage):
    """Writes a session record with a recorded first request and returns its texts."""
    hinweise = HINWEISE.replace("{name}", 'This connector is named "Musterdienst".\n' if name else "")
    inhalt = [text("Bau die Kasse.")]
    if anhang:
        inhalt.append({"type": "image", "source": {"type": "base64", "data": anhang}})
    zeilen = [
        {"type": "user", "cwd": ordner, "timestamp": f"{tag}T10:00:00Z", "message": {"content": "Bau die Kasse."}},
        {"type": "api-request-shape", "shapeHash": "f1", "shape": {"system": [{"text": SYSTEM}], "tools": WERKZEUGE}},
        {"type": "api-request-blob", "hash": "b1", "message": {"role": "user", "content": [text(hinweise)]}},
        {"type": "api-request-blob", "hash": "b2", "message": {"role": "user", "content": inhalt}},
        {"type": "api-request", "shapeHash": "f1", "tail": ["b1", "b2"], **anfrage},
        {"type": "assistant", "message": {"model": "claude-x", "usage": VERBRAUCH}},
    ]
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
    return hinweise


class Grundlast(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.historie = Path(self.tmp.name) / "historie"

    def test_erste_anfrage_wird_nach_herkunft_aufgeteilt(self):
        hinweise = protokoll(self.historie / "laden" / "s1.jsonl")
        anfrage = grundlast.lies(self.historie / "laden" / "s1.jsonl")
        teile = anfrage["teile"]
        self.assertEqual(anfrage["tokens"], 1000)
        self.assertEqual(anfrage["namen"], {KENNUNG: "Musterdienst"})
        for herkunft, teil in (
            (grundlast.SELBST, "system text"),
            (grundlast.SELBST, "tool schemas"),
            (KENNUNG, "tool schemas"),
            (KENNUNG, "deferred tools"),
            (KENNUNG, "MCP instructions"),
            ("beispiel", "tool schemas"),  # a plugin's server counts towards the plugin
            ("beispiel", "skill list"),
            (grundlast.OHNE_PLUGIN, "skill list"),
            (grundlast.POLIER, "agent list"),
            (grundlast.POLIER, "hook context"),
            (grundlast.EIGEN, "instruction files"),
        ):
            self.assertGreater(teile[herkunft, teil], 0, (herkunft, teil))
        self.assertNotIn("Hinweise", {herkunft for herkunft, _ in teile})  # a heading is not a server
        self.assertIn("gehört zur Anleitung", hinweise)
        self.assertGreater(
            teile[KENNUNG, "MCP instructions"], len("Diese Überschrift gehört zur Anleitung des Musterdienstes")
        )
        # No character gets lost or counts twice
        schemata = sum(len(json.dumps(w, ensure_ascii=False)) for w in WERKZEUGE)
        self.assertEqual(sum(teile.values()), len(SYSTEM) + schemata + len(hinweise) + len("Bau die Kasse."))

    def test_angehaengter_lageplan_zaehlt_in_beiden_sprachen_zu_polier(self):
        for kopf in (
            "Lageplan von Polier zu diesem Auftrag: kasse.py",
            "Code map from Polier for this brief: kasse.py",
        ):
            teile = grundlast.Counter()
            grundlast.zerlege(f"<system-reminder>x</system-reminder>Bau die Kasse. {kopf}", teile, set())
            self.assertEqual(teile[grundlast.POLIER, "code map for the task"], len(kopf))

    def test_unvollstaendige_anfragen_fallen_weg(self):
        protokoll(self.historie / "laden" / "fortgesetzt.jsonl", keep=3)
        self.assertIsNone(grundlast.lies(self.historie / "laden" / "fortgesetzt.jsonl"))
        datei = self.historie / "laden" / "luecke.jsonl"
        protokoll(datei)
        datei.write_text(datei.read_text(encoding="utf-8").replace('"hash": "b2"', '"hash": "b9"'), encoding="utf-8")
        self.assertIsNone(grundlast.lies(datei))
        self.assertIsNone(grundlast.lies(self.historie / "fehlt.jsonl"))

    def test_bericht_nennt_verbinder_beim_namen_und_laesst_anhaenge_weg(self):
        for nr in range(3):  # only one of the sessions gives the name
            protokoll(self.historie / "laden" / f"s{nr}.jsonl", name=nr == 0)
        protokoll(self.historie / "laden" / "bild.jsonl", anhang="A" * 200_000)
        text = grundlast.auswertung(self.historie, tage=0)
        self.assertIn("Base load: 3 sessions, first request 1.0k tokens in the median", text)
        self.assertIn("1 sessions with a large attachment", text)
        self.assertIn("Connector Musterdienst", text)
        self.assertNotIn(KENNUNG, text)
        self.assertRegex(text, r"\n  polier +0\.\d")  # Polier's own share is always listed

    def test_messlaeufe_und_subagenten(self):
        protokoll(self.historie / "laden" / "echt.jsonl")
        protokoll(self.historie / "messung" / "lauf.jsonl", ordner="C:\\Users\\max\\AppData\\Local\\Temp\\polier-x")
        agent = self.historie / "laden" / "echt" / "subagents" / "agent-a1.jsonl"
        protokoll(agent)
        agent.with_suffix(".meta.json").write_text(json.dumps({"agentType": "polier:handwerker"}), encoding="utf-8")
        echt = grundlast.auswertung(self.historie, tage=0)
        self.assertIn("Base load: 1 sessions", echt)
        self.assertRegex(echt, r"polier:handwerker +1\.0 +1")
        self.assertIn("Base load: 1 sessions", grundlast.auswertung(self.historie, tage=0, messlaeufe=True))
        self.assertNotIn("handwerker", grundlast.auswertung(self.historie, tage=0, messlaeufe=True))
        self.assertIn("No session with a recorded first request", grundlast.auswertung(self.historie / "leer", tage=0))

    def test_zeitraum_zaehlt_den_starttag_nicht_das_aenderungsdatum(self):
        protokoll(self.historie / "laden" / "alt.jsonl")  # the file is fresh, the session is not
        self.assertIn("No session with a recorded first request", grundlast.auswertung(self.historie, tage=14))
        protokoll(self.historie / "laden" / "neu.jsonl", tag=time.strftime("%Y-%m-%d", time.gmtime()))
        self.assertIn("Base load: 1 sessions", grundlast.auswertung(self.historie, tage=14))


if __name__ == "__main__":
    unittest.main()
