"""Zerlegt Shell- und PowerShell-Befehle in Teile, die die Schranken prüfen können.

Liefert jeden einfachen Befehl einzeln, auch aus $(...), bash -c, pwsh -Command, eval,
Skriptdateien und Heredocs, dazu eingebetteten Code (python -c, node -e, Code-Dateien).
Nur Python-Standardbibliothek.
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

# Vorsilben, die nur einen anderen Befehl starten, mit den Optionen, die einen Wert schlucken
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
# Wörter und Klammern, hinter denen in der Shell erst der eigentliche Befehl steht: if x; then rm …; fi
VORWOERTER = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "("}

HERE_STRING = re.compile(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n[ \t]*\1@", re.S)  # PowerShell: @' ... '@
VARIABLE = re.compile(r"(?:^|[\s;&|(])\$?(?:env:)?([A-Za-z_]\w*)\s*=\s*(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|)]+)")
SPRACHEN = {"python": "python", "python3": "python", "py": "python", "node": "js", "deno": "js", "bun": "js"}
SPRACHEN.update({"perl": "perl", "ruby": "ruby", "php": "php", ".py": "python", ".js": "js", ".mjs": "js"})
SPRACHEN.update({".cjs": "js", ".ts": "js", ".pl": "perl", ".rb": "ruby", ".php": "php"})
HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
# der Text eines Heredocs samt Schlusszeile: Was dort wie D=1 aussieht, ist keine Zuweisung dieser Zeile
HEREDOC_TEXT = re.compile(r"(<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\2[^\n]*\n).*?\n[ \t]*\3[ \t]*(?=\n|$)", re.S)


class Teil:
    """Ein einfacher Befehl. woerter ist None, wenn er sich nicht eindeutig lesen lässt."""

    __slots__ = ("roh", "woerter", "prog", "cwd", "heredoc", "herkunft", "variablen")

    def __init__(self, roh, woerter, prog, cwd, heredoc="", herkunft="", variablen=None):
        self.roh, self.woerter, self.prog, self.cwd = roh, woerter, prog, cwd
        self.heredoc, self.herkunft = heredoc, herkunft
        self.variablen = {} if variablen is None else variablen


class Code:
    """Eingebetteter Programmcode, z. B. aus python -c oder einer .py-Datei."""

    __slots__ = ("text", "herkunft", "sprache")

    def __init__(self, text, herkunft, sprache=""):
        self.text, self.herkunft, self.sprache = text, herkunft, sprache


def git(ordner, *args, timeout=5):
    """Führt git aus und gibt (Exit-Code, Ausgabe) zurück; 99, wenn git nicht läuft."""
    import subprocess  # erst hier: der Import kostet sonst bei jedem Hook-Start Zeit

    try:
        r = subprocess.run(["git", *args], cwd=ordner, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 99, ""
    return r.returncode, r.stdout.decode("utf-8", "replace")


def norm(pfad):
    """Git-Bash-Pfade (/c/x) und Langpfade mit Präfix in eine Form wandeln, die os.path versteht."""
    pfad = pfad.strip()
    if os.name == "nt":
        pfad = pfad.replace("\\", "/")
        pfad = re.sub(r"^//?\?/", "", pfad)  # \\?\C:\x; in cmd //c '…' bleibt nach dem Entquoten nur \?\ übrig
        m = re.match(r"^/([a-zA-Z])(/.*)?$", pfad)
        if m:
            pfad = f"{m.group(1)}:{m.group(2) or '/'}"
    return pfad


_WERT = r"'[^'\n]*'|\"[^\"$`\\\n]*\""
# shortcut: Rumpf ohne innere Schleife, Heredoc und (bei foreach) ohne Klammern; alles andere bleibt stehen und fragt
FOR = re.compile(
    rf"\bfor\s+(\w+)\s+in((?:[ \t]+(?:{_WERT}|[^\s'\"$`*?\[\]{{}}()\\;|&<>]+))+)[ \t]*[;\n]\s*do\s"
    r"((?:(?!\b(?:for|while|until)\s|<<).)*?)[;\n]\s*done\b",
    re.S,
)
_WERT_PS = r"'[^'\n]*'|\"[^\"$`\n]*\""  # PowerShell kennt keinen Rückstrich als Fluchtzeichen
FOREACH = re.compile(
    rf"\bforeach\s*\(\s*\$(\w+)\s+in\s+@?\(?((?:\s*(?:{_WERT_PS})\s*,?)+)\)?\s*\)\s*\{{([^{{}}]*)\}}", re.I
)
MAX_DURCHLAEUFE = 20


def entrolle(befehl, variablen):
    """Schleifen über eine feste Liste ausschreiben: je Wert einmal der Rumpf, die Laufvariable als eigene Variable.

    for p in 'a' 'b'; do rm -rf "$p"; done wird so prüfbar wie zwei einzelne Befehle.
    """

    def ersatz(m):
        name, rumpf = m.group(1), m.group(3)
        werte = re.findall(_WERT_PS if m.re is FOREACH else rf"{_WERT}|[^\s'\"]+", m.group(2))
        if len(werte) > MAX_DURCHLAEUFE or len(werte) * len(rumpf) > MAX_DATEI:
            return m.group(0)
        if m.re is FOREACH and re.search(rf"\${name}[.\[]", rumpf):
            return m.group(0)  # $p.Name ist eine Eigenschaft, kein Text
        runden = []
        for wert in werte:
            neu = f"POLIERSCHLEIFE{len(variablen)}"
            variablen[neu] = wert[1:-1] if wert[0] in "'\"" else wert
            runden.append(re.sub(rf"(\$\{{?){name}\b", lambda t, neu=neu: t.group(1) + neu, rumpf))
        return "; ".join(runden)

    for _ in range(MAX_TIEFE):  # innere Schleifen zuerst
        neu = FOREACH.sub(ersatz, FOR.sub(ersatz, befehl))
        if neu == befehl:
            break
        befehl = neu
    return befehl


def sammle_variablen(befehl):
    """Zuweisungen wie S="/tmp/x" oder $t = "C:/x" aus der Befehlszeile, damit rm -rf "$S" prüfbar wird."""
    gefunden = {}
    for m in VARIABLE.finditer(HEREDOC_TEXT.sub(r"\1", befehl)):
        name, wert = m.group(1), m.group(2).strip("\"'")
        # zweimal verschieden belegt: Welcher Wert an welcher Stelle gilt, ist hier nicht zu sehen
        gefunden[name] = wert if gefunden.get(name, wert) == wert else None
    return {name: wert for name, wert in gefunden.items() if wert is not None}


def setze_ein(text, variablen):
    """Ersetzt $NAME, ${NAME} und $env:NAME, soweit bekannt. Unbekanntes bleibt stehen."""

    def ersatz(m):
        name = m.group(1) or m.group(2) or m.group(3)
        return variablen.get(name) or os.environ.get(name) or os.environ.get(name.upper()) or m.group(0)

    for _ in range(3):
        neu = re.sub(r"\$\{(\w+)\}|\$env:(\w+)|\$(\w+)", ersatz, text)
        if neu == text:
            break
        text = neu
    return text


def versioniert_und_unveraendert(pfad):
    """True, wenn die Datei in Git liegt und seit dem letzten Commit nicht angefasst wurde."""
    ordner, name = os.path.dirname(pfad) or ".", os.path.basename(pfad)
    return all(
        git(ordner, *befehl)[0] == 0
        for befehl in (["ls-files", "--error-unmatch", "--", name], ["diff", "--quiet", "HEAD", "--", name])
    )


ZEICHENKETTE = re.compile(
    r"'{3}.*?'{3}|\"{3}.*?\"{3}|`(?:\\.|[^`\\])*`|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", re.S
)


def ohne_zeichenketten(code):
    """Code ohne den Inhalt seiner Zeichenketten: was bleibt, wird ausgeführt und nicht nur als Text bewegt."""
    return ZEICHENKETTE.sub("''", code)


def umleitung(wort):
    """<<EOF, >datei, 2>&1, *>datei (PowerShell) und Co. sind keine Argumente."""
    return bool(re.match(r"^[\d*]*[<>]", wort))


def ohne_umleitungen(args):
    """Entfernt Umleitungen wie 2>/dev/null und > datei samt ihrem Ziel."""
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
    """True bei --dry-run. --dry-run=false oder --dry-run=none (kubectl) ist kein Probelauf."""
    for a in args:
        name, _, wert = a.lower().partition("=")
        if name in ("--dry-run", "--dryrun") and wert not in ("false", "0", "no", "off", "none"):
            return True
    return False


def basis(wort):
    """Programmname ohne Pfad und .exe, klein geschrieben."""
    name = wort.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def woerter(roh):
    """Zerlegt einen einfachen Befehl in Wörter und entfernt Vorsilben wie sudo oder env."""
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
        # (rm -rf x) und {Remove-Item x}: die Klammer gehört weder zum Programm noch zum Ziel
        auf, zu = w[0][0], ")" if w[0][0] == "(" else "}"
        w[0] = w[0][1:]
        if w[-1].endswith(zu) and w[-1].count(zu) > w[-1].count(auf):
            w[-1] = w[-1][:-1]
            if not w[-1]:
                w.pop()
    return w


def ohne_runner(w):
    """Entfernt Paket-Starter wie npx, pnpm dlx, bundle exec oder uv run."""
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
    """Gibt (Unterbefehl, restliche Wörter, Arbeitsordner) eines git-Aufrufs zurück; beachtet -C."""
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
    """Buchstaben aller kurzen Optionen, z. B. -rf -v -> 'rfv'."""
    return "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))


def _klammer_ende(text, i):
    """i steht hinter '$('. Gibt den Index hinter der passenden ')' zurück."""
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
            # Heredoc in $(...): der Text darin ist kein Shell-Code, Apostrophe und Klammern zählen nicht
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
    """Teilt an ; & && || | und Zeilenumbrüchen, aber nicht in Anführungszeichen oder Heredocs.

    Gibt (teile, innen) zurück: teile = [[roh, heredoc], ...], innen = Inhalte von $(...) und `...`.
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
            cur.append(c)  # Umleitung wie 2>&1 oder &>
            i += 1
        elif c in ";|&":
            schliesse()
            i += 1
            while i < n and text[i] in ";|&":
                i += 1
        elif c == "{" and (i + 1 >= n or text[i + 1].isspace()) and not (cur and cur[-1].endswith("$")):
            schliesse()  # Block wie { rm -rf x; } oder ForEach-Object { … }: sein Inhalt sind eigene Befehle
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
    """Liefert alle Teile (Teil) und eingebetteten Code (Code) eines Befehls, rekursiv."""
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
    offen, vorher, eingabe = "", None, ""
    for roh, heredoc in teile:
        marken = re.findall(r"POLIERHS(\d+)Z", roh)
        text = "\n".join(koerper[int(n)] for n in marken)
        if marken and re.fullmatch(r"POLIERHS\d+Z", roh):
            offen = text  # allein stehender Here-String: geht per Pipe an den nächsten Befehl
            continue
        heredoc = "\n".join(t for t in (heredoc, text, offen) if t)
        offen = ""
        w = woerter(roh)
        if w and re.fullmatch(r"[$][{]?[A-Za-z_][A-Za-z0-9_]*[}]?", w[0]) and setze_ein(w[0], variablen) != w[0]:
            w = (woerter(setze_ein(w[0], variablen)) or []) + w[1:]  # C="rm -rf x"; $C
        if w and not heredoc and vorher in ("echo", "printf") and _liest_eingabe(w):
            heredoc = eingabe  # echo "rm -rf x" | bash: der Text ist das Programm
        teil = Teil(roh, w, basis(w[0]) if w else "", kontext["cwd"], heredoc, herkunft, variablen)
        vorher, eingabe = teil.prog, " ".join(a for a in (w or [])[1:] if not a.startswith("-"))
        yield teil
        if w:
            _merke_geschriebenes(teil, kontext)
            if teil.prog in VERZEICHNISWECHSEL and len(w) > 1:
                kontext["cwd"] = _pfad(kontext, w[-1])  # unbekannte Variablen bleiben als $ im Pfad sichtbar
            elif teil.prog in ("cd", "set-location", "sl"):
                kontext["cwd"] = os.path.expanduser("~")  # cd ohne Ziel führt nach Hause
            yield from _innere(teil, kontext, tiefe)
    for stueck in innen:
        yield from zerlege(stueck, kontext, tiefe + 1, herkunft)


def _liest_eingabe(w):
    """True für eine Shell oder einen Interpreter ohne Skript und ohne Code: Das Programm kommt per Pipe."""
    return _interpreter(basis(w[0])) in SHELLS | INTERPRETER and all(re.fullmatch(r"-[a-z]*", a) for a in w[1:])


def _interpreter(p):
    """python3.12 -> python3, damit auch Namen mit Versionsnummer als Interpreter zählen."""
    kurz = re.sub(r"[\d.]+$", "", p)
    return next((k for k in (p, kurz + "3", kurz) if k in INTERPRETER | SHELLS), p)


def _pfad(kontext, name):
    name = os.path.expanduser(norm(setze_ein(name, kontext.get("variablen", {}))))
    return os.path.normpath(os.path.join(kontext["cwd"], name))


def _merke_geschriebenes(teil, kontext):
    """Merkt Dateien, die in derselben Zeile per Heredoc oder echo entstehen (cat > x.sh <<EOF)."""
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
    """Inhalt einer Datei aus derselben Zeile oder von der Platte; None, wenn nicht lesbar."""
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
    """Committete, unveränderte Skripte des Projekts gelten als gewollt und werden nicht durchsucht."""
    pfad = _pfad(kontext, name)
    return pfad not in kontext.get("geschrieben", {}) and versioniert_und_unveraendert(pfad)


def _skript(name, kontext, tiefe):
    inhalt = None if _eigenes(kontext, name) else lies(kontext, name)
    if inhalt is not None:
        yield from zerlege(inhalt, kontext, tiefe + 1, herkunft=name)


def _innere(teil, kontext, tiefe):
    """Befehle und Code, die ein Teil seinerseits startet."""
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
            import base64  # selten gebraucht, deshalb erst hier

            try:
                klar = base64.b64decode(rest[0]).decode("utf-16-le")
            except ValueError:  # binascii.Error ist ein ValueError
                yield Teil(
                    teil.roh,
                    None,
                    teil.prog,
                    kontext["cwd"],
                    herkunft=_t("unlesbarer -EncodedCommand", "unreadable -EncodedCommand"),
                )
                return
            yield from zerlege(klar.replace("\\", "/"), kontext, tiefe + 1, teil.herkunft)
            return
        if a in ("-file", "-f") and rest:
            yield from _skript(rest[0], kontext, tiefe)
            return
    # pwsh "Remove-Item ..." ohne -Command: alles nach den Optionen ist der Befehl
    positionen = [
        x
        for i, x in enumerate(args)
        if not x.startswith("-") and (i == 0 or lower[i - 1] not in ("-executionpolicy", "-ep"))
    ]
    if positionen:
        yield from zerlege(" ".join(positionen), kontext, tiefe + 1, teil.herkunft)
