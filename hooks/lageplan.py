#!/usr/bin/env python3
"""Polier-Lageplan: eine kurze Karte des Codes, damit Claude nicht erst suchen muss, was es schon gibt.

Liest die Quelldateien des Projekts und sammelt je Datei die Namen, die auf oberster Ebene definiert sind
(Funktionen, Klassen, Typen). Feste Regeln, kein Modell, kein Netz. Der Sitzungsstart gibt das Ergebnis an Claude
und an Subagenten weiter. Die Dateinamen kommen zuerst, der restliche Platz bis GRENZE Zeichen wird reihum mit
Namen gefüllt.

Tests und Erzeugtes fehlen. Projekte mit weniger als AB Quelldateien bekommen keinen Lageplan, dort reicht ein
Blick ins Verzeichnis. Projekte, deren Dateinamen allein nicht in GRENZE passen, bekommen auch keinen: Ein
Überblick nur über Ordner hat in der Messung nichts gespart (README, Abschnitt Belege). Subagenten in solchen
Projekten bekommen stattdessen einen Lageplan zu ihrem Auftrag (zum_auftrag): die Dateien, deren Pfad, Namen
und Inhalt zu den Wörtern des Auftrags passen. Den hängt agentenbudget.py an den Auftrag.

Aufruf zum Ansehen: python hooks/lageplan.py [Projektordner] ["Auftrag an einen Subagenten"]
"""

import os
import re
import sys
import time

from sprache import t

GRENZE = 1500  # Zeichen für die ganze Karte, rund 400 Tokens
AB = 8  # Quelldateien, ab denen sich eine Karte lohnt
HOECHSTENS = 5000  # Dateien, die ohne Git aufgelistet werden, und Grenze für den Lageplan zum Auftrag
JE_DATEI = 8  # Namen, die eine Datei höchstens bekommt
JE_AUFTRAG = 2  # Namen je Datei im Lageplan zum Auftrag
ANTEIL = 0.3  # eine Datei muss mindestens so gut passen wie dieser Anteil der besten
ZEIT = 6  # Sekunden fürs Lesen beim Lageplan zum Auftrag: Der Hook hat 15 und muss danach noch entscheiden
# Kurze Wörter aus Aufträgen, die sonst zufällig in Namen treffen (ein in raeume_ein, for in formatFor)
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
# Nur Zeilen ohne Einrückung: Was auf oberster Ebene steht, ist das, was andere Dateien benutzen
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
    """Quelldateien relativ zum Projekt: was Git kennt oder nicht ignoriert, ohne Git der Verzeichnisbaum."""
    import subprocess

    try:
        ausgabe = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"],  # Umlaute unverändert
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
    """Die auf oberster Ebene definierten Namen, in der Reihenfolge der Datei, ohne private und ohne main."""
    gefunden = []
    for zeile in text.splitlines():
        treffer = DEFINITION.match(zeile)
        if treffer and not treffer.group(1).startswith("_") and treffer.group(1) not in ("main", *gefunden):
            gefunden.append(treffer.group(1))
    return gefunden


def karte(pfade, definiert, gezeigt):
    """Eine Zeile je Ordner. gezeigt: wie viele Namen je Datei genannt werden."""
    je_ordner = {}
    for pfad in pfade:
        ordner, _, datei = pfad.rpartition("/")
        n = gezeigt.get(pfad, 0)
        eintrag = f"{datei} ({', '.join(definiert[pfad][:n])})" if n else datei
        je_ordner.setdefault(ordner + "/" if ordner else "./", []).append(eintrag)
    return [f"{o} {'; '.join(e)}" for o, e in sorted(je_ordner.items())]


def index_datei(projekt):
    """Wo der Index eines Projekts liegt: im Datenordner des Plugins. Ohne den gibt es keinen."""
    ordner = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not ordner:
        return None
    import zlib

    return os.path.join(ordner, f"lageplan-{zlib.crc32(os.path.abspath(projekt).lower().encode()):08x}.json")


def lade_index(index, projekt):
    """Die Einträge des Index, {} wenn er fehlt, unlesbar ist oder zu einem anderen Projekt gehört."""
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
        os.replace(f.name, index)  # parallele Starts schreiben jeder eine ganze Datei
    except OSError:
        pass  # ohne Index wird beim nächsten Mal wieder gelesen


def lies(projekt, pfade, mit_inhalt=False, index=None, bis=None):
    """Je Datei ihre Namen, auf Wunsch dazu die Wörter ihres Inhalts.

    Mit index bleibt das Ergebnis je Datei samt Änderungszeit und Größe liegen, und nur Geändertes wird neu gelesen:
    Kalt gelesen kostete ein Projekt mit 834 Dateien rund 9 Sekunden je Subagenten-Start. Ist bis (time.monotonic)
    überschritten, endet das Lesen mit None. Was bis dahin gelesen ist, steht im Index, der nächste Aufruf macht weiter.
    shortcut: der Index gilt je Ordner, ein frischer Worktree liest einmal alles neu; stört das, nach Git-Blob
    statt nach Änderungszeit indizieren.
    """
    index = index if mit_inhalt else None  # ein Eintrag ohne Wörter wäre für den nächsten Aufruf falsch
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
    """Wortteile in Kleinbuchstaben, ohne Plural-s: fooBars, foo_bar und foo/bar.py ergeben foo und bar."""
    getrennt = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    return {w.lower().removesuffix("s") for w in re.findall(r"[^\W\d_]{3,}", getrennt)}


def passt_ganz(pfade):
    return GRENZE - len(KOPF.format(n=len(pfade))) - sum(len(z) + 1 for z in karte(pfade, {}, {})) >= 0


def genannte(pfade, auftrag):
    """Dateien, die der Auftrag schon nennt: mit Pfad oder mit einem Dateinamen, den es im Projekt nur einmal gibt."""
    text = auftrag.replace("\\", "/").lower()
    je_name = {}
    for pfad in pfade:
        je_name.setdefault(pfad.rpartition("/")[2].lower(), []).append(pfad)
    return {p for p in pfade if p.lower() in text} | {
        gleiche[0] for name, gleiche in je_name.items() if len(gleiche) == 1 and name in text
    }


def waehle(pfade, definiert, inhalt, auftrag):
    """Die Dateien, die zu den Wörtern des Auftrags passen, beste zuerst, und ihre Namen (passende vorn).

    Ein Wort zählt umso mehr, je seltener es im Projekt vorkommt. Steht es im Pfad oder in einem Namen, zählt es
    ganz, im Dateinamen doppelt, nur im Inhalt halb. Wörter, die im Code nirgends vorkommen, zählen nicht. Dateien,
    die der Auftrag selbst nennt, fehlen, die kennt der Subagent schon. Die Gewichte sind an den Aufträgen der
    eigenen Historie geprüft (rueckschau.py --auftrag).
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
    """Lageplan für Projekte, die nicht ganz in GRENZE passen: nur was zum Auftrag passt."""
    pfade = dateien(projekt)
    if len(pfade) < AB or passt_ganz(pfade):
        return None  # den ganzen Lageplan gibt schon der Start des Subagenten mit
    if len(pfade) > HOECHSTENS:
        return None  # shortcut: der Index ist eine JSON-Datei, die jeder Start ganz lädt, darüber eine Datenbank
    gelesen = lies(projekt, pfade, mit_inhalt=True, index=index_datei(projekt), bis=time.monotonic() + ZEIT)
    if gelesen is None:
        return None  # lieber ohne Lageplan als ins Zeitlimit: Dann fielen auch Budget und Modellwahl aus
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
    for runde in range(JE_DATEI):  # reihum je Datei einen Namen mehr, bis der Platz verbraucht ist
        for pfad in pfade:
            if len(definiert[pfad]) > runde and gezeigt.get(pfad, 0) == runde:
                kosten = len(definiert[pfad][runde]) + (2 if runde else 3)  # ", " oder " ()"
                if kosten <= platz:
                    gezeigt[pfad] = runde + 1
                    platz -= kosten
    return "\n".join([kopf, *karte(pfade, definiert, gezeigt)])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows-Konsolen nutzen sonst cp1252 und verstümmeln Umlaute
    ordner = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(
        (zum_auftrag(ordner, sys.argv[2]) if len(sys.argv) > 2 else lageplan(ordner))
        or t(
            "Kein Lageplan: zu wenige Quelldateien, zu viele für die Grenze oder nichts, was zum Auftrag passt.",
            "No code map: too few source files, too many for the limit, or nothing that matches the brief.",
        )
    )
