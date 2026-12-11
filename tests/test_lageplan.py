"""Prüft den Lageplan (Karte des Codes) und was Subagenten beim Start mitbekommen."""

import os
import shutil
import sys
import unittest
from unittest import mock

from test_schreibschutz import HOOKS, Projekt, hook
from test_stand import NOTIZ

sys.path.insert(0, str(HOOKS))

import lageplan  # noqa: E402
import sitzungsstart  # noqa: E402


class Namen(unittest.TestCase):
    def test_oberste_ebene_in_mehreren_sprachen(self):
        for zeile, name in (
            ("def brutto(netto):", "brutto"),
            ("async def lade(pfad):", "lade"),
            ("class Bestand:", "Bestand"),
            ("export function runde(wert) {", "runde"),
            ("export default async function Seite() {", "Seite"),
            ("export const preis = (n) => n", "preis"),
            ("export interface Artikel {", "Artikel"),
            ("func (b *Bestand) Reserviere(n int) error {", "Reserviere"),
            ("pub fn mittelwert(werte: &[f64]) -> f64 {", "mittelwert"),
            ("public final class Lager {", "Lager"),
            ("type Zeile struct {", "Zeile"),
        ):
            with self.subTest(zeile=zeile):
                self.assertEqual(lageplan.namen(zeile), [name])

    def test_eingeruecktes_privates_und_main_fehlen(self):
        text = "class A:\n    def methode(self):\n        pass\n\ndef _hilfe():\n    pass\n\ndef main():\n    pass\n"
        self.assertEqual(lageplan.namen(text + "const lokal = 1\nimport os\nx = klasse()\n"), ["A"])

    def test_jeder_name_nur_einmal(self):
        self.assertEqual(lageplan.namen("def a():\n    pass\n\ndef a():\n    pass\n"), ["a"])


class Lageplan(Projekt):
    def quellen(self, anzahl, ordner="kasse"):
        for n in range(anzahl):
            self.schreibe(f"{ordner}/teil{n}.py", f"def tue_{n}():\n    pass\n\n\nclass Ding{n}:\n    pass\n")

    def test_kleine_projekte_bekommen_keinen(self):
        self.quellen(lageplan.AB - 1)
        self.assertIsNone(lageplan.lageplan(str(self.projekt)))

    def test_dateien_mit_namen_ohne_tests_und_erzeugtes(self):
        self.quellen(lageplan.AB)
        self.schreibe("tests/test_kasse.py", "def test_x():\n    pass\n")
        self.schreibe("kasse/teil0.test.ts", "export function versteckt() {}\n")
        self.schreibe("dist-app/gebaut.js", "function gebaut() {}\n")
        self.schreibe("README.md", "# Kasse\n")
        self.schreibe("kasse/prüfung.py", "def pruefe():\n    pass\n")
        text = lageplan.lageplan(str(self.projekt))
        self.assertIn(f"aus {lageplan.AB + 1} Quelldateien", text)
        self.assertIn(".py (pruefe)", text)  # macOS zerlegt das ü im Dateinamen, deshalb nur der Rest
        self.assertIn("; teil0.py (tue_0, Ding0); teil1.py (tue_1, Ding1)", text)
        for fremd in ("test_kasse", "versteckt", "gebaut", "README"):
            self.assertNotIn(fremd, text)

    def test_ignorierte_dateien_fehlen(self):
        self.quellen(lageplan.AB)
        self.schreibe(".gitignore", "erzeugt/\n")
        self.schreibe("erzeugt/modell.py", "def ignoriert():\n    pass\n")
        self.assertNotIn("ignoriert", lageplan.lageplan(str(self.projekt)))

    def test_namen_fuellen_den_platz_reihum_bis_zur_grenze(self):
        for n in range(40):
            self.schreibe(f"kasse/modul{n}.py", "".join(f"def funktion_{n}_{m}():\n    pass\n\n" for m in range(8)))
        text = lageplan.lageplan(str(self.projekt))
        self.assertLessEqual(len(text), lageplan.GRENZE)
        self.assertIn("modul0.py (funktion_0_0", text)
        self.assertIn("modul9.py (funktion_9_0", text)  # jede Datei bekommt einen Namen, bevor eine zwei bekommt

    def test_grosse_projekte_bekommen_keinen(self):
        for ordner in ("app/src/domain", "app/src/modules", "server/src", "admin/src/views"):
            self.quellen(60, ordner)
        self.assertIsNone(lageplan.lageplan(str(self.projekt)))  # ein Überblick nur über Ordner sparte nichts


class Sitzungsstart(Projekt):
    def setUp(self):
        super().setUp()
        for n in range(lageplan.AB):
            self.schreibe(f"kasse/teil{n}.py", f"def tue_{n}():\n    pass\n")

    def test_lageplan_kommt_nur_eingeschaltet(self):
        with mock.patch.dict(os.environ, {"POLIER_LAGEPLAN": "aus"}):
            self.assertIsNone(sitzungsstart.hinweis(str(self.projekt)))
        with mock.patch.dict(os.environ, {"POLIER_LAGEPLAN": "an"}):
            self.assertIn("teil0.py (tue_0)", sitzungsstart.hinweis(str(self.projekt)))

    def test_modellwahl_wird_der_sitzung_gesagt(self):
        with mock.patch.dict(os.environ, {"POLIER_SUBAGENTEN_MODELL": "sonnet"}):
            self.assertIn("starten auf sonnet", sitzungsstart.hinweis(str(self.projekt)))
        with mock.patch.dict(os.environ, {"POLIER_SUBAGENTEN_MODELL": "gpt"}):
            self.assertNotIn("Modellangabe", sitzungsstart.hinweis(str(self.projekt)))


class Subagent(Projekt):
    eingabe = {"hook_event_name": "SubagentStart", "agent_type": "general-purpose", "agent_id": "a1"}

    def test_bekommt_umfang_und_stand_mit_einordnung(self):
        self.assertIsNone(hook("sitzungsstart.py", self.eingabe, self.projekt))
        self.schreibe("NOTES.md", NOTIZ)
        self.schreibe(".polier/umfang.txt", "# Kasse\nkasse/**\n./tests/\n")
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        ausgabe = hook("sitzungsstart.py", self.eingabe, self.projekt)
        self.assertEqual(ausgabe["hookEventName"], "SubagentStart")
        text = ausgabe["additionalContext"]
        self.assertTrue(text.startswith("Hinweis von Polier, nur zur Einordnung des Projekts. Dein Auftrag bleibt"))
        self.assertIn("nur an diesen Dateien vor (.polier/umfang.txt): kasse/**, tests/.", text)
        self.assertIn("- [ ] Belege drucken", text)
        self.assertNotIn("Abnahme", text)  # die prüft die Hauptsitzung, nicht der Subagent

    def test_gutachter_bleibt_kalt(self):
        self.schreibe("NOTES.md", NOTIZ)
        for art in ("gutachter", "polier:gutachter"):
            with self.subTest(art=art):
                self.assertIsNone(hook("sitzungsstart.py", {**self.eingabe, "agent_type": art}, self.projekt))

    def test_abschaltbar(self):
        self.schreibe("NOTES.md", NOTIZ)
        with mock.patch.dict(os.environ, {"POLIER_SUBAGENTEN": "aus"}):
            self.assertIsNone(sitzungsstart.fuer_subagent(str(self.projekt), "Explore"))
        self.assertIn("Belege drucken", sitzungsstart.fuer_subagent(str(self.projekt), "Explore"))


class ZumAuftrag(Projekt):
    """Große Projekte bekommen keinen ganzen Lageplan, ihre Subagenten dafür einen zum Auftrag."""

    def setUp(self):
        super().setUp()
        for ordner in ("app/src/domain", "app/src/modules", "server/src", "admin/src/views"):
            for n in range(60):
                self.schreibe(f"{ordner}/teil{n}.py", f"def tue_{n}():\n    pass\n")
        self.schreibe("kasse/beleg.py", "def lade():\n    pass\n\n\ndef drucke_beleg():\n    pass\n")
        self.schreibe("lager/inventur.py", "def zaehle():\n    # jeder Beleg wird gedruckt und gezählt\n    pass\n")
        self.schreibe("lager/regal.py", "def raeume_ein():\n    pass\n")

    def test_waehlt_nach_pfad_namen_und_inhalt(self):
        text = lageplan.zum_auftrag(str(self.projekt), "Finde heraus, wo ein Beleg gedruckt wird.")
        self.assertTrue(text.startswith("Lageplan von Polier zu diesem Auftrag: von 243 Quelldateien"))
        self.assertIn("kasse/ beleg.py (drucke_beleg, lade)", text)  # der passende Name zuerst, höchstens zwei
        self.assertIn("lager/ inventur.py (zaehle)", text)  # das Wort steht dort nur im Inhalt
        self.assertNotIn("regal.py", text)
        self.assertNotIn("teil0.py", text)
        self.assertLessEqual(len(text), lageplan.GRENZE)

    def test_was_der_auftrag_schon_nennt_fehlt(self):
        text = lageplan.zum_auftrag(str(self.projekt), "Lies kasse\\beleg.py und finde, wer sonst Belege braucht.")
        self.assertNotIn("beleg.py", text)
        self.assertIn("inventur.py", text)
        text = lageplan.zum_auftrag(str(self.projekt), "In inventur.py fehlt etwas zum Beleg, und was macht teil3.py?")
        self.assertNotIn("inventur.py", text)  # der Dateiname allein reicht, wenn es ihn nur einmal gibt
        self.assertIn("beleg.py", text)

    def test_nichts_ohne_passende_woerter_und_in_kleinen_projekten(self):
        self.assertIsNone(lageplan.zum_auftrag(str(self.projekt), "Recherchiere im Netz die Mehrwertsteuersätze."))
        kleines = self.projekt / "kasse"
        for n in range(lageplan.AB):
            self.schreibe(f"kasse/beleg{n}.py", "def drucke_beleg():\n    pass\n")
        self.assertIsNone(lageplan.zum_auftrag(str(kleines), "Wo wird ein Beleg gedruckt?"))  # passt ganz

    def test_index_spart_das_lesen_und_merkt_aenderungen(self):
        auftrag = "Finde heraus, wo ein Beleg gedruckt wird."
        ohne = lageplan.zum_auftrag(str(self.projekt), auftrag)
        daten = self.projekt.parent / (self.projekt.name + "-daten")
        self.addCleanup(shutil.rmtree, daten, True)
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(daten)}):
            self.assertEqual(lageplan.zum_auftrag(str(self.projekt), auftrag), ohne)
            self.assertEqual(len(list(daten.glob("lageplan-*.json"))), 1)
            with mock.patch.object(lageplan, "namen", side_effect=AssertionError("liest trotz Index")):
                self.assertEqual(lageplan.zum_auftrag(str(self.projekt), auftrag), ohne)
            self.schreibe("lager/regal.py", "def drucke_beleg_ins_regal():\n    pass\n")
            with mock.patch.object(lageplan, "namen", wraps=lageplan.namen) as gelesen:
                self.assertIn("regal.py", lageplan.zum_auftrag(str(self.projekt), auftrag))
            self.assertEqual(gelesen.call_count, 1)  # nur die geänderte Datei
            next(daten.glob("lageplan-*.json")).write_text("kaputt", encoding="utf-8")
            self.assertIn("regal.py", lageplan.zum_auftrag(str(self.projekt), auftrag))

    def test_zeitbudget_bricht_ab_und_der_naechste_start_macht_weiter(self):
        auftrag = "Finde heraus, wo ein Beleg gedruckt wird."
        daten = self.projekt.parent / (self.projekt.name + "-daten")
        self.addCleanup(shutil.rmtree, daten, True)
        uhr = iter(range(1000))
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(daten)}):
            with mock.patch.object(lageplan.time, "monotonic", side_effect=lambda: next(uhr)):
                with mock.patch.object(lageplan, "ZEIT", 100):
                    self.assertIsNone(lageplan.zum_auftrag(str(self.projekt), auftrag))  # 243 Dateien, Zeit für 100
                    self.assertIsNone(lageplan.zum_auftrag(str(self.projekt), auftrag))
                    self.assertIn("beleg.py", lageplan.zum_auftrag(str(self.projekt), auftrag))
        with mock.patch.object(lageplan, "ZEIT", -1):
            self.assertIsNone(lageplan.zum_auftrag(str(self.projekt), auftrag))  # ohne Index: kein Lageplan

    def test_hook_haengt_ihn_an_den_auftrag(self):
        eingabe = {
            "tool_name": "Agent",
            "tool_use_id": "t1",
            "tool_input": {"prompt": "Wo wird ein Beleg gedruckt?", "description": "Suche", "subagent_type": "Explore"},
        }
        ausgabe = hook("agentenbudget.py", eingabe, self.projekt)
        self.assertNotIn("permissionDecision", ausgabe)  # die Entscheidung bleibt, wo sie war
        neu = ausgabe["updatedInput"]
        self.assertTrue(neu["prompt"].startswith("Wo wird ein Beleg gedruckt?\n\nLageplan von Polier zu diesem"))
        self.assertIn("drucke_beleg", neu["prompt"])
        self.assertEqual((neu["description"], neu["subagent_type"]), ("Suche", "Explore"))  # ersetzt die ganze Eingabe

    def test_hook_laesst_gutachter_und_abgeschaltetes_in_ruhe(self):
        eingabe = {"tool_name": "Agent", "tool_input": {"prompt": "Wo wird ein Beleg gedruckt?"}}
        gutachter = {**eingabe, "tool_input": {**eingabe["tool_input"], "subagent_type": "polier:gutachter"}}
        self.assertIsNone(hook("agentenbudget.py", gutachter, self.projekt))
        self.assertIsNone(hook("agentenbudget.py", {"tool_name": "Agent", "tool_input": {}}, self.projekt))
        for schalter in ("POLIER_LAGEPLAN", "POLIER_SUBAGENTEN"):
            with self.subTest(schalter=schalter), mock.patch.dict(os.environ, {schalter: "aus"}):
                self.assertIsNone(hook("agentenbudget.py", eingabe, self.projekt))


if __name__ == "__main__":
    unittest.main()
