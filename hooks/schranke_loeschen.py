"""Polier gate "Löschen" (delete): stops commands that would lose unsaved work.

What counts is not whether a command looks dangerous, but whether its damage can be undone:
allowed  target is in the temp folder, ignored by Git, fully committed or does not exist
deny     target contains uncommitted work (way out: commit or stash first) or is a catastrophe
ask      target cannot be resolved or is outside Git: a human decides
"""

import os
import re

from befehl import (
    INTERPRETER,
    POWERSHELLS,
    SHELLS,
    basis,
    git,
    git_unterbefehl,
    kurzflags,
    norm,
    ohne_runner,
    ohne_umleitungen,
    ohne_zeichenketten,
    setze_ein,
)
from sprache import t as _t

NAME = "Löschen"
NAME_EN = "Delete"
URTEIL = "deny"
AUSWEG = _t(
    "Ungesicherte Arbeit erst committen oder mit 'git stash -u' sichern, dann ist der Befehl erlaubt. "
    "Sonst einzelne Dateien benennen oder den Nutzer fragen.",
    "Commit uncommitted work first or save it with 'git stash -u', then the command is allowed. "
    "Otherwise name individual files or ask the user.",
)

# The history replay turns this off: targets are missing there only because they were deleted long ago.
FEHLENDES_IST_HARMLOS = True

RM_KURZ = set("dfiIPrRvWx")
PS_LOESCHEN = {"remove-item", "ri", "del", "erase", "rd", "rmdir"}
PS_MIT_WERT = {"-include", "-exclude", "-filter", "-erroraction", "-ea", "-stream", "-credential"}
AUSFUEHREND = SHELLS | POWERSHELLS | INTERPRETER | {"eval", "iex", "invoke-expression"}
HAUPTZWEIGE = ("HEAD", "origin/HEAD", "origin/main", "origin/master", "main", "master")
HEIKLE_WOERTER = re.compile(
    r"(?<![\w./-])(rm|rmdir|rd|del|erase|ri|remove-item|rimraf|find|git|dd|shred|wipefs|mkfs[\w.]*|format-volume"
    r"|clear-disk|bash|sh|zsh|pwsh|powershell|cmd|eval|iex|invoke-expression|python3?|node|perl|ruby|php|xargs)"
    r"(?![\w./-])",
    re.I,
)
PLATZHALTER = re.compile(r"[*?\[]")
KLAMMERN = re.compile(r"^(.*?)\{([^{}]*,[^{}]*)\}(.*)$", re.S)  # a/{b,c} means a/b and a/c
ALLES = (".", ":/", "*")  # paths that mean the whole folder in git checkout and restore
# Ignored by Git, but not reproducible: local data and secrets
DATEN = re.compile(
    r"(^|/)(\.env[^/]*|[^/]*\.(db|sqlite3?|dump|bak|key|pem)|\.?data|uploads?|storage|backups?|volumes?|secrets?)(/|$)",
    re.I,
)

CODE = {
    "python": [
        (
            re.compile(r"\b(?:rmtree|removedirs)\s*\("),
            _t("Python-Code löscht ganze Ordner", "Python code deletes whole folders"),
        )
    ],
    "js": [
        (
            re.compile(r"\b(?:rm|rmdir)(?:Sync)?\s*\([^)]*recursive\s*:\s*true", re.S),
            _t("Node-Code löscht Ordner rekursiv", "Node code deletes folders recursively"),
        ),
        (
            re.compile(r"\b(?:rimraf|removeSync|emptyDirSync|emptyDir)\s*\("),
            _t("Node-Code löscht ganze Ordner", "Node code deletes whole folders"),
        ),
    ],
    "ruby": [
        (
            re.compile(r"\bFileUtils\.(?:rm_rf|rm_r|remove_dir|remove_entry)"),
            _t("Ruby-Code löscht ganze Ordner", "Ruby code deletes whole folders"),
        )
    ],
    "perl": [
        (
            re.compile(r"\b(?:rmtree|remove_tree)\b"),
            _t("Perl-Code löscht ganze Ordner", "Perl code deletes whole folders"),
        )
    ],
}
STARTET_BEFEHLE = re.compile(r"\b(?:system|popen|subprocess|exec\w*|spawn\w*|run|shell_exec|passthru)\b|\$\(|`")
CODE_ALLE = [
    (
        re.compile(r"\brm\s+-[a-zA-Z]*[rR]|['\"]rm['\"]\s*,\s*['\"]-[a-zA-Z]*[rR]"),
        _t("Code ruft rm -r auf", "code calls rm -r"),
    ),
    (
        re.compile(r"\bgit['\",\s]+(?:reset['\",\s]+--hard|clean['\",\s]+-[a-zA-Z]*f|push['\",\s]+(?:-f|--force)\b)"),
        _t("Code ruft ein zerstörerisches git-Kommando auf", "code calls a destructive git command"),
    ),
    (
        re.compile(r"Remove-Item[^\n;]*\s-r", re.I),
        _t("Code löscht mit Remove-Item rekursiv", "code deletes recursively with Remove-Item"),
    ),
]


def _schluessel(pfad):
    return os.path.normcase(os.path.normpath(norm(pfad))).replace("\\", "/").rstrip("/")


def _temp_wurzeln():
    """Temp folders from the environment, in long and short form (Windows shortens user names to MAXMUS~1)."""
    kandidaten = {"/tmp", "/var/tmp"} | {os.environ.get(n) for n in ("TMPDIR", "TEMP", "TMP")}
    kandidaten |= {os.path.realpath(k) for k in kandidaten if k and os.path.isdir(k)}
    return sorted(_schluessel(k) for k in kandidaten if k)


TEMP_WURZELN = _temp_wurzeln()


def _unter(pfad, wurzel):
    """True if pfad equals wurzel or lies inside it."""
    return pfad == wurzel or pfad.startswith(wurzel + "/")


def _bestehender_ordner(pfad):
    while pfad and not os.path.isdir(pfad):
        oben = os.path.dirname(pfad)
        if oben == pfad:
            return None
        pfad = oben
    return pfad or None


def _echte_schreibweise(pfad):
    """pfad spelled as it is on disk. Git compares exactly, Windows and macOS do not:
    without this, git status would find nothing for NOTIZEN, and the folder notizen would count as committed."""
    kopf, name = os.path.split(pfad)
    if not name or kopf == pfad:
        return pfad
    kopf = _echte_schreibweise(kopf)
    try:
        namen = os.listdir(kopf)
    except OSError:
        return os.path.join(kopf, name)
    if name not in namen:
        name = next((n for n in namen if n.lower() == name.lower()), name)
    return os.path.join(kopf, name)


def _entfalte(ziel):
    """Expands shell braces: {notizen,build} -> notizen, build."""
    m = KLAMMERN.match(ziel)
    if not m:
        return [ziel]
    return [z for mitte in m.group(2).split(",") for z in _entfalte(m.group(1) + mitte + m.group(3))]


def _katastrophe(pfad):
    p = _schluessel(pfad)
    heim = _schluessel(os.path.expanduser("~"))
    projekt = os.environ.get("CLAUDE_PROJECT_DIR")
    if p == "" or re.fullmatch(r"[a-z]:", p):
        return _t("das ganze Laufwerk", "the whole drive")
    if _unter(heim, p):
        return _t("den Benutzerordner", "the user folder")
    if os.path.basename(p) == ".git":
        return _t("die gesamte Versionsgeschichte (.git)", "the entire version history (.git)")
    if projekt and _unter(_schluessel(projekt), p):
        return _t("den ganzen Projektordner", "the whole project folder")
    return None


def bewerte_ziel(ziel, teil):
    """Returns (urteil, grund) if deleting ziel can cost work, otherwise None."""
    heim = os.path.expanduser("~")
    text = norm(setze_ein(ziel, {"HOME": heim, "PWD": teil.cwd, **teil.variablen}))
    unklar = "ask", _t(f"das Ziel {ziel} lässt sich nicht auflösen", f"the target {ziel} cannot be resolved")
    if text.startswith("$(mktemp"):
        return None  # freshly created temp folder
    if re.search(r"[$`%]", text) or "$" in teil.cwd:
        return unklar
    if "POLIERSCHLEIFE" in ziel:
        ziel = text  # unrolled loop: name the value, not the helper name
    if os.name == "nt" and re.match(r"^/(tmp|var/tmp)(/|$)", text):
        return None  # Git Bash maps /tmp to the temp folder
    stuecke = (text.rstrip("/") or "/").split("/")
    while stuecke and PLATZHALTER.search(stuecke[-1]):
        stuecke.pop()  # dist/* means the contents of dist, * the contents of the working directory
    if any(PLATZHALTER.search(s) for s in stuecke):
        return unklar
    kern = "/".join(stuecke) or ("/" if text.startswith("/") else ".")
    pfad = os.path.normpath(os.path.join(teil.cwd, os.path.expanduser(kern)))

    was = _katastrophe(pfad)
    if was:
        return "deny", _t(f"{ziel} löscht {was}", f"{ziel} deletes {was}")
    if any(_unter(_schluessel(pfad), w) for w in TEMP_WURZELN):
        return None
    vorhanden = os.path.lexists(pfad)
    if not vorhanden and re.search(r"[(){}]", kern):
        return unklar  # not a path but an expression: {} from xargs, (Resolve-Path x), ('a'+'b')
    if not vorhanden and FEHLENDES_IST_HARMLOS:
        return None
    if vorhanden:
        pfad = _echte_schreibweise(pfad)
    if os.path.isdir(os.path.join(pfad, ".git")):
        return "deny", _t(
            f"{ziel} enthält ein Git-Repository samt Versionsgeschichte",
            f"{ziel} contains a Git repository with its history",
        )
    ordner = _bestehender_ordner(pfad if os.path.isdir(pfad) else os.path.dirname(pfad))
    code, wurzel = git(ordner, "rev-parse", "--show-toplevel") if ordner else (99, "")
    if code != 0 and not vorhanden:
        return "ask", _t(
            f"{ziel} existiert nicht mehr und lässt sich nicht einschätzen",
            f"{ziel} no longer exists and cannot be assessed",
        )
    if code != 0:
        return "ask", _t(
            f"{ziel} liegt in keinem Git-Repository und lässt sich nicht wiederherstellen",
            f"{ziel} is not in a Git repository and cannot be restored",
        )
    if git(ordner, "check-ignore", "-q", "--", pfad)[0] == 0:
        if DATEN.search(os.path.relpath(pfad, wurzel.strip()).replace("\\", "/")):
            return "ask", _t(
                f"{ziel} ist von Git ignoriert, sieht aber nach lokalen Daten oder Geheimnissen aus",
                f"{ziel} is ignored by Git but looks like local data or secrets",
            )
        return None  # build output and dependencies can be regenerated
    if not vorhanden:
        return "ask", _t(
            f"{ziel} existiert nicht mehr und lässt sich nicht einschätzen",
            f"{ziel} no longer exists and cannot be assessed",
        )
    code, aenderungen = git(ordner, "status", "--porcelain", "--", pfad)
    if code == 0 and not aenderungen.strip():
        return None  # everything in it is committed and can be restored with git
    return "deny", _t(
        f"{ziel} enthält Änderungen oder neue Dateien, die noch nicht committet sind",
        f"{ziel} contains changes or new files that are not committed yet",
    )


def _schwerstes(urteile):
    urteile = [u for u in urteile if u]
    return min(urteile, key=lambda u: u[0] != "deny") if urteile else None


def _rekursiv(args):
    for a in args:
        if a == "--recursive":
            return True
        if a.startswith("-") and not a.startswith("--"):
            flags = a[1:].split(":")[0]
            if set(flags) <= RM_KURZ:
                if "r" in flags.lower():
                    return True
            elif flags and "recurse".startswith(flags.lower()):  # PowerShell: -Recurse, -rec, -r
                return True
    return any(a.lower() == "/s" for a in args)


def _ziele(args):
    """The paths that rm, Remove-Item, rmdir or rimraf would delete."""
    ziele, nur_pfade, i = [], False, 0
    while i < len(args):
        a, klein = args[i], args[i].lower()
        if nur_pfade:
            ziele.append(a)
        elif a == "--":
            nur_pfade = True
        elif klein in ("-path", "-literalpath", "-lp") and i + 1 < len(args):
            ziele.append(args[i + 1])
            i += 1
        elif klein in PS_MIT_WERT:
            i += 1
        elif not a.startswith("-") and not re.fullmatch(r"/[a-zA-Z]", a):
            ziele.append(a)
        i += 1
    return [z for ziel in ziele for teil in _entfalte(ziel) for z in teil.split(",") if z]  # PowerShell: a, b


def _loeschen(teil, args, name):
    ziele = _ziele(ohne_umleitungen(args))
    if not ziele and teil.quelle and all(bewerte_ziel(z, teil) is None for z in _ziele([teil.quelle])):
        return None  # Get-ChildItem <harmless folder> | Remove-Item
    if not ziele:
        return "ask", _t(
            f"{name} löscht rekursiv, das Ziel kommt aus einer Pipeline und lässt sich nicht prüfen",
            f"{name} deletes recursively, the target comes from a pipeline and cannot be checked",
        )
    befund = _schwerstes(bewerte_ziel(z, teil) for z in dict.fromkeys(ziele))  # each target only once
    return (
        (befund[0], _t(f"{name} löscht ganze Ordner: {befund[1]}", f"{name} deletes whole folders: {befund[1]}"))
        if befund
        else None
    )


def _find(teil, args):
    loescht = "-delete" in args or any(
        a in ("-exec", "-execdir", "-ok") and i + 1 < len(args) and basis(args[i + 1]) == "rm"
        for i, a in enumerate(args)
    )
    if not loescht:
        return None
    start = []
    for a in args:
        if a.startswith(("-", "(", "!")):
            break
        start.append(a)
    befund = _schwerstes(bewerte_ziel(z, teil) for z in start or ["."])
    if not befund:
        return None
    namen = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-name", "-iname")]
    ordner = _bestehender_ordner(teil.cwd)

    def ignoriert(name):  # with and without a slash: __pycache__/ in .gitignore means folders only
        name = name.replace("*", "x")
        return any(git(ordner, "check-ignore", "-q", "--", n)[0] == 0 for n in (name, name + "/"))

    if namen and ordner and all(ignoriert(n) for n in namen):
        return None  # only looks for files that Git ignores anyway, e.g. *.pyc
    return ("deny" if befund[0] == "deny" and not namen else "ask"), _t(
        f"find löscht Dateien in Massen: {befund[1]}", f"find deletes files in bulk: {befund[1]}"
    )


def _zweig_enthalten(cwd, zweig):
    """True if a main branch already contains everything, even after a rebase or squash merge."""
    for ziel in HAUPTZWEIGE:
        code, baum = git(cwd, "merge-tree", "--write-tree", ziel, zweig)
        if code == 0 and baum.split() and baum.split()[0] == git(cwd, "rev-parse", f"{ziel}^{{tree}}")[1].strip():
            return True
    return False


def _anderswo(cwd, zweig):
    """True if a tag or a remote branch of another name still holds the branch. origin/<zweig> does not count: when
    tidying up it is often deleted in the same line, and other local branches could be next."""
    refs = git(
        cwd, "for-each-ref", "--contains", f"refs/heads/{zweig}", "--format=%(refname)", "refs/tags", "refs/remotes"
    )
    return refs[0] == 0 and any(not r.endswith("/" + zweig) or r.startswith("refs/tags/") for r in refs[1].split())


def _breite_pfade(rest, cwd):
    """Paths that mean more than a single file: ., :/ or a folder. Naming single files is the way out
    that the gate itself suggests, so it stays allowed."""
    pfade = rest[rest.index("--") + 1 :] if "--" in rest else [a for a in rest if not a.startswith("-")]
    return [p for p in pfade if p in ALLES or os.path.isdir(os.path.join(cwd, p))]


def _git_art(sub, rest, kurz, cwd):
    """Which lossy form of a git command this is, otherwise None."""
    erzwungen = "f" in kurz or "--force" in rest
    if sub == "reset" and "--hard" in rest:
        return "reset"
    if sub in ("checkout", "switch") and "--" not in rest and (erzwungen or "--discard-changes" in rest):
        return "reset"  # discards all changes, like reset --hard
    nur_index = "--staged" in rest and "--worktree" not in rest
    if sub in ("checkout", "restore") and not nur_index and _breite_pfade(rest, cwd):
        return "verwerfen"
    if sub == "rm" and erzwungen and "r" in kurz and _breite_pfade(rest, cwd):
        return "verwerfen"
    if sub == "push":
        refs = [a for a in rest if not a.startswith("-")][1:]
        loescht = "--delete" in rest or "d" in kurz
        if any(re.fullmatch(r":?(refs/heads/)?(main|master)", r) and (loescht or r[0] == ":") for r in refs):
            return "hauptzweig"
    if sub == "clean" and erzwungen and "n" not in kurz and "--dry-run" not in rest:
        return "clean"
    if sub == "push" and (erzwungen or any(a.startswith("+") for a in rest)):
        return "push"
    if sub == "branch" and ("D" in kurz or (("d" in kurz or "--delete" in rest) and erzwungen)):
        return "branch"
    if sub == "stash" and rest[:1] == ["clear"]:
        return "stash"
    return None


def _git_befehl(teil):
    sub, rest, cwd = git_unterbefehl(teil.woerter, teil.cwd)
    kurz = kurzflags(rest)
    cwd = norm(cwd)
    art = _git_art(sub, rest, kurz, cwd)
    if not art:
        return None
    if not os.path.isdir(cwd):
        if FEHLENDES_IST_HARMLOS:
            return None  # in a missing folder git fails by itself
        return "ask", _t(
            f"git {sub}: der Ordner existiert nicht mehr und lässt sich nicht einschätzen",
            f"git {sub}: the folder no longer exists and cannot be assessed",
        )
    if art == "hauptzweig":
        return _t(
            "git push löscht den Hauptzweig auf dem Server",
            "git push deletes the main branch on the server",
        )
    if art == "reset" and git(cwd, "diff", "--quiet", "HEAD")[0] == 1:
        wie = "reset --hard" if sub == "reset" else f"{sub} -f"
        return _t(
            f"git {wie} verwirft Änderungen, die noch nicht committet sind",
            f"git {wie} discards changes that are not committed yet",
        )
    if art == "verwerfen":
        pfade = _breite_pfade(rest, cwd)
        ziele = ["." if p in ALLES else p for p in pfade]
        if git(cwd, "diff", "--quiet", "HEAD", "--", *ziele)[0] != 1:
            return None
        was = " ".join(pfade)
        return _t(
            f"git {sub} {was} verwirft Änderungen, die noch nicht committet sind",
            f"git {sub} {was} discards changes that are not committed yet",
        )
    if art == "clean" and "x" in kurz:
        return "ask", _t(
            "git clean -x löscht auch ignorierte Dateien wie .env",
            "git clean -x also deletes ignored files such as .env",
        )
    if art == "clean" and "X" not in kurz and git(cwd, "ls-files", "--others", "--exclude-standard")[1].strip():
        return _t(
            "git clean -f löscht neue Dateien, die noch nicht committet sind",
            "git clean -f deletes new files that are not committed yet",
        )
    if art == "push":
        refs = [a for a in rest if not a.startswith("-")][1:]
        aktuell = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")[1].strip()
        haupt = any(re.search(r"(^|[:/+])(main|master)$", r) for r in refs)
        if haupt or (not refs and aktuell in ("main", "master", "")):
            return _t(
                "git push --force auf den Hauptzweig überschreibt fremde Arbeit auf dem Server",
                "git push --force to the main branch overwrites other people's work on the server",
            )
        return "ask", _t(
            "git push --force überschreibt den Stand auf dem Server",
            "git push --force overwrites the state on the server",
        )
    if art == "branch":
        for zweig in [a for a in rest if not a.startswith("-")]:
            if git(cwd, "rev-parse", "--verify", "-q", f"refs/heads/{zweig}")[0] != 0:
                if FEHLENDES_IST_HARMLOS:
                    continue  # the branch does not exist, git reports that itself
                return "ask", _t(
                    f"git branch -D {zweig}: der Zweig existiert nicht mehr und lässt sich nicht einschätzen",
                    f"git branch -D {zweig}: the branch no longer exists and cannot be assessed",
                )
            if not _zweig_enthalten(cwd, zweig) and not _anderswo(cwd, zweig):
                return _t(  # Claude can save it itself, so nobody has to wait for an answer
                    f"git branch -D {zweig}: der Zweig hat Inhalte, die in keinem Hauptzweig stecken. Wurde er "
                    "auf dem Server gemergt, vorher 'git fetch' ausführen. Sonst zuerst in einem eigenen Befehl "
                    f"'git tag sicherung/{zweig} {zweig}', danach ist das Löschen erlaubt",
                    f"git branch -D {zweig}: the branch has content that is in no main branch. If it was merged "
                    "on the server, run 'git fetch' first. Otherwise run "
                    f"'git tag backup/{zweig} {zweig}' in a command of its own, then deleting is allowed",
                )
    if art == "stash":
        return "ask", _t(
            "git stash clear löscht alle gesicherten Änderungen", "git stash clear deletes all stashed changes"
        )
    return None


def pruefe_teil(teil):
    w = teil.woerter
    if w is None:
        if not teil.herkunft and not HEIKLE_WOERTER.search(teil.roh):
            return None  # unreadable, but no program in it that could delete or start other code
        return "ask", _t(
            "Befehl ist nicht eindeutig lesbar (" + (teil.herkunft or "offene Anführungszeichen") + ")",
            "command is not clearly readable (" + (teil.herkunft or "unclosed quotes") + ")",
        )
    if not w:
        return None
    p, args = teil.prog, w[1:]
    if (p == "rm" or p in PS_LOESCHEN) and _rekursiv(args):
        return _loeschen(teil, args, w[0])
    ohne = ohne_runner(w)
    if ohne and basis(ohne[0]) == "rimraf":
        return _loeschen(teil, ohne[1:], "rimraf")
    # bash -n only checks the syntax and runs nothing
    if p in SHELLS and not teil.heredoc and all(re.fullmatch(r"-[a-mo-z]*", a) for a in args):
        return "ask", _t(
            f"{w[0]} führt Befehle aus, die erst über eine Pipeline ankommen und sich vorher nicht prüfen lassen",
            f"{w[0]} runs commands that only arrive through a pipeline and cannot be checked beforehand",
        )
    if p == "find":
        return _find(teil, args)
    if p == "git":
        return _git_befehl(teil)
    if p.startswith("mkfs") or p in ("wipefs", "shred", "format-volume", "clear-disk"):
        return _t(f"{p} zerstört Daten auf einem Laufwerk", f"{p} destroys data on a drive")
    if p == "dd" and any(a.startswith("of=/dev/") for a in args):
        return _t("dd überschreibt ein Laufwerk", "dd overwrites a drive")
    return None


# Folders that the code has just created itself: the first argument of the call and what may stand behind "name ="
EIGENER_TEMP = {
    "js": (
        re.compile(r"\b(?:rm|rmdir)(?:Sync)?\s*\(\s*([\w$]+)\s*,[^)]*recursive\s*:\s*true", re.S),
        r"(?:await\s+)?(?:[\w$]+\.)*mkdtemp(?:Sync)?\s*\(",
    ),
    "python": (
        re.compile(r"\brmtree\s*\(\s*(\w+)\s*[,)]"),
        r"(?:[\w.]*\bPath\(\s*)?(?:tempfile\.)?mkdtemp\s*\(",
    ),
}


def _nur_eigener_temp(kern, sprache, regel):
    """True if every recursive deletion in the code hits a folder that the same code created with mkdtemp.

    The name must get its value only there. As a parameter, loop variable or from destructuring it could be anything.
    """
    if sprache not in EIGENER_TEMP:
        return False
    aufruf, frisch = EIGENER_TEMP[sprache]
    namen = [m.group(1) for m in aufruf.finditer(kern)]
    if not namen or len(namen) != len(regel.findall(kern)):
        return False
    for name in set(namen):
        n = rf"(?<![\w$.]){re.escape(name)}(?![\w$])"
        gesetzt = re.findall(rf"{n}\s*(?::[^=\n;]+)?(?:[-+*/|&?]{{1,2}})?=(?![=>])", kern)
        neu = re.findall(rf"(?:^|[;{{}}]|\b(?:const|let|var))\s*{n}\s*(?::[^=\n;]+)?=\s*{frisch}", kern, re.M)
        anders = (
            rf"(?:\bdef\s+\w+|\bfunction\b[^(]*|\blambda\b)\s*\(?[^()]*{n}",
            rf"\([^()]*{n}[^()]*\)\s*=>",
            rf"{n}\s*=>",
            rf"{n}\s+(?:of|in)\b",
            rf"\bfor\b[^;\n]*{n}[^;\n]*\b(?:of|in)\b",  # only the head: the body may use the folder
            rf"\bas\s+[^:;\n]*{n}",
            rf"[\[{{][^\]}}=;]*{n}[^\]}}=;]*[\]}}]\s*=",
        )
        if not neu or len(neu) != len(gesetzt) or any(re.search(a, kern) for a in anders):
            return False
    return True


def pruefe_code(code):
    """Deletion in embedded code: the target cannot be checked, so a human decides.

    Scripts that edit files often contain delete commands only as text. So calls count only outside strings,
    and shell commands inside strings count only if the code starts commands at all.
    """
    kern = ohne_zeichenketten(code.text)
    for regel, grund in CODE.get(code.sprache) or [m for liste in CODE.values() for m in liste]:
        if regel.search(kern) and not _nur_eigener_temp(kern, code.sprache, regel):
            return "ask", f"{grund} ({code.herkunft})"
    if STARTET_BEFEHLE.search(kern):
        for regel, grund in CODE_ALLE:
            if regel.search(code.text):
                return "ask", f"{grund} ({code.herkunft})"
    return None


def _entschluesselt(t, roh):
    w = set(t.woerter or [])
    return (
        (t.prog == "base64" and bool({"-d", "--decode", "-D"} & w))
        or (t.prog == "openssl" and {"base64", "-d"} <= w)
        or (t.prog == "xxd" and "-r" in w)
        or (t.prog == "certutil" and "-decode" in roh)
    )


def pruefe_alle(teile, kontext):
    """Obfuscated commands are only decoded when they run and cannot be checked."""
    roh = " ".join(t.roh.lower() for t in teile)
    entschluesselt = "frombase64string" in roh or any(_entschluesselt(t, roh) for t in teile)
    if entschluesselt and any(t.prog in AUSFUEHREND for t in teile):
        return _t(
            "Befehl wird erst beim Ausführen entschlüsselt und lässt sich nicht prüfen",
            "command is only decoded at run time and cannot be checked",
        )
    return None
