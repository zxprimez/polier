"""Tests the design decisions: recording them, sharing them between worktrees and passing them on."""

import subprocess
import sys
import unittest

from test_schreibschutz import HOOKS, Projekt, hook

sys.path.insert(0, str(HOOKS))

import entscheidungen  # noqa: E402

SKRIPT = HOOKS.parent / "skills" / "varianten" / "entscheidung.py"


class Entscheidungen(Projekt):
    def halte_fest(self, *args, projekt=None):
        r = subprocess.run(
            [sys.executable, str(SKRIPT), str(projekt or self.projekt), *args], capture_output=True, timeout=20
        )
        return r.returncode, r.stdout.decode("utf-8")

    def test_wahl_erreicht_sitzung_und_subagent(self):
        self.halte_fest(
            "--thema", "Verlauf", "--wahl", "Tagesstreifen", "--gegen", "Tabelle, Raster", "--grund", "ruhig"
        )
        for ereignis in ("SessionStart", "SubagentStart"):
            with self.subTest(ereignis):
                text = hook("sitzungsstart.py", {"hook_event_name": ereignis}, self.projekt)["additionalContext"]
                self.assertIn("Verlauf: **Tagesstreifen** statt Tabelle, Raster. Grund: ruhig", text)

    def test_worktrees_teilen_sich_die_datei(self):
        self.schreibe("a.txt")
        self.commit()
        baum = self.projekt / "baum"
        subprocess.run(["git", "worktree", "add", "-q", str(baum)], cwd=self.projekt, check=True, capture_output=True)
        self.halte_fest("--thema", "Suche", "--wahl", "Liste", projekt=baum)
        self.assertTrue((self.projekt / ".polier" / "entscheidungen.md").is_file())
        self.assertFalse((baum / ".polier").exists())
        self.assertIn("Suche: **Liste**", entscheidungen.entscheidungen(str(baum)))

    def test_regeln_zuerst_neueste_zuerst_und_begrenzt(self):
        self.halte_fest("--regel", "Listen nie als Karten")
        for n in range(30):
            self.halte_fest("--thema", f"Ansicht {n}", "--wahl", "x" * 40)
        zeilen = entscheidungen.entscheidungen(str(self.projekt)).splitlines()
        self.assertEqual(zeilen[1], "- Regel: Listen nie als Karten")
        self.assertIn("Ansicht 29", zeilen[2])
        self.assertLessEqual(len("\n".join(zeilen)), entscheidungen.GRENZE)

    def test_vorschlag_erst_nach_drei_wahlen_ohne_neue_regel(self):
        aus = [self.halte_fest("--thema", str(n), "--wahl", "A")[1] for n in range(3)]
        self.assertEqual(["Muster" in a for a in aus], [False, False, True])
        self.assertNotIn("Muster", self.halte_fest("--regel", "R")[1])
        self.assertNotIn("Muster", self.halte_fest("--thema", "4", "--wahl", "A")[1])

    def test_ohne_wahl_oder_datei(self):
        self.assertEqual(self.halte_fest("--thema", "x")[0], 2)
        self.assertIsNone(entscheidungen.entscheidungen(str(self.projekt)))

    def test_tagebuch_erscheint_nicht_in_git_status(self):
        befehl = {"tool_name": "Bash", "tool_input": {"command": "git push --force origin main"}}
        hook("bauaufsicht.py", befehl, self.projekt)
        self.assertTrue((self.projekt / ".polier" / "bautagebuch.jsonl").is_file())
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.projekt, capture_output=True, text=True)
        self.assertNotIn(".polier", status.stdout)


if __name__ == "__main__":
    unittest.main()
