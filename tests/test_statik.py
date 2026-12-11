"""Prüft die mechanische Statik-Prüfung von Grundriss und Abnahme."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

WURZEL = Path(__file__).resolve().parent.parent
STATIK = WURZEL / "skills" / "statik" / "statik.py"
VORLAGE = WURZEL / "skills" / "grundriss" / "vorlagen" / "grundriss.md"
sys.path.insert(0, str(STATIK.parent))

from statik import pruefe_abnahme, pruefe_grundriss  # noqa: E402

GUTER_GRUNDRISS = """# Grundriss: Leihliste

## Ziel

Familie Mustermann sieht, wer welches Werkzeug ausgeliehen hat.

## Rollen

| Rolle | Wer ist das? | Darf | Darf nicht |
| --- | --- | --- | --- |
| Verleiher | Max Mustermann | Einträge anlegen und schließen | fremde Listen sehen |

## Abläufe

### Werkzeug verleihen

1. Max wählt das Werkzeug.
2. Max trägt Monika Mustermann als Ausleiherin ein.
3. Die Liste zeigt den Eintrag mit Datum.

Fehlerfälle: Ist das Werkzeug schon verliehen, zeigt die Liste, bei wem.

## Regeln

- Ein Werkzeug ist nie an zwei Personen gleichzeitig verliehen.

## Abnahme

| Kriterium | Prüft | Befehl |
| --- | --- | --- |
| Tests | Regel Doppelverleih | python -m unittest |
"""

ENGLISCHER_GRUNDRISS = """# Plan: Lending list

## Goal

The Doe family sees who has borrowed which tool.

## Roles

| Role | Who is this? | May | May not |
| --- | --- | --- | --- |
| Lender | John Doe | create and close entries | see other lists |

## Flows

### Lend a tool

1. John picks the tool.
2. John enters Jane Doe as borrower.
3. The list shows the entry with a date.

Error cases: if the tool is already lent, the list shows to whom.

## Rules

- A tool is never lent to two people at once.

## Acceptance

| Criterion | Checks | Command |
| --- | --- | --- |
| Tests | Rule double lending | python -m unittest |
"""


class Grundriss(unittest.TestCase):
    def test_guter_grundriss_hat_keine_befunde(self):
        self.assertEqual(pruefe_grundriss(GUTER_GRUNDRISS), [])

    def test_englischer_grundriss_hat_keine_befunde(self):
        self.assertEqual(pruefe_grundriss(ENGLISCHER_GRUNDRISS), [])

    def test_englischer_grundriss_ohne_regeln_meldet_den_abschnitt(self):
        text = ENGLISCHER_GRUNDRISS.replace("## Rules", "## Constraints")
        self.assertTrue(any("'Regeln' fehlt" in b for b in pruefe_grundriss(text)))
        self.assertIn("'Rules' fehlt", "".join(pruefe_grundriss(text)).replace("'Regeln'", "'Rules'"))

    def test_englische_vorlage_wird_als_vorlage_erkannt(self):
        vorlage = VORLAGE.with_name("grundriss.en.md").read_text(encoding="utf-8")
        self.assertTrue(any("Platzhalter" in b for b in pruefe_grundriss(vorlage)))

    def test_leere_vorlage_hat_viele_befunde(self):
        befunde = pruefe_grundriss(VORLAGE.read_text(encoding="utf-8"))
        self.assertTrue(any("Platzhalter" in b for b in befunde))

    def test_luecken_werden_gefunden(self):
        text = GUTER_GRUNDRISS.replace("Einträge anlegen und schließen", "")
        text = text.replace("Fehlerfälle: Ist das Werkzeug schon verliehen, zeigt die Liste, bei wem.", "")
        text = text.replace("- Ein Werkzeug ist nie an zwei Personen gleichzeitig verliehen.", "")
        text = text.replace("## Ziel", "## Zweck")
        befunde = "\n".join(pruefe_grundriss(text))
        for erwartet in ("'Ziel' fehlt", "'Verleiher' hat keine Rechte", "keinen Fehlerfall", "keine Regel"):
            self.assertIn(erwartet, befunde)


AENDERUNG = """# Änderung: Rundung bei Rabatten

Stand: 2026-12-03

## Ziel

Max Mustermann sieht auf der Rechnung den richtig gerundeten Rabatt.

## Ist

Ein Rabatt von 10 Prozent auf 0,05 Euro ergibt 0,01 Euro zu viel.

Wo im Code: `datei.py:12`, Funktion rabatt

## Soll

Der Rabatt wird kaufmännisch gerundet.

## Bleibt unverändert

- Die Summe ohne Rabatt.

## Nicht im Umfang

- Die Anzeige der Währung.

## Abnahme

| Kriterium | Prüft | Befehl in abnahme.yaml |
| --- | --- | --- |
| Tests | Soll und Bestehendes | python -m unittest |
"""

AENDERUNG_EN = (
    AENDERUNG.replace("## Ziel", "## Goal")
    .replace("## Ist", "## Current")
    .replace("## Soll", "## Target")
    .replace("## Bleibt unverändert", "## Stays unchanged")
    .replace("## Abnahme", "## Acceptance")
)


class Aenderung(unittest.TestCase):
    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = Path(self._ordner.name)
        (self.projekt / "datei.py").write_text("", encoding="utf-8")

    def befunde(self, text):
        return "\n".join(pruefe_grundriss(text, self.projekt))

    def test_vollstaendige_aenderung_hat_keine_befunde(self):
        self.assertEqual(pruefe_grundriss(AENDERUNG, self.projekt), [])

    def test_ohne_projekt_wird_nur_die_form_geprueft(self):
        text = AENDERUNG.replace("`datei.py:12`", "`gibtsnicht.py`")
        self.assertEqual(pruefe_grundriss(text), [])

    def test_genannter_pfad_ohne_datei_wird_gemeldet(self):
        text = AENDERUNG.replace("`datei.py:12`", "`src/erfunden.py`")
        self.assertIn("`src/erfunden.py` aus 'Ist' gibt es im Projekt nicht", self.befunde(text))

    def test_zeilennummer_wird_vor_der_pruefung_abgeschnitten(self):
        for angabe in ("datei.py:12", "datei.py:12-30"):
            self.assertEqual(pruefe_grundriss(AENDERUNG.replace("datei.py:12", angabe), self.projekt), [])
        text = AENDERUNG.replace("datei.py:12", "weg.py:12")
        self.assertIn("`weg.py` aus 'Ist'", self.befunde(text))

    def test_ist_ohne_pfad_wird_gemeldet(self):
        text = AENDERUNG.replace("Wo im Code: `datei.py:12`, Funktion rabatt", "Wo im Code: in der Rechnung")
        self.assertIn("'Ist' nennt keine Datei", self.befunde(text))

    def test_leeres_bleibt_unveraendert_wird_gemeldet(self):
        text = AENDERUNG.replace("- Die Summe ohne Rabatt.", "")
        self.assertIn("Unter 'Bleibt unverändert' steht nichts", self.befunde(text))

    def test_fehlendes_soll_wird_gemeldet(self):
        text = AENDERUNG.replace("## Soll", "## Wunsch")
        self.assertIn("'Soll' fehlt", self.befunde(text))

    def test_englische_form_wird_erkannt(self):
        self.assertEqual(pruefe_grundriss(AENDERUNG_EN, self.projekt), [])
        text = AENDERUNG_EN.replace("## Target", "## Wish")
        self.assertIn("'Soll' fehlt", self.befunde(text))
        self.assertNotIn("'Rollen' fehlt", self.befunde(text))

    def test_beide_vorlagen_haben_platzhalter(self):
        for name in ("aenderung.md", "aenderung.en.md"):
            vorlage = VORLAGE.with_name(name).read_text(encoding="utf-8")
            befunde = "\n".join(pruefe_grundriss(vorlage, self.projekt))
            self.assertIn("Platzhalter", befunde, name)
            self.assertNotIn("'Rollen' fehlt", befunde, name)

    def test_normaler_grundriss_verlangt_weiter_rollen_ablaeufe_regeln(self):
        text = "# Grundriss: Leer\n\n## Ziel\n\nFamilie Mustermann.\n\n## Abnahme\n\nx\n"
        befunde = self.befunde(text)
        for erwartet in ("'Rollen' fehlt", "'Abläufe' fehlt", "'Regeln' fehlt"):
            self.assertIn(erwartet, befunde)
        self.assertNotIn("'Soll' fehlt", befunde)


class Abnahme(unittest.TestCase):
    def test_gute_abnahme(self):
        text = f"kriterien:\n  - name: Tests\n    befehl: {Path(sys.executable).name} -m unittest\n"
        self.assertEqual(pruefe_abnahme(text, WURZEL), [])

    def test_schwache_und_kaputte_kriterien(self):
        text = (
            "kriterien:\n  - name: Fake\n    befehl: exit 0\n  - name: Echo\n    befehl: echo ok\n"
            "  - name: Fehlt\n    befehl: gibtsnicht-xyz --test\n"
        )
        befunde = "\n".join(pruefe_abnahme(text, WURZEL))
        self.assertIn("'Fake' ist immer grün", befunde)
        self.assertIn("'Echo' ist immer grün", befunde)
        self.assertIn("'gibtsnicht-xyz'", befunde)
        self.assertIn("keine Kriterien", pruefe_abnahme("kriterien:\n", WURZEL)[0])
        self.assertIn("passt nicht", pruefe_abnahme("kriterien:\n  befehl: x\n", WURZEL)[0])

    def test_skript_meldet_fehlende_dateien_mit_exit_1(self):
        with tempfile.TemporaryDirectory() as ordner:
            ergebnis = subprocess.run(
                [sys.executable, str(STATIK), ordner], capture_output=True, text=True, encoding="utf-8"
            )
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("grundriss.md fehlt", ergebnis.stdout)

    def test_englische_ausgabe_mit_polier_sprache(self):
        with tempfile.TemporaryDirectory() as ordner:
            umgebung = {**os.environ, "POLIER_SPRACHE": "en"}
            ergebnis = subprocess.run(
                [sys.executable, str(STATIK), ordner], capture_output=True, text=True, encoding="utf-8", env=umgebung
            )
        self.assertIn("grundriss.md is missing", ergebnis.stdout)
        self.assertIn("findings", ergebnis.stdout)


if __name__ == "__main__":
    unittest.main()
