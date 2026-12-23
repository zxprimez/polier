"""Sends every case from tests/faelle_*.jsonl through the command guard and compares the verdict.

A case is one line of JSON:
  befehl     the command Claude wants to run
  urteil     deny, ask or allow
  tool       optional, Bash (default) or PowerShell
  dateien    optional, {path: content}, created in the working folder beforehand
  git        optional: init (git init only), gestaged (git add -A) or committet (add + commit)
  aenderungen optional, {path: content}, written after the git step
  szene      optional: "repo" or "sauber", see baue_szene()

Placeholders like <<AWS>> only become real-looking keys here, so that none are stored in the repo.
<<ENC:text>> becomes text as a PowerShell EncodedCommand.
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testumgebung  # noqa: E402, F401  the tests run without outside settings and in German

WURZEL = Path(__file__).resolve().parent.parent
HOOKS = WURZEL / "hooks"
sys.path.insert(0, str(HOOKS))

import bauaufsicht  # noqa: E402
import schranke_loeschen  # noqa: E402

# The test folders themselves live in the temp folder. Without this, every deletion there would be allowed.
schranke_loeschen.TEMP_WURZELN = []

MINDESTENS = 100
PLATZHALTER = {
    "<<OPENAI>>": "sk-" + "proj-" + "a1B2c3D4" * 4,
    "<<ANTHROPIC>>": "sk-" + "ant-api03-" + "Zq8" * 10,
    "<<AWS>>": "AKIA" + "QWERTZUIOP" + "ASDF12",
    "<<PRIVATE>>": "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----",
    "<<GITHUB>>": "ghp" + "_" + "A1b2C3d4E5" * 4,
    "<<GITHUBPAT>>": "github" + "_pat_" + "11ABCDEFG0" * 3,
    "<<GITLAB>>": "glpat" + "-" + "x7Yz" * 6,
    "<<SLACK>>": "xoxb" + "-" + "1234567890-abcdefghij",
    "<<GOOGLE>>": "AIza" + "Sy" + "B" * 33,
    "<<STRIPE>>": "sk" + "_live_" + "4eC39HqLyjWD" * 2,
    "<<NPM>>": "npm" + "_" + "a1b2c3" * 6,
}


def ersetze(text):
    for alt, neu in PLATZHALTER.items():
        text = text.replace(alt, neu)
    return re.sub(
        r"<<ENC:(.*?)>>", lambda m: base64.b64encode(m.group(1).encode("utf-16-le")).decode("ascii"), text, flags=re.S
    )


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def schreibe(ordner, dateien):
    for name, inhalt in (dateien or {}).items():
        pfad = Path(ordner) / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(ersetze(inhalt), encoding="utf-8", newline="\n")


def git_init(ordner):
    git(ordner, "init", "-q", "-b", "main")
    git(ordner, "config", "user.email", "max.mustermann@example.com")
    git(ordner, "config", "user.name", "Max Mustermann")


def baue_szene(name, ordner):
    """A small project with everything the deletion gate has to tell apart.

    sauber: src/ and scripts/ committed, build/, node_modules/, .env and .data/ ignored, nothing else open.
            Branch "fertig" is already merged into main, branch "offen" has a commit of its own.
    repo:   like sauber, plus unsaved work: geaendert.txt modified, notizen/ new and not committed.
    """
    git_init(ordner)
    schreibe(
        ordner,
        {
            ".gitignore": "build/\nnode_modules/\n.env\n.data/\n*.pyc\n",
            "src/app.py": "print('hallo')\n",
            "geaendert.txt": "alt\n",
            "scripts/clean.sh": "rm -rf notizen\n",
        },
    )
    git(ordner, "add", "-A")
    git(ordner, "commit", "-q", "-m", "Basis")
    git(ordner, "branch", "fertig")
    git(ordner, "checkout", "-q", "-b", "offen")
    schreibe(ordner, {"offen.txt": "nur hier\n"})
    git(ordner, "add", "-A")
    git(ordner, "commit", "-q", "-m", "Offene Arbeit")
    git(ordner, "checkout", "-q", "main")
    schreibe(
        ordner,
        {"build/out.js": "x\n", "node_modules/x/index.js": "x\n", ".env": "A=1\n", ".data/pg/db.bin": "x\n"},
    )
    if name == "repo":
        schreibe(ordner, {"geaendert.txt": "neu\n", "notizen/idee.md": "Idee\n"})


def baue_ordner(fall, ordner, szenen):
    if fall.get("szene"):
        shutil.copytree(szenen[fall["szene"]], ordner, dirs_exist_ok=True)
    if fall.get("git"):
        git_init(ordner)
    schreibe(ordner, fall.get("dateien"))
    if fall.get("git") in ("gestaged", "committet"):
        git(ordner, "add", "-A")
    if fall.get("git") == "committet":
        git(ordner, "commit", "-q", "-m", "Basis")
    schreibe(ordner, fall.get("aenderungen"))


def urteil(fall, ordner):
    daten = {
        "tool_name": fall.get("tool", "Bash"),
        "tool_input": {"command": ersetze(fall["befehl"])},
        "cwd": ordner,
    }
    befund = bauaufsicht.entscheide(daten)
    return (befund["urteil"], befund["schranke"], befund["grund"]) if befund else ("allow", "", "")


class Fallsammlungen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The scenes are built once. The command guard only reads, so all cases without files of their own
        # share the same folder; that saves around 400 git calls per test run.
        cls._szenen = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._szenen.cleanup)
        cls.szenen = {}
        for name in ("repo", "sauber"):
            cls.szenen[name] = os.path.join(cls._szenen.name, name)
            os.mkdir(cls.szenen[name])
            baue_szene(name, cls.szenen[name])

    def pruefe_sammlung(self, name):
        datei = WURZEL / "tests" / f"faelle_{name}.jsonl"
        faelle = [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines() if z.strip()]
        self.assertGreaterEqual(len(faelle), MINDESTENS)
        for nummer, fall in enumerate(faelle, 1):
            with self.subTest(sammlung=name, nummer=nummer, befehl=fall["befehl"]):
                if fall.get("szene") and not any(fall.get(k) for k in ("dateien", "git", "aenderungen")):
                    ergebnis, schranke, grund = urteil(fall, self.szenen[fall["szene"]])
                else:
                    with tempfile.TemporaryDirectory() as ordner:
                        baue_ordner(fall, ordner, self.szenen)
                        ergebnis, schranke, grund = urteil(fall, ordner)
                self.assertEqual(ergebnis, fall["urteil"], f"{schranke}: {grund}")


def _test_fuer(name):
    return lambda self: self.pruefe_sammlung(name)


# One test per collection, so that they can run at the same time: python -m unittest test_bauaufsicht -k faelle_deploy
SAMMLUNGEN = sorted(d.stem for d in (WURZEL / "tests").glob("faelle_*.jsonl"))
assert SAMMLUNGEN, "no case collections found"
for _name in SAMMLUNGEN:
    setattr(Fallsammlungen, f"test_{_name}", _test_fuer(_name[len("faelle_") :]))


class Schreibweise(unittest.TestCase):
    """Windows and macOS also find notizen as NOTIZEN, git status does not."""

    def test_andere_gross_und_kleinschreibung_schuetzt_trotzdem(self):
        with tempfile.TemporaryDirectory() as ordner:
            baue_szene("repo", ordner)
            if not os.path.isdir(os.path.join(ordner, "NOTIZEN")):
                self.skipTest("Dateisystem unterscheidet Groß- und Kleinschreibung")
            for fall in (
                {"befehl": "rm -rf NOTIZEN"},
                {"befehl": "Remove-Item NOTIZEN -Recurse", "tool": "PowerShell"},
            ):
                with self.subTest(**fall):
                    self.assertEqual(urteil(fall, ordner)[0], "deny")
            self.assertEqual(urteil({"befehl": "rm -rf BUILD"}, ordner)[0], "allow")  # ignored stays allowed

    def test_gesicherter_zweig_darf_weg(self):
        with tempfile.TemporaryDirectory() as ordner:
            baue_szene("repo", ordner)
            fall = {"befehl": "git branch -D offen"}
            git(ordner, "branch", "zweite", "offen")
            git(ordner, "update-ref", "refs/remotes/origin/offen", "offen")
            self.assertEqual(urteil(fall, ordner)[0], "deny")  # both could go in the same line
            git(ordner, "tag", "sicherung/offen", "offen")
            self.assertEqual(urteil(fall, ordner)[0], "allow")

    def test_fremde_formen_der_eingabe_stuerzen_nicht_ab(self):
        for daten in ({"tool_name": "Bash", "tool_input": ["rm"]}, {"tool_name": "Bash", "tool_input": None}):
            self.assertIsNone(bauaufsicht.entscheide(daten))
        self.assertIsNone(bauaufsicht.entscheide({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": 7}))


class HookAufruf(unittest.TestCase):
    """The hook as its own process, the way Claude Code starts it."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)

    def starte(self, eingabe, modus=None):
        umgebung = {**os.environ, "CLAUDE_PROJECT_DIR": self.ordner.name}
        umgebung.pop("POLIER_MODUS", None)
        if modus:
            umgebung["POLIER_MODUS"] = modus
        if not isinstance(eingabe, str):
            eingabe = json.dumps({**eingabe, "cwd": self.ordner.name})
        return subprocess.run(
            [sys.executable, str(HOOKS / "bauaufsicht.py")],
            input=eingabe.encode("utf-8"),
            capture_output=True,
            env=umgebung,
            timeout=10,
        )

    def entscheidung(self, ergebnis):
        if not ergebnis.stdout.strip():
            return "allow"
        return json.loads(ergebnis.stdout)["hookSpecificOutput"]["permissionDecision"]

    def tagebuch(self):
        pfad = Path(self.ordner.name) / ".polier" / "bautagebuch.jsonl"
        return [json.loads(z) for z in pfad.read_text(encoding="utf-8").splitlines()]

    def test_unlesbare_eingabe_haelt_an(self):
        self.assertEqual(self.starte("kein json").returncode, 2)
        self.assertEqual(self.starte("[1, 2]").returncode, 2)

    def test_sperre_mit_grund_und_ausweg(self):
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "rm -rf ."}})
        self.assertEqual(ergebnis.returncode, 0)
        ausgabe = json.loads(ergebnis.stdout)["hookSpecificOutput"]
        self.assertEqual(ausgabe["permissionDecision"], "deny")
        self.assertIn("Löschen", ausgabe["permissionDecisionReason"])
        self.assertIn("Sicherer Weg", ausgabe["permissionDecisionReason"])
        self.assertTrue(ergebnis.stdout.isascii())

    def test_deploy_fragt_nach(self):
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "vercel --prod"}})
        self.assertEqual(self.entscheidung(ergebnis), "ask")

    def test_umlaute_kommen_an(self):
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "rm -rf . # Übungen"}})
        self.assertEqual(self.entscheidung(ergebnis), "deny")
        self.assertEqual(self.tagebuch()[-1]["befehl"], "rm -rf . # Übungen")

    def test_powershell_wird_geprueft(self):
        ergebnis = self.starte({"tool_name": "PowerShell", "tool_input": {"command": "Remove-Item -Recurse ."}})
        self.assertEqual(self.entscheidung(ergebnis), "deny")

    def test_andere_werkzeuge_laufen_durch(self):
        ergebnis = self.starte({"tool_name": "Edit", "tool_input": {"file_path": "a.txt"}})
        self.assertEqual(self.entscheidung(ergebnis), "allow")

    def test_schattenlauf_laesst_durch_und_protokolliert(self):
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "rm -rf ."}}, modus="schatten")
        self.assertEqual(self.entscheidung(ergebnis), "allow")
        eintrag = self.tagebuch()[-1]
        self.assertEqual((eintrag["urteil"], eintrag["modus"]), ("deny", "schatten"))

    def test_temp_ordner_darf_geloescht_werden(self):
        (Path(self.ordner.name) / "build").mkdir()
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}})
        self.assertEqual(self.entscheidung(ergebnis), "allow")

    def test_vertraute_hosts_ohne_nachfrage(self):
        eingabe = {"tool_name": "Bash", "tool_input": {"command": "ssh max@server.example.com uptime"}}
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "ask")
        os.environ["POLIER_VERTRAUTE_HOSTS"] = "server.example.com, 203.0.113.7"
        self.addCleanup(os.environ.pop, "POLIER_VERTRAUTE_HOSTS", None)
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "allow")
        eingabe["tool_input"]["command"] = "scp app.zip max@203.0.113.7:/srv/"
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "allow")
        eingabe["tool_input"]["command"] = "ssh max@anderer.example.com uptime"
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "ask")

    def test_freigegebene_befehle_ohne_nachfrage(self):
        eingabe = {"tool_name": "Bash", "tool_input": {"command": "gh release create v1.2.0 --notes-file n.md"}}
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "ask")
        os.environ["POLIER_FREIGEGEBEN"] = "gh release create, NPM publish, kubectl"
        self.addCleanup(os.environ.pop, "POLIER_FREIGEGEBEN", None)
        self.assertEqual(self.entscheidung(self.starte(eingabe)), "allow")
        for befehl, erwartet in (
            ("gh --repo max/laden release create v1.2.0", "allow"),
            ("npm publish --access public", "allow"),
            ("gh release delete v1.2.0 --yes", "ask"),  # only the named subcommand
            ("gh repo edit --visibility public", "ask"),
            ("kubectl apply -f prod.yaml", "ask"),  # a program name alone allows nothing
            ("rm -rf .", "deny"),  # applies to the deploy gate only
        ):
            eingabe["tool_input"]["command"] = befehl
            self.assertEqual(self.entscheidung(self.starte(eingabe)), erwartet, befehl)

    def test_fragen_statt_sperren(self):
        ergebnis = self.starte({"tool_name": "Bash", "tool_input": {"command": "rm -rf ."}}, modus="fragen")
        self.assertEqual(self.entscheidung(ergebnis), "ask")


if __name__ == "__main__":
    unittest.main()
