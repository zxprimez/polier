"""Splits shell and PowerShell commands into parts that the gates can check.

Yields every simple command separately, also from $(...), bash -c, pwsh -Command, eval,
script files and heredocs, plus embedded code (python -c, node -e, code files).
Python standard library only.
"""

from __future__ import annotations

import os
import re
import shlex

from sprache import t as _t

MAX_TIEFE = 4
MAX_DATEI = 512 * 1024

SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
POWERSHELLS = {"pwsh", "powershell"}
INTERPRETER = {"python", "python3", "py", "node", "deno", "bun", "perl", "ruby", "php"}
CODE_FLAGS = {"-c", "-e", "-E", "-r", "--eval"}
CODE_ENDUNGEN = (".py", ".js", ".mjs", ".cjs", ".ts", ".pl", ".rb", ".php")
SKRIPT_ENDUNGEN = (".sh", ".bash", ".zsh", ".ps1")
VERZEICHNISWECHSEL = {"cd", "pushd", "chdir", "set-location", "sl"}

# Prefixes that only start another command, with the options that take a value
PRAEFIXE = {
    "sudo": {"-u", "-g", "-U", "-C", "-h", "-p", "-r", "-t"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "--unset", "--chdir"},
    "nice": {"-n"},
    "ionice": {"-c", "-n", "-p"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "xargs": {"-I", "-L", "-n", "-P", "-d", "-E", "-a", "-s"},
    "stdbuf": {"-i", "-o", "-e"},
    "nohup": set(),
    "time": set(),
    "command": set(),
    "exec": set(),
    "builtin": set(),
    "caffeinate": set(),
    "wsl": {"-d", "--distribution", "-u", "--user", "--cd"},
}
# Words and brackets in the shell that are followed by the actual command: if x; then rm …; fi
VORWOERTER = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "("}

HERE_STRING = re.compile(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n[ \t]*\1@", re.S)  # PowerShell: @' ... '@
VARIABLE = re.compile(r"(?:^|[\s;&|(])\$?(?:env:)?([A-Za-z_]\w*)\s*=\s*(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|)]+)")
SPRACHEN = {"python": "python", "python3": "python", "py": "python", "node": "js", "deno": "js", "bun": "js"}
SPRACHEN.update({"perl": "perl", "ruby": "ruby", "php": "php", ".py": "python", ".js": "js", ".mjs": "js"})
SPRACHEN.update({".cjs": "js", ".ts": "js", ".pl": "perl", ".rb": "ruby", ".php": "php"})
HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
# the text of a heredoc including its closing line: what looks like D=1 in there is not an assignment of this line
HEREDOC_TEXT = re.compile(r"(<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\2[^\n]*\n).*?\n[ \t]*\3[ \t]*(?=\n|$)", re.S)


# PowerShell only: ls x | xargs rm passes bare names, they would mean the working folder
AUFLISTUNG = {"get-childitem", "gci"}
FILTER = {"where-object", "where", "?", "sort-object", "sort"}  # pass the paths on unchanged


class Teil:
    """A simple command. woerter is None if it cannot be read unambiguously."""

    __slots__ = ("roh", "woerter", "prog", "cwd", "heredoc", "herkunft", "variablen", "quelle")

    def __init__(self, roh, woerter, prog, cwd, heredoc="", herkunft="", variablen=None):
        self.roh, self.woerter, self.prog, self.cwd = roh, woerter, prog, cwd
        self.heredoc, self.herkunft = heredoc, herkunft
        self.variablen = {} if variablen is None else variablen
        self.quelle = None  # the folder whose listing arrives through the pipe: Get-ChildItem x | Remove-Item


class Code:
    """Embedded program code, e.g. from python -c or a .py file."""

    __slots__ = ("text", "herkunft", "sprache")

    def __init__(self, text, herkunft, sprache=""):
        self.text, self.herkunft, self.sprache = text, herkunft, sprache


def git(ordner, *args, timeout=5):
    """Runs git and returns (exit code, output); 99 if git does not run."""
    import subprocess  # only here: otherwise the import costs time at every hook start

    try:
        r = subprocess.run(["git", *args], cwd=ordner, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 99, ""
    return r.returncode, r.stdout.decode("utf-8", "replace")


def norm(pfad):
    """Turns Git Bash paths (/c/x) and prefixed long paths into a form that os.path understands."""
    pfad = pfad.strip()
    if os.name == "nt":
        pfad = pfad.replace("\\", "/")
        pfad = re.sub(r"^//?\?/", "", pfad)  # \\?\C:\x; in cmd //c '…' only \?\ is left after unquoting
        m = re.match(r"^/([a-zA-Z])(/.*)?$", pfad)
        if m:
            pfad = f"{m.group(1)}:{m.group(2) or '/'}"
    return pfad


_WERT = r"'[^'\n]*'|\"[^\"$`\\\n]*\""
# shortcut: body without inner loop, heredoc and (for foreach) brackets; anything else stays as it is and asks
FOR = re.compile(
    rf"\bfor\s+(\w+)\s+in((?:[ \t]+(?:{_WERT}|[^\s'\"$`*?\[\]{{}}()\\;|&<>]+))+)[ \t]*[;\n]\s*do\s"
    r"((?:(?!\b(?:for|while|until)\s|<<).)*?)[;\n]\s*done\b",
    re.S,
)
_WERT_PS = r"'[^'\n]*'|\"[^\"$`\n]*\""  # PowerShell does not use the backslash as an escape character
FOREACH = re.compile(
    rf"\bforeach\s*\(\s*\$(\w+)\s+in\s+@?\(?((?:\s*(?:{_WERT_PS})\s*,?)+)\)?\s*\)\s*"
    r"\{((?:[^{}]|\{[^{}]*\})*)\}",  # one block inside is fine: if (Test-Path $p) { … }
    re.I,
)
MAX_DURCHLAEUFE = 20


def entrolle(befehl, variablen):
    """Writes out loops over a fixed list: the body once per value, the loop variable as a variable of its own.

    This makes for p in 'a' 'b'; do rm -rf "$p"; done as checkable as two separate commands.
    """

    def ersatz(m):
        name, rumpf = m.group(1), m.group(3)
        werte = re.findall(_WERT_PS if m.re is FOREACH else rf"{_WERT}|[^\s'\"]+", m.group(2))
        if len(werte) > MAX_DURCHLAEUFE or len(werte) * len(rumpf) > MAX_DATEI:
            return m.group(0)
        if m.re is FOREACH and re.search(rf"\${name}[.\[]", rumpf):
            return m.group(0)  # $p.Name is a property, not text
        runden = []
        for wert in werte:
            neu = f"POLIERSCHLEIFE{len(variablen)}"
            variablen[neu] = wert[1:-1] if wert[0] in "'\"" else wert
            runden.append(re.sub(rf"(\$\{{?){name}\b", lambda t, neu=neu: t.group(1) + neu, rumpf))
        return "; ".join(runden)

    for _ in range(MAX_TIEFE):  # inner loops first
        neu = FOREACH.sub(ersatz, FOR.sub(ersatz, befehl))
        if neu == befehl:
            break
        befehl = neu
    return befehl


def sammle_variablen(befehl):
    """Assignments like S="/tmp/x" or $t = "C:/x" from the command line, so that rm -rf "$S" can be checked."""
    gefunden = {}
    for m in VARIABLE.finditer(HEREDOC_TEXT.sub(r"\1", befehl)):
        name, wert = m.group(1), m.group(2).strip("\"'")
        # assigned twice with different values: which one applies where cannot be seen here
        gefunden[name] = wert if gefunden.get(name, wert) == wert else None
    return {name: wert for name, wert in gefunden.items() if wert is not None}


def setze_ein(text, variablen):
    """Replaces $NAME, ${NAME} and $env:NAME where known. Unknown ones stay as they are."""

    def ersatz(m):
        name = m.group(1) or m.group(2) or m.group(3)
        return variablen.get(name) or os.environ.get(name) or os.environ.get(name.upper()) or m.group(0)

    for _ in range(3):
        neu = re.sub(r"\$\{(\w+)\}|\$env:(\w+)|\$(\w+)", ersatz, text)
        if neu == text:
            break
        text = neu
    return text


def powershell_text(text):
    """PowerShell source in a form the splitter reads: the backtick escapes there, the backslash does not."""
    return re.sub(r"`(\r?\n|.)?", lambda m: {'"': "", "\n": " ", "\r\n": " "}.get(m[1], m[1] or ""), text).replace(
        "\\", "/"
    )


def versioniert_und_unveraendert(pfad):
    """True if the file is in Git and has not been touched since the last commit."""
    ordner, name = os.path.dirname(pfad) or ".", os.path.basename(pfad)
    return all(
        git(ordner, *befehl)[0] == 0
        for befehl in (["ls-files", "--error-unmatch", "--", name], ["diff", "--quiet", "HEAD", "--", name])
    )


ZEICHENKETTE = re.compile(
    r"'{3}.*?'{3}|\"{3}.*?\"{3}|`(?:\\.|[^`\\])*`|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", re.S
)


def ohne_zeichenketten(code):
    """Code without the contents of its strings: what remains is executed and not just moved around as text."""
    return ZEICHENKETTE.sub("''", code)


def umleitung(wort):
    """<<EOF, >file, 2>&1, *>file (PowerShell) and the like are not arguments."""
    return bool(re.match(r"^[\d*]*[<>]", wort))


def ohne_umleitungen(args):
    """Removes redirections like 2>/dev/null and > file together with their target."""
    rest, ueberspringen = [], False
    for a in args:
        if ueberspringen:
            ueberspringen = False
        elif umleitung(a):
            ueberspringen = bool(re.fullmatch(r"[\d*]*[<>]+", a))
        else:
            rest.append(a)
    return rest


def trockenlauf(args):
    """True for --dry-run. --dry-run=false or --dry-run=none (kubectl) is not a dry run."""
    for a in args:
        name, _, wert = a.lower().partition("=")
        if name in ("--dry-run", "--dryrun") and wert not in ("false", "0", "no", "off", "none"):
            return True
    return False


def basis(wort):
    """Program name without path and .exe, in lower case."""
    name = wort.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def woerter(roh):
    """Splits a simple command into words and removes prefixes like sudo or env."""
    try:
        w = shlex.split(roh, posix=True)
    except ValueError:
        return None
    i = 0
    while i < len(w):
        name = basis(w[i])
        if re.match(r"^[A-Za-z_]\w*=", w[i]) or w[i] in VORWOERTER:
            i += 1
        elif name in PRAEFIXE:
            i += 1
            while i < len(w) and (w[i].startswith("-") or (name == "env" and "=" in w[i])):
                i += 2 if w[i] in PRAEFIXE[name] else 1
            if name == "timeout" and i < len(w) and re.match(r"^\d+(\.\d+)?[smhd]?$", w[i]):
                i += 1
        else:
            break
    w = w[i:]
    if w and len(w[0]) > 1 and w[0][0] in "({" and w[0][1] not in "})":
        # (rm -rf x) and {Remove-Item x}: the bracket belongs neither to the program nor to the target
        auf, zu = w[0][0], ")" if w[0][0] == "(" else "}"
        w[0] = w[0][1:]
        if w[-1].endswith(zu) and w[-1].count(zu) > w[-1].count(auf):
            w[-1] = w[-1][:-1]
            if not w[-1]:
                w.pop()
    return w


def ohne_runner(w):
    """Removes package runners like npx, pnpm dlx, bundle exec or uv run."""
    while w:
        p = basis(w[0])
        if p in ("npx", "pnpx", "bunx"):
            w = w[1:]
        elif p in ("npm", "pnpm", "yarn") and len(w) > 1 and w[1] in ("exec", "dlx"):
            w = w[2:]
        elif p in ("bundle", "uv", "poetry", "pipenv") and len(w) > 1 and w[1] in ("exec", "run"):
            w = w[2:]
        elif p in ("python", "python3", "py") and len(w) > 2 and w[1] == "-m":
            w = w[2:]
        elif p == "py" and len(w) > 3 and w[1].startswith("-") and w[2] == "-m":  # py -3 -m pip
            w = w[3:]
        else:
            return w
        while w and w[0].startswith("-"):
            w = w[1:]
    return w


def git_unterbefehl(w, cwd):
    """Returns (subcommand, remaining words, working directory) of a git call; respects -C."""
    i = 1
    while i < len(w) and w[i].startswith("-"):
        if w[i] == "-C" and i + 1 < len(w):
            cwd = os.path.join(cwd, w[i + 1])
            i += 2
        elif w[i] in ("-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
        else:
            i += 1
    return (w[i] if i < len(w) else ""), w[i + 1 :], cwd


def kurzflags(args):
    """Letters of all short options, e.g. -rf -v -> 'rfv'."""
    return "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))


def _klammer_ende(text, i):
    """i is just after '$('. Returns the index after the matching ')'."""
    tiefe, quote = 1, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "<" and not text.startswith("<<<", i) and (m := HEREDOC.match(text, i)):
            # heredoc in $(...): the text in it is not shell code, apostrophes and brackets do not count
            ende = re.compile(r"^[ \t]*" + re.escape(m.group(3)) + r"[ \t]*$", re.M).search(text, m.end())
            i = ende.end() if ende else len(text)
            continue
        elif c == "(":
            tiefe += 1
        elif c == ")":
            tiefe -= 1
            if tiefe == 0:
                return i + 1
        i += 1
    return len(text)


def _lies_heredoc(text, i, marke):
    zeilen = []
    while i < len(text):
        ende = text.find("\n", i)
        ende = len(text) if ende < 0 else ende
        zeile = text[i:ende]
        i = ende + 1
        if zeile.strip() == marke:
            break
        zeilen.append(zeile)
    return "\n".join(zeilen), i


def zerlege_zeile(text):
    """Splits at ; & && || | and line breaks, but not inside quotes or heredocs.

    Returns (teile, innen): teile = [[raw, heredoc], ...], innen = contents of $(...) and `...`.
    """
    teile, innen, cur, marken = [], [], [], []
    quote, i, n = None, 0, len(text)

    def schliesse():
        roh = "".join(cur).strip()
        if roh:
            teile.append([roh, ""])
        cur.clear()

    while i < n:
        c = text[i]
        if quote == "'":
            cur.append(c)
            quote = None if c == "'" else quote
            i += 1
        elif c == "\\" and i + 1 < n:
            cur.append(text[i : i + 2])
            i += 2
        elif text.startswith("$(", i):
            ende = _klammer_ende(text, i + 2)
            innen.append(text[i + 2 : ende - 1])
            cur.append(text[i:ende])
            i = ende
        elif c == "`":
            ende = text.find("`", i + 1)
            ende = n if ende < 0 else ende
            innen.append(text[i + 1 : ende])
            cur.append(text[i : ende + 1])
            i = ende + 1
        elif quote == '"':
            cur.append(c)
            quote = None if c == '"' else quote
            i += 1
        elif c in "'\"":
            quote = c
            cur.append(c)
            i += 1
        elif c == "<" and not text.startswith("<<<", i) and (m := HEREDOC.match(text, i)):
            marken.append((m.group(3), len(teile)))
            cur.append(m.group(0))
            i = m.end()
        elif c == "\n":
            schliesse()
            i += 1
            for marke, index in marken:
                body, i = _lies_heredoc(text, i, marke)
                if index < len(teile):
                    teile[index][1] += body
            marken = []
        elif c == "#" and (not cur or cur[-1][-1:].isspace()):
            ende = text.find("\n", i)
            i = n if ende < 0 else ende
        elif c == "&" and ((cur and cur[-1] in ("<", ">")) or text.startswith("&>", i)):
            cur.append(c)  # redirection like 2>&1 or &>
            i += 1
        elif c in ";|&":
            schliesse()
            i += 1
            while i < n and text[i] in ";|&":
                i += 1
        elif c == "{" and (i + 1 >= n or text[i + 1].isspace()) and not (cur and cur[-1].endswith("$")):
            schliesse()  # block like { rm -rf x; } or ForEach-Object { … }: its content is commands of its own
            i += 1
        elif c == "}" and (not cur or cur[-1][-1:].isspace()):
            schliesse()
            i += 1
        else:
            cur.append(c)
            i += 1
    schliesse()
    return teile, innen


def zerlege(befehl, kontext, tiefe=0, herkunft=""):
    """Yields all parts (Teil) and embedded code (Code) of a command, recursively."""
    if tiefe > MAX_TIEFE:
        yield Teil(befehl, None, "", kontext["cwd"], herkunft=_t("zu tief verschachtelt", "nested too deeply"))
        return
    koerper = []

    def merke(m):
        koerper.append(m.group(2))
        return f"POLIERHS{len(koerper) - 1}Z"

    befehl = HERE_STRING.sub(merke, befehl)
    variablen = kontext.setdefault("variablen", {})
    befehl = entrolle(befehl, variablen)
    variablen.update(sammle_variablen(befehl))
    teile, innen = zerlege_zeile(befehl)
    offen, vorher, eingabe, quelle = "", None, "", None
    for roh, heredoc in teile:
        marken = re.findall(r"POLIERHS(\d+)Z", roh)
        text = "\n".join(koerper[int(n)] for n in marken)
        if marken and re.fullmatch(r"POLIERHS\d+Z", roh):
            offen = text  # a here-string on its own: goes to the next command through the pipe
            continue
        heredoc = "\n".join(t for t in (heredoc, text, offen) if t)
        offen = ""
        w = woerter(roh)
        if w and re.fullmatch(r"[$][{]?[A-Za-z_][A-Za-z0-9_]*[}]?", w[0]) and setze_ein(w[0], variablen) != w[0]:
            w = (woerter(setze_ein(w[0], variablen)) or []) + w[1:]  # C="rm -rf x"; $C
        if w and not heredoc and vorher in ("echo", "printf") and _liest_eingabe(w):
            heredoc = eingabe  # echo "rm -rf x" | bash: the text is the program
        teil = Teil(roh, w, basis(w[0]) if w else "", kontext["cwd"], heredoc, herkunft, variablen)
        vorher, eingabe = teil.prog, " ".join(a for a in (w or [])[1:] if not a.startswith("-"))
        if teil.prog in AUFLISTUNG:
            nur_namen = any(a.lower().startswith("-n") for a in w)  # -Name lists bare names as well
            quelle = w[1] if len(w) > 1 and not w[1].startswith("-") and not nur_namen else None
        elif teil.prog not in FILTER and not roh.startswith("$_"):
            teil.quelle, quelle = quelle, None
        yield teil
        if w:
            _merke_geschriebenes(teil, kontext)
            if teil.prog in VERZEICHNISWECHSEL and len(w) > 1:
                kontext["cwd"] = _pfad(kontext, w[-1])  # unknown variables stay visible as $ in the path
            elif teil.prog in ("cd", "set-location", "sl"):
                kontext["cwd"] = os.path.expanduser("~")  # cd without a target goes home
            yield from _innere(teil, kontext, tiefe)
    for stueck in innen:
        yield from zerlege(stueck, kontext, tiefe + 1, herkunft)


def _liest_eingabe(w):
    """True for a shell or an interpreter without a script and without code: the program comes through the pipe."""
    return _interpreter(basis(w[0])) in SHELLS | INTERPRETER and all(re.fullmatch(r"-[a-z]*", a) for a in w[1:])


def _interpreter(p):
    """python3.12 -> python3, so that names with a version number count as interpreters too."""
    kurz = re.sub(r"[\d.]+$", "", p)
    return next((k for k in (p, kurz + "3", kurz) if k in INTERPRETER | SHELLS), p)


def _pfad(kontext, name):
    name = os.path.expanduser(norm(setze_ein(name, kontext.get("variablen", {}))))
    return os.path.normpath(os.path.join(kontext["cwd"], name))


def _merke_geschriebenes(teil, kontext):
    """Remembers files created on the same line by heredoc or echo (cat > x.sh <<EOF)."""
    w = teil.woerter
    ziel = None
    for i, t in enumerate(w):
        if t in (">", ">>") and i + 1 < len(w):
            ziel = w[i + 1]
        elif re.match(r"^>>?[^>&]", t):
            ziel = t.lstrip(">")
    if teil.prog == "tee" and len(w) > 1:
        ziel = next((t for t in w[1:] if not t.startswith("-")), ziel)
    if not ziel:
        return
    inhalt = teil.heredoc
    if not inhalt and teil.prog in ("echo", "printf"):
        inhalt = " ".join(t for t in w[1:] if not t.startswith(">") and t != ziel)
    kontext.setdefault("geschrieben", {})[_pfad(kontext, ziel)] = inhalt


def lies(kontext, name):
    """Contents of a file from the same line or from disk; None if not readable."""
    pfad = _pfad(kontext, name)
    geschrieben = kontext.get("geschrieben", {})
    if pfad in geschrieben:
        return geschrieben[pfad]
    try:
        if os.path.getsize(pfad) > MAX_DATEI:
            return None
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _eigenes(kontext, name):
    """Committed, unchanged scripts of the project count as intended and are not searched."""
    pfad = _pfad(kontext, name)
    return pfad not in kontext.get("geschrieben", {}) and versioniert_und_unveraendert(pfad)


_BATCH_VORSPANN = re.compile(
    r"""\bif\s+(?:/i\s+)?(?:not\s+)?(?:(?:exist|defined|errorlevel)\s+(?:"[^"\n]*"|\S+)
    |(?:"[^"\n]*"|[^\s="]+)\s*(?:==|\s(?:equ|neq|lss|leq|gtr|geq)\s)\s*(?:"[^"\n]*"|\S+))\s+
    |\bfor\s[^\n(]*\bin\s*\(|\)\s*do\b|\belse\b|\bcall\s""",
    re.I | re.X,
)


def batch_text(text):
    """A .cmd or .bat file, readable for zerlege: commands behind if, for and call stand on a line of their own.

    An apostrophe is not a quote there and the backslash no escape.
    """
    text = re.sub(r"(?im)^\s*@?(?:rem\b|::).*$|^\s*@|'", "", text).replace("\\", "/")
    return _BATCH_VORSPANN.sub("\n", text)


def _skript(name, kontext, tiefe):
    inhalt = None if _eigenes(kontext, name) else lies(kontext, name)
    if inhalt is None or "\0" in inhalt:
        return  # ./target/debug/app.exe is a compiled program, not a script
    if name.lower().endswith(".ps1"):
        inhalt = powershell_text(inhalt)
    elif name.lower().endswith((".cmd", ".bat")):
        inhalt = batch_text(inhalt)
    yield from zerlege(inhalt, kontext, tiefe + 1, herkunft=name)


def _innere(teil, kontext, tiefe):
    """Commands and code that a part starts in turn."""
    w = ohne_runner(teil.woerter) or teil.woerter  # uv run python -c …, npx …
    p = _interpreter(basis(w[0]))
    args = w[1:]
    if p in SHELLS:
        c = next((i for i, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a)), None)
        datei = next((a for a in args if not a.startswith("-") and not umleitung(a)), None)
        if c is not None and c + 1 < len(args) and args[c + 1].lstrip().startswith(("$(", "`")):
            yield Teil(
                teil.roh,
                None,
                p,
                kontext["cwd"],
                herkunft=_t("Befehl entsteht erst beim Ausführen", "command is only built at run time"),
            )
        elif c is not None and c + 1 < len(args):
            yield from zerlege(args[c + 1], kontext, tiefe + 1, teil.herkunft)
        elif datei:
            yield from _skript(datei, kontext, tiefe)
        elif teil.heredoc:
            yield from zerlege(teil.heredoc, kontext, tiefe + 1, teil.herkunft)
    elif p in ("source", ".") and args:
        yield from _skript(args[0], kontext, tiefe)
    elif p in POWERSHELLS:
        yield from _powershell(args, kontext, tiefe, teil)
    elif p == "cmd" and any(a.lower() in ("/c", "/k", "//c", "//k") for a in args):
        ab = next(i for i, a in enumerate(args) if a.lower() in ("/c", "/k", "//c", "//k"))
        yield from zerlege(" ".join(args[ab + 1 :]), kontext, tiefe + 1, teil.herkunft)
    elif p in ("eval", "iex", "invoke-expression") and args:
        yield from zerlege(" ".join(args), kontext, tiefe + 1, teil.herkunft)
    elif p in INTERPRETER:
        for i, a in enumerate(args):
            if (a in CODE_FLAGS or (a in ("-p", "--print") and SPRACHEN.get(p) == "js")) and i + 1 < len(args):
                yield Code(args[i + 1], f"{p} {a}", SPRACHEN.get(p, ""))
                return
            if not a.startswith("-") and not umleitung(a):
                if a.lower().endswith(CODE_ENDUNGEN):
                    inhalt = None if _eigenes(kontext, a) else lies(kontext, a)
                    if inhalt is not None:
                        yield Code(inhalt, a, SPRACHEN.get(os.path.splitext(a.lower())[1], ""))
                return
        if teil.heredoc:
            yield Code(teil.heredoc, f"{p} <<", SPRACHEN.get(p, ""))
    elif w[0].lower().endswith(SKRIPT_ENDUNGEN) or w[0].startswith(("./", "../", "~/")):
        yield from _skript(w[0], kontext, tiefe)


def _powershell(args, kontext, tiefe, teil):
    lower = [a.lower() for a in args]
    for i, a in enumerate(lower):
        rest = args[i + 1 :]
        if a in ("-command", "-c") and rest:
            yield from zerlege(" ".join(rest), kontext, tiefe + 1, teil.herkunft)
            return
        if a in ("-encodedcommand", "-enc", "-e", "-ec") and rest:
            import base64  # rarely needed, hence only here

            try:
                klar = base64.b64decode(rest[0]).decode("utf-16-le")
            except ValueError:  # binascii.Error is a ValueError
                yield Teil(
                    teil.roh,
                    None,
                    teil.prog,
                    kontext["cwd"],
                    herkunft=_t("unlesbarer -EncodedCommand", "unreadable -EncodedCommand"),
                )
                return
            yield from zerlege(powershell_text(klar), kontext, tiefe + 1, teil.herkunft)
            return
        if a in ("-file", "-f") and rest:
            yield from _skript(rest[0], kontext, tiefe)
            return
    # pwsh "Remove-Item ..." without -Command: everything after the options is the command
    positionen = [
        x
        for i, x in enumerate(args)
        if not x.startswith("-") and (i == 0 or lower[i - 1] not in ("-executionpolicy", "-ep"))
    ]
    if positionen:
        yield from zerlege(" ".join(positionen), kontext, tiefe + 1, teil.herkunft)
