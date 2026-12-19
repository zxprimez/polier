"""Polier gate "Umgehung" (bypass): asks before the checks of a commit or push are skipped.

When a project hook fails (tests, lint, formatting), the fastest way to a green commit is to skip it. The error
is then committed and only noticed later. So the gate asks on --no-verify, on switches like HUSKY=0 or SKIP=…
before a Git command, and on a core.hooksPath that points nowhere (git config) or is redirected for one call to
a folder that does not exist (git -c).

In the author's own history (76,844 commands from 53 days) it would never have asked: no bypass occurred there.
"""

import os
import re
import shlex

from befehl import PRAEFIXE, basis, git_unterbefehl
from sprache import t as _t

NAME = "Umgehung"
NAME_EN = "Bypass"
URTEIL = "ask"
AUSWEG = _t(
    "Die Meldung der Prüfung lesen und die Ursache beheben. Überspringen nur, wenn der Nutzer es ausdrücklich "
    "freigibt.",
    "Read what the check reports and fix the cause. Skip it only if the user explicitly approves.",
)

MIT_HOOKS = {"commit", "push", "merge", "pull", "rebase", "am"}  # subcommands that trigger hooks
# Environment variables that turn off hook tools (husky, lefthook) or skip single checks (pre-commit)
SCHALTER = {"HUSKY": ("0",), "HUSKY_SKIP_HOOKS": ("1", "true"), "LEFTHOOK": ("0", "false"), "SKIP": None}
KEIN_ORDNER = {"", "/dev/null", "nul", "/dev/zero"}
# Options whose value is the next word: a value like -m "--no-verify" is a message, not an option
MIT_WERT = {"--message", "--file", "--author", "--date", "--template", "--reuse-message", "--reedit-message"}
MIT_WERT |= {"--fixup", "--squash", "--cleanup", "--trailer", "--strategy", "--strategy-option", "--onto", "--exec"}
MIT_WERT |= {"--repo", "--push-option", "--receive-pack"}
KURZ_MIT_WERT = {"commit": "mFCct"}  # per subcommand; all others: msXxo
ZUWEISUNG = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.S)
PS_UMGEBUNG = re.compile(r"^\$env:(\w+)(?:=(.*))?$", re.I | re.S)
DAUERHAFT = {"export", "set", "declare", "typeset"}


def _optionen(sub, args):
    """The options of a Git call, bundled short ones split up, without the values of other options."""
    kurz_mit_wert, wert = KURZ_MIT_WERT.get(sub, "msXxo"), False
    for a in args:
        if wert:
            wert = False
        elif a == "--":
            return
        elif a in MIT_WERT:
            wert = True
        elif a.startswith("--"):
            yield a.split("=", 1)[0]
        elif a.startswith("-"):
            for i, c in enumerate(a[1:], 2):
                if c in kurz_mit_wert:  # the value starts here, in the same or the next word
                    wert = i == len(a)
                    break
                yield "-" + c


def _hookspfad(w):
    """The value from git -c core.hooksPath=X …, otherwise None."""
    for i, a in enumerate(w[1:-1], 1):
        if a == "-c" and w[i + 1].lower().startswith("core.hookspath="):
            return w[i + 1].split("=", 1)[1]
    return None


def _vorangestellt(roh):
    """Assignments right before the command (HUSKY=0 git commit, env HUSKY=0 git commit), not those in its text."""
    try:
        w = shlex.split(roh, posix=True)
    except ValueError:
        return {}
    gefunden = {}
    for wort in w:
        m = ZUWEISUNG.match(wort)
        if m:
            gefunden[m.group(1)] = m.group(2)
        elif basis(wort) not in PRAEFIXE and not wort.startswith("-"):
            break
    return gefunden


def _dauerhaft(w):
    """Assignments that apply to the commands that follow: export X=1, $env:X=1, $env:X = "1"."""
    if basis(w[0]) in DAUERHAFT:
        return {m.group(1): m.group(2) for m in map(ZUWEISUNG.match, w[1:]) if m}
    m = PS_UMGEBUNG.match(w[0])
    if m and m.group(2) is not None:
        return {m.group(1).upper(): m.group(2)}
    if m and len(w) > 2 and w[1] == "=":
        return {m.group(1).upper(): w[2]}
    return {}


def _pruefe_git(teil, w, umgebung):
    sub, args, cwd = git_unterbefehl(w, teil.cwd)
    leer = _t(
        "core.hooksPath zeigt danach ins Leere, die Hooks des Projekts laufen nicht mehr",
        "core.hooksPath then points nowhere and the project's hooks no longer run",
    )
    if sub == "config":
        frei = [a for a in args if not a.startswith("-")]
        setzt = len(frei) == 2 and frei[0].lower() == "core.hookspath" and not {"--get", "--unset"} & set(args)
        return leer if setzt and frei[1].lower() in KEIN_ORDNER else None
    if sub not in MIT_HOOKS:
        return None
    pfad, optionen = _hookspfad(w), set(_optionen(sub, args))
    # redirected for one call: only fine if there really is a hook folder there
    if pfad is not None and (pfad.lower() in KEIN_ORDNER or not os.path.isdir(os.path.join(cwd, pfad))):
        womit = "-c core.hooksPath"
    elif "--no-verify" in optionen or (sub in ("commit", "am") and "-n" in optionen):
        womit = "--no-verify"
    else:
        aus = [n for n, werte in SCHALTER.items() if n in umgebung and (werte is None or umgebung[n].lower() in werte)]
        if not aus:
            return None
        womit = f"{aus[0]}={umgebung[aus[0]]}"
    return _t(
        f"git {sub} überspringt mit {womit} die Prüfungen des Projekts. Schlagen sie fehl, steckt dahinter meist "
        "ein echter Fehler",
        f"git {sub} skips the project's checks with {womit}. When they fail, there is usually a real defect behind it",
    )


def pruefe_alle(teile, kontext):
    gesetzt = {}
    for teil in teile:
        w = teil.woerter or []
        if not w:
            continue
        gesetzt.update(_dauerhaft(w))
        if basis(w[0]) == "git":
            grund = _pruefe_git(teil, w, {**gesetzt, **_vorangestellt(teil.roh)})
            if grund:
                return grund
    return None
