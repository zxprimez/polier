"""Prüft Schreibschutz (Edit/Write auf heikle Dateien) und den Hinweis beim Sitzungsstart."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  die Tests laufen ohne fremde Einstellungen und auf Deutsch

HOOKS = Path(__file__).resolve().parent.parent / "hooks"


def hook(name, eingabe, projekt, modus=None):
    umgebung = {**os.environ, "CLAUDE_PROJECT_DIR": str(projekt)}
    umgebung.pop("POLIER_MODUS", None)
    if modus:
        umgebung["POLIER_MODUS"] = modus
    ergebnis = subprocess.run(
        [sys.executable, str(HOOKS / name)],
        input=json.dumps({**eingabe, "cwd": str(projekt)}).encode("utf-8"),
        capture_output=True,
        env=umgebung,
        timeout=20,
    )
    assert ergebnis.returncode == 0, ergebnis.stderr
    return json.loads(ergebnis.stdout)["hookSpecificOutput"] if ergebnis.stdout.strip() else None


class Projekt(unittest.TestCase):
    def setUp(self):
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        self.projekt = Path(self._ordner.name)
        for befehl in (
            ["init", "-q", "-b", "main"],
            ["config", "user.email", "max.mustermann@example.com"],
            ["config", "user.name", "Max Mustermann"],
        ):
            subprocess.run(["git", *befehl], cwd=self.projekt, check=True, capture_output=True)

    def schreibe(self, name, inhalt="x\n"):
        pfad = self.projekt / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(inhalt, encoding="utf-8")

    def commit(self):
        subprocess.run(["git", "add", "-A"], cwd=self.projekt, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=self.projekt, check=True, capture_output=True)


class Schreibschutz(Projekt):
    def urteil(self, pfad, werkzeug="Edit", modus=None):
        feld = "notebook_path" if werkzeug == "NotebookEdit" else "file_path"
        ausgabe = hook("schreibschutz.py", {"tool_name": werkzeug, "tool_input": {feld: pfad}}, self.projekt, modus)
        return ausgabe["permissionDecision"] if ausgabe else "allow"

    def test_polier_schalter_in_den_einstellungen_fragen_nach(self):
        def urteil(werkzeug, **eingabe):
            eingabe["file_path"] = ".claude/settings.json"
            ausgabe = hook("schreibschutz.py", {"tool_name": werkzeug, "tool_input": eingabe}, self.projekt)
            return ausgabe["permissionDecisionReason"] if ausgabe else None

        alt = '{\n  "env": {\n    "POLIER_HANDWERKER": "an"\n  },\n  "theme": "dark"\n}\n'
        self.schreibe(".claude/settings.json", alt)
        self.assertIsNone(urteil("Edit", old_string='"dark"', new_string='"light"'))
        self.assertIsNone(urteil("Write", content=alt.replace("dark", "light")))
        grund = urteil("Edit", old_string='"an"', new_string='"an",\n    "POLIER_MODUS": "schatten"')
        self.assertIn("Polier-Schreibschutz Schalter", grund)
        self.assertIn("POLIER_MODUS", grund)
        self.assertIn("POLIER_HANDWERKER", urteil("Edit", old_string='"an"', new_string='"aus"'))  # nur der Wert
        self.assertIn("POLIER_HANDWERKER", urteil("Write", content='{"theme": "dark"}'))
        self.assertIn("POLIER_BELEGE", urteil("Write", content=alt.replace('"an"', '"an", "POLIER_BELEGE": "aus"')))
        neu = hook(
            "schreibschutz.py",
            {"tool_name": "Write", "tool_input": {"file_path": "x/.claude/settings.local.json", "content": alt}},
            self.projekt,
        )
        self.assertEqual(neu["permissionDecision"], "ask")  # auch eine neue Datei
        andere = {"file_path": "docs/settings.json", "content": '{"env": {"POLIER_MODUS": "schatten"}}'}
        self.assertIsNone(hook("schreibschutz.py", {"tool_name": "Write", "tool_input": andere}, self.projekt))

    def test_geheimnisse_fragen_nach(self):
        for pfad in (".env", "config/.env.production", "certs/server.key", "id_rsa"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.urteil(pfad, "Write"), "ask")
        for pfad in (".env.example", "src/app.py", "README.md", "id_rsa.pub"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.urteil(pfad, "Write"), "allow")

    def test_abnahme_und_migration_erst_nach_commit(self):
        self.schreibe(".polier/abnahme.yaml", "kriterien:\n")
        self.schreibe("db/migrations/001_start.sql", "CREATE TABLE t (id int);\n")
        self.assertEqual(self.urteil(".polier/abnahme.yaml"), "allow")  # Entwurf, noch nicht committet
        self.assertEqual(self.urteil("db/migrations/001_start.sql"), "allow")
        self.commit()
        self.assertEqual(self.urteil(".polier/abnahme.yaml"), "ask")
        self.assertEqual(self.urteil(str(self.projekt / ".polier" / "abnahme.yaml")), "ask")  # absoluter Pfad
        self.assertEqual(self.urteil("db/migrations/001_start.sql", "MultiEdit"), "ask")
        self.assertEqual(self.urteil("db/migrations/002_neu.sql", "Write"), "allow")  # neue Migration
        self.assertEqual(self.urteil(".polier/grundriss.md"), "allow")

    def test_abnahme_ist_auch_anders_geschrieben_geschuetzt(self):
        self.schreibe(".polier/abnahme.yaml", "kriterien:\n")
        self.commit()
        if not (self.projekt / ".polier" / "Abnahme.yaml").is_file():
            self.skipTest("Dateisystem unterscheidet Groß- und Kleinschreibung")
        self.assertEqual(self.urteil(".polier/Abnahme.yaml"), "ask")

    def test_schattenlauf_protokolliert_nur(self):
        self.assertEqual(self.urteil(".env", "Write", modus="schatten"), "allow")
        eintrag = json.loads((self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((eintrag["schranke"], eintrag["datei"]), ("Schreibschutz Geheimnisse", ".env"))

    def test_notizbuch_und_fehlender_pfad(self):
        self.assertEqual(self.urteil("analyse.ipynb", "NotebookEdit"), "allow")
        self.assertIsNone(hook("schreibschutz.py", {"tool_name": "Edit", "tool_input": {}}, self.projekt))


class Pruefungen(Projekt):
    """Regel Prüfungen: Ein Test wird übersprungen oder die CI darf scheitern."""

    TEST = "def test_summe():\n    assert summe([1, 2]) == 3\n"
    SCHRITT = "      - run: npm test\n"

    def urteil(self, pfad, alt, neu, werkzeug="Edit"):
        eingabe = {"file_path": pfad, "old_string": alt, "new_string": neu}
        if werkzeug == "Write":
            eingabe = {"file_path": pfad, "content": neu}
        elif werkzeug == "MultiEdit":
            eingabe = {"file_path": pfad, "edits": [{"old_string": "a", "new_string": "b"}, eingabe]}
        ausgabe = hook("schreibschutz.py", {"tool_name": werkzeug, "tool_input": eingabe}, self.projekt)
        return (ausgabe["permissionDecision"], ausgabe["permissionDecisionReason"]) if ausgabe else ("allow", "")

    def test_uebersprungene_tests_fragen_nach(self):
        for pfad, alt, neu in (
            ("tests/test_kasse.py", self.TEST, "@pytest.mark.skip\n" + self.TEST),
            ("tests/test_kasse.py", self.TEST, '@pytest.mark.xfail(reason="später")\n' + self.TEST),
            ("test_kasse.py", self.TEST, '@unittest.skip("später")\n' + self.TEST),
            ("src/kasse.test.ts", "it('zählt', () => {", "it.skip('zählt', () => {"),
            ("src/kasse.spec.js", "describe('Kasse', () => {", "describe.only('Kasse', () => {"),
            ("src/__tests__/kasse.js", "it('zählt', () => {", "xit('zählt', () => {"),
            ("kasse_test.go", "func TestSumme(t *testing.T) {", 'func TestSumme(t *testing.T) {\n\tt.Skip("später")'),
        ):
            with self.subTest(pfad=pfad, neu=neu):
                urteil, grund = self.urteil(pfad, alt, neu)
                self.assertEqual(urteil, "ask")
                self.assertIn("Schreibschutz Prüfungen", grund)
        self.assertEqual(
            self.urteil("tests/test_kasse.py", self.TEST, "@pytest.mark.skip\n" + self.TEST, "MultiEdit")[0], "ask"
        )
        eintrag = (self.projekt / ".polier" / "bautagebuch.jsonl").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(json.loads(eintrag)["schranke"], "Schreibschutz Prüfungen")

    def test_write_vergleicht_mit_der_vorhandenen_datei(self):
        mit = "@pytest.mark.skip\n" + self.TEST
        self.assertEqual(self.urteil("tests/test_neu.py", None, mit, "Write")[0], "ask")  # neue Datei
        self.schreibe("tests/test_kasse.py", self.TEST)
        self.assertEqual(self.urteil("tests/test_kasse.py", None, mit, "Write")[0], "ask")
        self.schreibe("tests/test_kasse.py", mit)
        self.assertEqual(self.urteil("tests/test_kasse.py", None, mit + "\n# Kommentar\n", "Write")[0], "allow")
        self.assertEqual(self.urteil("tests/test_kasse.py", None, self.TEST, "Write")[0], "allow")  # Skip entfernt

    def test_aufgeweichte_ci_fragt_nach(self):
        for pfad, neu in (
            (".github/workflows/ci.yml", self.SCHRITT + "        continue-on-error: true\n"),
            (".github/workflows/ci.yaml", "      - run: npm test || true\n"),
            (".pre-commit-config.yaml", "        entry: bash -c 'ruff check . || true'\n"),
            (".husky/pre-commit", "npm test || true\n"),
        ):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.urteil(pfad, self.SCHRITT, neu)[0], "ask")

    def test_gewoehnliche_aenderungen_bleiben_frei(self):
        skip = "@pytest.mark.skip\n" + self.TEST
        for pfad, alt, neu in (
            ("tests/test_kasse.py", self.TEST, self.TEST.replace("== 3", "== 4")),  # Erwartung geändert
            ("tests/test_kasse.py", self.TEST, ""),  # Test gelöscht: nicht Sache dieser Regel
            ("tests/test_kasse.py", skip, self.TEST),  # Skip entfernt
            ("tests/test_kasse.py", skip, skip.replace("summe", "total")),  # Skip war schon da
            ("src/kasse.py", "x = 1", 'x = "@pytest.mark.skip und it.skip( als Text"'),  # kein Test
            ("README.md", "alt", "continue-on-error: true"),  # keine Prüfkonfiguration
            (".github/workflows/ci.yml", self.SCHRITT, "      - run: npm run test:all\n"),
            (".github/workflows/ci.yml", "continue-on-error: true", "continue-on-error: false"),
            ("src/kasse.test.ts", "it('zählt', () => {", "it('zählt richtig', () => {"),
        ):
            with self.subTest(pfad=pfad, neu=neu):
                self.assertEqual(self.urteil(pfad, alt, neu)[0], "allow")


class Sitzungsstart(Projekt):
    def hinweis(self):
        ausgabe = hook("sitzungsstart.py", {"hook_event_name": "SessionStart", "source": "startup"}, self.projekt)
        return ausgabe["additionalContext"] if ausgabe else None

    def test_ohne_bauplan_kein_hinweis(self):
        self.assertIsNone(self.hinweis())

    def test_hinweis_nennt_bauplan_und_kriterien(self):
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        self.assertIn(".polier/grundriss.md", self.hinweis())
        self.schreibe(
            ".polier/abnahme.yaml", "kriterien:\n  - name: Tests\n    befehl: exit 0\n  - befehl: make lint\n"
        )
        text = self.hinweis()
        self.assertIn("2 Kriterien", text)
        self.assertIn("Tests, make lint", text)
        self.assertLess(len(text), 400)  # der Hinweis soll billig bleiben

    def test_kaputte_abnahme_stoert_den_start_nicht(self):
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        self.schreibe(".polier/abnahme.yaml", "kriterien:\n  kaputt\n")
        self.assertIn("Bauplan", self.hinweis())


if __name__ == "__main__":
    unittest.main()
