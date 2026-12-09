"""Prüft den Stand aus Notizen: Auswahl, Auszug, Grenzen und die Weitergabe beim Sitzungsstart."""

import os
import shutil
import sys
import time
import unittest
from unittest import mock

from test_schreibschutz import HOOKS, Projekt, hook

sys.path.insert(0, str(HOOKS))

import sitzungsstart  # noqa: E402
import stand  # noqa: E402

NOTIZ = """# Laden

## Stand
- Kasse läuft, Belege fehlen noch.

### Einzelheiten
Der Bondrucker ist bestellt.

## Nächste Schritte
- [x] Kasse anbinden
- [ ] Belege drucken
- [ ] Tagesabschluss

## Ideen
- [ ] Kundenkarte
- Gutscheine
"""


class Auszug(unittest.TestCase):
    def test_nimmt_stand_abschnitte_und_offene_kaestchen(self):
        punkte, zeilen = stand.auszug(NOTIZ)
        self.assertEqual(
            zeilen,
            [
                "## Stand",
                "- Kasse läuft, Belege fehlen noch.",
                "### Einzelheiten",
                "Der Bondrucker ist bestellt.",
                "## Nächste Schritte",
                "- [ ] Belege drucken",
                "- [ ] Tagesabschluss",
                "- [ ] Kundenkarte",
            ],
        )
        self.assertEqual(punkte, 3 + 3 + 3)

    def test_stichwort_muss_die_ueberschrift_eroeffnen(self):
        for kopf in ("## Stand", "## 1. Offene Punkte", "## Aktueller Stand", "### Next steps", "## TODO"):
            with self.subTest(kopf=kopf):
                self.assertEqual(stand.auszug(f"{kopf}\nText\n")[1], [kopf, "Text"])
        for kopf in ("## Glossar (Stand 22.11.2026)", "## Understanding the API", "## Standardwerte", "## Open Source"):
            with self.subTest(kopf=kopf):
                self.assertEqual(stand.auszug(f"{kopf}\nText\n"), (0, []))

    def test_status_zaehlt_nur_in_notizen(self):
        self.assertEqual(stand.auszug("## Status\n- draft: neu\n", notiz=False), (0, []))
        self.assertEqual(stand.auszug("## Status\n- Phase 2 läuft\n", notiz=True)[1], ["## Status", "- Phase 2 läuft"])

    def test_abschnitt_ist_begrenzt(self):
        zeilen = stand.auszug("## Stand\n" + "".join(f"- Punkt {n}\n" for n in range(30)))[1]
        self.assertEqual(len(zeilen), 1 + stand.JE_ABSCHNITT)


class Stand(Projekt):
    def alt(self, pfad, tage):
        wann = time.time() - tage * 86400
        os.utime(self.projekt / pfad, (wann, wann))

    def test_ohne_notizen_kein_stand(self):
        self.schreibe("README.md", "# Laden\n\nEin Kassensystem.\n")
        self.assertIsNone(stand.stand(str(self.projekt)))

    def test_waehlt_notizen_und_laesst_agents_und_grundriss_aus(self):
        self.schreibe("docs/NOTIZEN.md", NOTIZ)
        self.schreibe("AGENTS.md", "## Stand\n- steht schon im Kontext\n")
        self.schreibe(".polier/grundriss.md", "## Offene Fragen\n- keine\n")
        text = stand.stand(str(self.projekt))
        self.assertIn("docs/NOTIZEN.md (geändert heute):\n## Stand\n- Kasse läuft", text)
        self.assertNotIn("steht schon im Kontext", text)
        self.assertNotIn("Offene Fragen", text)

    def test_frische_notiz_zuerst_und_ueberholte_wird_benannt(self):
        self.schreibe("docs/ALT.md", "## Stand\n- alter Stand\n")
        self.schreibe("docs/NEU.md", "## Stand\n- neuer Stand\n")
        self.commit()  # ab jetzt weiß Git, wann zuletzt gearbeitet wurde
        self.alt("docs/ALT.md", 20)
        text = stand.stand(str(self.projekt))
        self.assertLess(text.index("neuer Stand"), text.index("alter Stand"))
        self.assertIn("docs/ALT.md (geändert vor 20 Tagen, danach wurde am Projekt weitergearbeitet)", text)
        self.assertIn("docs/NEU.md (geändert heute)", text)

    def test_notiz_einen_monat_hinter_der_arbeit_faellt_weg(self):
        self.schreibe("docs/ALT.md", "## Stand\n- alter Stand\n")
        self.commit()
        self.alt("docs/ALT.md", 40)
        self.assertIsNone(stand.stand(str(self.projekt)))

    def test_arbeit_in_repos_unter_dem_projektordner_zaehlt(self):
        self.schreibe("notizen/UEBERGABE.md", "## Stand\n- alter Stand\n")
        self.alt("notizen/UEBERGABE.md", 40)
        shutil.rmtree(self.projekt / ".git")  # der Projektordner selbst ist kein Repo, app/ darunter schon
        self.schreibe("app/.git/logs/HEAD")
        self.alt("app/.git/logs/HEAD", 40)
        self.assertIn("alter Stand", stand.stand(str(self.projekt)))  # seit der Notiz ist nichts passiert
        self.schreibe("app/.git/worktrees/eins/logs/HEAD")  # gearbeitet wird in einem Worktree
        self.assertIsNone(stand.stand(str(self.projekt)))

    def test_eigene_pfade_auch_ausserhalb_des_projekts(self):
        with self.subTest("Datei außerhalb"):
            aussen = self.projekt.parent / f"{self.projekt.name}-vault.md"
            aussen.write_text("## Nächste Schritte\n- [ ] Namen prüfen\n", encoding="utf-8")
            self.addCleanup(aussen.unlink)
            self.schreibe(".polier/notizen.txt", f"# Projektnotiz\n{aussen}\nfehlt.md\n")
            text = stand.stand(str(self.projekt))
            self.assertIn("- [ ] Namen prüfen", text)
            self.assertIn(str(aussen), text)

    def test_bleibt_unter_der_grenze(self):
        for n in range(6):
            self.schreibe(f"docs/TODO-{n}.md", "## Stand\n" + "".join(f"- {'sehr lang ' * 30}{m}\n" for m in range(20)))
        text = stand.stand(str(self.projekt))
        self.assertLessEqual(len(text), stand.GRENZE)
        self.assertEqual(text.count("(geändert heute)"), 3)

    def test_letzte_rote_abnahme_kommt_mit(self):
        self.schreibe(".polier/bautagebuch.jsonl", '{"abnahme": "rot", "rot": ["Tests", "Lint"]}\n')
        self.assertIn("Letzte Abnahme rot: Tests, Lint.", stand.stand(str(self.projekt)))


class Sitzungsstart(Projekt):
    eingabe = {"hook_event_name": "SessionStart", "source": "compact"}

    def test_stand_kommt_auch_ohne_bauplan_und_nach_dem_hinweis(self):
        self.assertIsNone(hook("sitzungsstart.py", self.eingabe, self.projekt))
        self.schreibe("NOTES.md", NOTIZ)
        text = hook("sitzungsstart.py", self.eingabe, self.projekt)["additionalContext"]
        self.assertTrue(text.startswith("Stand laut Notizen"))
        self.schreibe(".polier/grundriss.md", "# Grundriss\n")
        text = hook("sitzungsstart.py", self.eingabe, self.projekt)["additionalContext"]
        self.assertTrue(text.startswith("Hinweis von Polier"))
        self.assertIn("- [ ] Belege drucken", text)

    def test_abschaltbar(self):
        self.schreibe("NOTES.md", NOTIZ)
        with mock.patch.dict(os.environ, {"POLIER_STAND": "aus"}):
            self.assertIsNone(sitzungsstart.hinweis(str(self.projekt)))
        self.assertIn("Belege drucken", sitzungsstart.hinweis(str(self.projekt)))


if __name__ == "__main__":
    unittest.main()
