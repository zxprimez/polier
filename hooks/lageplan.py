#!/usr/bin/env python3
"""Polier code map (Lageplan): a short map of the code, so that Claude need not search for what already exists.

Reads the project's source files and collects for each file the names defined at the top level
(functions, classes, types). Fixed rules, no model, no network. The session start passes the result on to Claude
and to subagents. File names come first, the remaining space up to GRENZE characters is filled with names in
turn.

Tests and generated files are left out. Projects with fewer than AB source files get no code map, a look at the
directory is enough there. Projects whose file names alone do not fit into GRENZE get none either: an overview
of folders only saved nothing when measured (docs/evidence.md). Subagents in such projects get a code
map for their task instead (zum_auftrag): the files whose path, names and content match the words of the task.
agentenbudget.py appends it to the prompt.

To have a look: python hooks/lageplan.py [project folder] ["task for a subagent"]
"""

import os
import re
import sys
import time

from sprache import t

GRENZE = 1500  # characters for the whole map, about 400 tokens
AB = 8  # source files from which a map is worth it
HOECHSTENS = 5000  # files that are listed without Git, and the limit for the code map for the task
JE_DATEI = 8  # names a file gets at most
JE_AUFTRAG = 2  # names per file in the code map for the task
ANTEIL = 0.3  # a file must match at least as well as this share of the best one
ZEIT = 6  # seconds for reading in the code map for the task: the hook has 15 and still has to decide afterwards
# Short words from tasks that otherwise match names by chance (ein in raeume_ein, for in formatFor)
FUELLWOERTER = frozenset(
    "der die das den dem des ein eine einer eines und oder mit von für bei aus auf ist sind wird nicht auch nur wie wo "
    "the and for with from that this are not was".split()
)
KOPF = t(
    "Lageplan von Polier, per Skript aus {n} Quelldateien gelesen (ohne Tests). "
    "Er zeigt, was es schon gibt. Lies eine Datei erst, wenn du ihre Einzelheiten brauchst:",
    "Code map from Polier, read by script from {n} source files (without tests). "
    "It shows what already exists. Read a file only when you need its details:",
)
KOPF_AUFTRAG = t(
    "Lageplan von Polier zu diesem Auftrag: von {n} Quelldateien (ohne Tests) die, die am besten zu den Wörtern "
    "des Auftrags passen, per Skript gewählt. Ein Einstieg zum Suchen, keine vollständige Liste:",
    "Code map from Polier for this brief: of {n} source files (without tests), the ones that best match the words "
    "of the brief, chosen by script. A starting point for searching, not a complete list:",
)
ENDUNGEN = (
    ".py",
    ".js",
    ".jsx",
    ".mjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".cs",
    ".php",
    ".rb",
    ".swift",
)
# Only lines without indentation: what is at the top level is what other files use
DEFINITION = re.compile(
    r"^(?:export\s+)?(?:default\s+)?"
    r"(?:(?:public|private|protected|internal|abstract|final|static|sealed|open|data|async|declare|pub(?:\(\w+\))?)\s+)*"
    r"(?:(?:def|class|function\*?|func|fn|interface|struct|enum|trait|module|type)\s+(?:\([^)]*\)\s*)?|"
    r"(?<=export\s)(?:const|let|var)\s+)"
    r"([A-Za-z]\w*)"
)
TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|spec|e2e|fixtures|migrations?)/|(?:^|/)(?:test_|conftest)[^/]*$", re.I)
ERZEUGT = re.compile(
    r"(?:^|/)(?:node_modules|vendor|venv|__pycache__|coverage|target|(?:dist|build|out)(?:[-_.][^/]*)?)/"
    r"|\.(?:test|spec|min|d|generated|gen)\.\w+$|_test\.go$|_pb2\.py$",
    re.I,
)


def dateien(projekt):
    """Source files relative to the project: what Git knows or does not ignore, without Git the directory tree."""
    import subprocess

    try:
        ausgabe = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"],  # umlauts unchanged
            cwd=projekt,
            capture_output=True,
            timeout=5,
            check=True,
        ).stdout.decode("utf-8", "replace")
        pfade = ausgabe.splitlines()
    except (OSError, subprocess.SubprocessError):
        pfade = []
        for ordner, unter, namen in os.walk(projekt):
            unter[:] = sorted(u for u in unter if not u.startswith(".") and not ERZEUGT.search(u + "/"))
            pfade += [os.path.relpath(os.path.join(ordner, n), projekt).replace("\\", "/") for n in sorted(namen)]
            if len(pfade) > HOECHSTENS:
                break
    return sorted(p for p in pfade if p.endswith(ENDUNGEN) and not TEST.search(p) and not ERZEUGT.search(p))


def namen(text):
    """The names defined at the top level, in file order, without private ones and without main."""
    gefunden = []
    for zeile in text.splitlines():
        treffer = DEFINITION.match(zeile)
        if treffer and not treffer.group(1).startswith("_") and treffer.group(1) not in ("main", *gefunden):
            gefunden.append(treffer.group(1))
    return gefunden


def karte(pfade, definiert, gezeigt):
    """One line per folder. gezeigt: how many names are given per file."""
    je_ordner = {}
    for pfad in pfade:
        ordner, _, datei = pfad.rpartition("/")
        n = gezeigt.get(pfad, 0)
        eintrag = f"{datei} ({', '.join(definiert[pfad][:n])})" if n else datei
        je_ordner.setdefault(ordner + "/" if ordner else "./", []).append(eintrag)
    return [f"{o} {'; '.join(e)}" for o, e in sorted(je_ordner.items())]


def index_datei(projekt):
    """Where a project's index is: in the plugin's data folder. Without that folder there is none."""
    ordner = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not ordner:
        return None
    import zlib

    return os.path.join(ordner, f"lageplan-{zlib.crc32(os.path.abspath(projekt).lower().encode()):08x}.json")


def lade_index(index, projekt):
    """The entries of the index, {} if it is missing, unreadable or belongs to another project."""
    import json

    try:
        with open(index, encoding="utf-8") as f:
            daten = json.load(f)
        if daten["projekt"] == os.path.abspath(projekt) and isinstance(daten["dateien"], dict):
            return daten["dateien"]
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return {}


def schreibe_index(index, projekt, eintraege):
    import json

    try:
        os.makedirs(os.path.dirname(index), exist_ok=True)
        with open(f"{index}.{os.getpid()}.tmp", "w", encoding="utf-8") as f:
            json.dump({"projekt": os.path.abspath(projekt), "dateien": eintraege}, f)
        os.replace(f.name, index)  # parallel starts each write a complete file
    except OSError:
        pass  # without an index the files are read again next time


def lies(projekt, pfade, mit_inhalt=False, index=None, bis=None):
    """The names of each file, plus the words of its content on request.

    With index, the result for each file is kept with its modification time and size, and only changes are read again:
    read cold, a project with 834 files cost about 9 seconds per subagent start. Once bis (time.monotonic) has passed,
    reading ends with None. What has been read by then is in the index, and the next call carries on from there.
    shortcut: the index is per folder, a fresh worktree reads everything again once; if that gets in the way, index
    by Git blob instead of modification time.
    """
    index = index if mit_inhalt else None  # an entry without words would be wrong for the next call
    alt = lade_index(index, projekt) if index else {}
    neu, definiert, inhalt, gelesen = {}, {}, {}, 0
    for pfad in pfade:
        stand, eintrag = None, alt.get(pfad)
        if index:
            try:
                st = os.stat(os.path.join(projekt, pfad))
                stand = [st.st_mtime_ns, st.st_size]
            except OSError:
                pass
        if not (stand and isinstance(eintrag, list) and len(eintrag) == 3 and eintrag[0] == stand):
            if bis is not None and time.monotonic() > bis:
                if gelesen:
                    schreibe_index(index, projekt, {**alt, **neu})
                return None
            try:
                with open(os.path.join(projekt, pfad), encoding="utf-8", errors="replace") as f:
                    text = f.read(300_000)
            except OSError:
                text = ""
            eintrag = [stand, namen(text), sorted(woerter(text)) if mit_inhalt else []]
            gelesen += 1
        neu[pfad] = eintrag
        definiert[pfad] = eintrag[1]
        if mit_inhalt:
            inhalt[pfad] = set(eintrag[2])
    if index and (gelesen or len(alt) != len(neu)):
        schreibe_index(index, projekt, neu)
    return definiert, inhalt


def woerter(text):
    """Word parts in lower case, without plural s: fooBars, foo_bar and foo/bar.py yield foo and bar."""
    getrennt = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    return {w.lower().removesuffix("s") for w in re.findall(r"[^\W\d_]{3,}", getrennt)}


def passt_ganz(pfade):
    return GRENZE - len(KOPF.format(n=len(pfade))) - sum(len(z) + 1 for z in karte(pfade, {}, {})) >= 0


def genannte(pfade, auftrag):
    """Files the task already names: by path or by a file name that exists only once in the project."""
    text = auftrag.replace("\\", "/").lower()
    je_name = {}
    for pfad in pfade:
        je_name.setdefault(pfad.rpartition("/")[2].lower(), []).append(pfad)
    return {p for p in pfade if p.lower() in text} | {
        gleiche[0] for name, gleiche in je_name.items() if len(gleiche) == 1 and name in text
    }


def waehle(pfade, definiert, inhalt, auftrag):
    """The files that match the words of the task, best first, and their names (matching ones first).

    The rarer a word is in the project, the more it counts. In the path or in a name it counts in full, in the file
    name double, only in the content half. Words that appear nowhere in the code do not count. Files that the task
    names itself are left out, the subagent already knows them. The weights were checked against the tasks in our
    own history (rueckschau.py --auftrag).
    """
    import math

    gesucht = woerter(auftrag) - FUELLWOERTER
    bekannt = genannte(pfade, auftrag)

    def gewichte(treffer):
        haeufig = {}
        for worte in treffer.values():
            for wort in worte:
                haeufig[wort] = haeufig.get(wort, 0) + 1
        return {w: math.log(len(pfade) / n) for w, n in haeufig.items()}

    vorn = {p: woerter(p + " " + " ".join(definiert[p])) & gesucht for p in pfade}
    innen = {p: inhalt[p] & gesucht for p in pfade}
    selten_vorn, selten_innen = gewichte(vorn), gewichte(innen)
    gewicht = {}
    for p in pfade:
        im_namen = woerter(p.rpartition("/")[2])
        gewicht[p] = sum(selten_vorn[w] * (2 if w in im_namen else 1) for w in vorn[p]) + 0.5 * sum(
            selten_innen[w] for w in innen[p]
        )
    beste = sorted((p for p in pfade if p not in bekannt), key=lambda p: -gewicht[p])
    kopf = KOPF_AUFTRAG.format(n=len(pfade))
    gewaehlt, geordnet, gezeigt = [], {}, {}
    for pfad in beste:
        if gewicht[pfad] <= 0 or gewicht[pfad] < ANTEIL * gewicht[beste[0]]:
            break
        geordnet[pfad] = sorted(definiert[pfad], key=lambda n: -len(woerter(n) & gesucht))
        versuch = {**gezeigt, pfad: min(len(geordnet[pfad]), JE_AUFTRAG)}
        if len(kopf) + sum(len(z) + 1 for z in karte(sorted([*gewaehlt, pfad]), geordnet, versuch)) > GRENZE:
            break
        gewaehlt.append(pfad)
        gezeigt = versuch
    return gewaehlt, geordnet, gezeigt


def zum_auftrag(projekt, auftrag):
    """Code map for projects that do not fit into GRENZE as a whole: only what matches the task."""
    pfade = dateien(projekt)
    if len(pfade) < AB or passt_ganz(pfade):
        return None  # the subagent's start already passes on the full code map
    if len(pfade) > HOECHSTENS:
        return None  # shortcut: the index is a JSON file that every start loads in full, above this use a database
    gelesen = lies(projekt, pfade, mit_inhalt=True, index=index_datei(projekt), bis=time.monotonic() + ZEIT)
    if gelesen is None:
        return None  # better no code map than hitting the time limit: budget and model choice would then be lost too
    gewaehlt, geordnet, gezeigt = waehle(pfade, *gelesen, auftrag)
    if not gewaehlt:
        return None
    return "\n".join([KOPF_AUFTRAG.format(n=len(pfade)), *karte(sorted(gewaehlt), geordnet, gezeigt)])


def lageplan(projekt):
    pfade = dateien(projekt)
    kopf = KOPF.format(n=len(pfade))
    platz = GRENZE - len(kopf) - sum(len(z) + 1 for z in karte(pfade, {}, {}))
    if len(pfade) < AB or platz < 0:
        return None
    definiert, _ = lies(projekt, pfade)
    gezeigt = {}
    for runde in range(JE_DATEI):  # one more name per file in turn until the space is used up
        for pfad in pfade:
            if len(definiert[pfad]) > runde and gezeigt.get(pfad, 0) == runde:
                kosten = len(definiert[pfad][runde]) + (2 if runde else 3)  # ", " or " ()"
                if kosten <= platz:
                    gezeigt[pfad] = runde + 1
                    platz -= kosten
    return "\n".join([kopf, *karte(pfade, definiert, gezeigt)])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles use cp1252 otherwise and mangle umlauts
    ordner = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(
        (zum_auftrag(ordner, sys.argv[2]) if len(sys.argv) > 2 else lageplan(ordner))
        or t(
            "Kein Lageplan: zu wenige Quelldateien, zu viele für die Grenze oder nichts, was zum Auftrag passt.",
            "No code map: too few source files, too many for the limit, or nothing that matches the brief.",
        )
    )
