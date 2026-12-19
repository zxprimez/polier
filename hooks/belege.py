"""Polier evidence check (Belege): finds claims in Claude's final message that nothing in the session backs up.

Only what can be firmly proven is checked:
- "tests/lint/build green" needs a successful matching command after the last file change;
  without a file change in the session this is not checked
- "committed", "pushed", "deployed" need the matching successful command in the session
- a file named as created must exist or have been written in the session

Sentences with a negation or condition ("not tested", "once the tests are green") do not count as a claim.
When in doubt the check stays silent: a false alarm costs more trust than a missed claim.
Python standard library only.
"""

import json
import os
import re

from sprache import t

DATEIWERKZEUGE = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELLWERKZEUGE = {"Bash", "PowerShell"}
AGENTWERKZEUGE = {"Agent", "Task"}
FEHLT, VERALTET = "fehlt", "veraltet"
DOKU_ENDUNGEN = (".md", ".mdx", ".txt", ".rst", ".log", ".jsonl", ".csv")
MAX_PROTOKOLL = 80 * 1024 * 1024  # do not read larger transcripts, better stay silent then
WORT = r"[^.!?\n]{0,40}"

VERNEINT = re.compile(
    r"\b(nicht|nichts|nie|niemals|kein\w*|ohne|statt|ungetestet|ungeprüft|fehlgeschlagen\w*|rot|scheiter\w*|fehl|offen"
    r"|übersprungen|nothing|none"
    # Plans and criteria are not a success report: "Fertig: python -m unittest ist grün (Annahme)"
    r"|annahme|vorschlag\w*|\w*kriteri\w*|geplant"
    r"|wird|werde\w*|werden|will|entwurf|ziel|muss|müssen|fertig ist es|fertig, wenn|must"
    r"|unklar|soll\w*|müsste\w*|würde\w*|könnte\w*|falls|wenn|sobald|damit|bevor|bis|erst|noch|vermutlich"
    r"|wahrscheinlich|not|never|no|without|failed|failing|untested|skipped|should|would|could|if|once|until"
    r"|before|todo|pending|expected|erwartet)\b|n't",
    re.I,
)
GRUEN = (
    r"(?:grün|bestanden|bestehen|erfolgreich|fehlerfrei|sauber|durchgelaufen|laufen durch|läuft durch"
    r"|green|clean|pass(?:ed|es|ing)?|succe\w+)"
)

HILFSVERB = r"(?:ist|sind|wurde|wurden|habe|hab|haben|is|are|was|were|i|i've|we|we've|have)"


def vollendet(partizip):
    """Only completed statements count: "ist committet", "habe gepusht", "wurde deployt".

    The word alone is not enough. In real sessions it was almost always in sentences about others ("die andere
    Sitzung hat gepusht"), in descriptions ("der Workflow veröffentlicht") or in code (committed = true).
    """
    return re.compile(
        rf"\b{HILFSVERB}\b[^.!?\n`]{{0,40}}\b(?:{partizip})\b|\b(?:{partizip})\b[^.!?\n`]{{0,12}}\b(?:ist|sind|wurde|wurden)\b",
        re.I,
    )


# (name, pattern of the claim, pattern of a command that proves it, must come after the last file change)
ARTEN = [
    (
        "Tests",
        re.compile(rf"\btests?\b{WORT}\b{GRUEN}\b|\b{GRUEN}\b[^.!?\n]{{0,25}}\btests?\b", re.I),
        re.compile(
            r"\b(pytest|unittest|vitest|jest|mocha|phpunit|rspec|playwright|tox|nox|ctest|tests?|check|spec)\b", re.I
        ),
        True,
    ),
    (
        "Lint",
        re.compile(rf"\blint\w*\b{WORT}\b{GRUEN}\b|\bkeine lint-?fehler\b", re.I),
        re.compile(r"\b(lint\w*|ruff|eslint|flake8|pylint|biome|prettier|clippy|stylelint|mypy|tsc|check)\b", re.I),
        True,
    ),
    (
        "Build",
        re.compile(rf"\bbuild\b{WORT}\b{GRUEN}\b|\bbaut\b[^.!?\n]{{0,20}}\b{GRUEN}\b", re.I),
        re.compile(r"\b(build|tsc|compile|cargo|make|gradle\w*|mvn|dotnet|webpack|vite|next|check)\b", re.I),
        True,
    ),
    ("Commit", vollendet("committet|commitet|committed|eingecheckt"), re.compile(r"\bgit\b.*\bcommit\b"), False),
    (
        "Push",
        vollendet("gepusht|gepushed|pushed"),
        re.compile(r"\bgit\b.*\bpush\b|\bgh\s+pr\s+(create|merge)\b"),
        False,
    ),
    (
        "Deploy",
        vollendet("deployt|deployed|ausgerollt|veröffentlicht|published|released"),
        re.compile(r"deploy|publish|release|\b(scp|rsync|ssh|vercel|netlify|firebase|kubectl|terraform|helm)\b", re.I),
        False,
    ),
]
ANGELEGT = re.compile(r"\b(angelegt|erstellt|geschrieben|hinzugefügt|created|added|wrote)\b", re.I)
# the extension needs a letter: `release/4.20.0` and `v1.10.0` are branches and versions, not files
DATEINAME = re.compile(r"`([\w./\\-]+\.(?=\d*[A-Za-z])[A-Za-z0-9]{1,6})`")
ALLE_BEHAUPTUNGEN = re.compile("|".join([a[1].pattern for a in ARTEN] + [ANGELEGT.pattern]), re.I)


def saetze(text):
    """The sentences of the message without code blocks and quotes, because those hold examples, not claims."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith(">"))
    # No split at the colon: "Abnahmekriterium: Tests grün" has to stay one sentence
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s.strip()]


def code_aenderung(datei, cwd):
    """True if writing this file invalidates an earlier test run.

    Notes, docs and files outside the project do not: sessions often end with a log or a changelog being written
    after the tests.
    """
    pfad = datei.replace("\\", "/").lower()
    if pfad.endswith(DOKU_ENDUNGEN) or "/.polier/" in pfad or "/memory/" in pfad:
        return False
    wurzel = str(cwd or "").replace("\\", "/").lower().rstrip("/")
    absolut = pfad.startswith("/") or pfad[1:3] == ":/"
    return not (wurzel and absolut and not pfad.startswith(wurzel + "/"))


def lies_protokoll(pfad):
    """What happened in the session: (commands as (position, text, successful), position of the last
    file change, position of the last subagent, written files). None if not readable."""
    try:
        if not pfad or os.path.getsize(pfad) > MAX_PROTOKOLL:
            return None
        offen, befehle, geschrieben = {}, [], []
        letzte_aenderung = letzter_agent = -1
        with open(pfad, "rb") as f:
            for position, zeile in enumerate(f):
                if b'"tool_use"' not in zeile and b'"tool_result"' not in zeile:
                    continue
                try:
                    eintrag = json.loads(zeile)
                    inhalt = (eintrag.get("message") or {}).get("content")
                except (ValueError, AttributeError):
                    continue
                for teil in inhalt if isinstance(inhalt, list) else []:
                    if not isinstance(teil, dict):
                        continue
                    name, eingabe = teil.get("name"), teil.get("input")
                    eingabe = eingabe if isinstance(eingabe, dict) else {}
                    if teil.get("type") == "tool_use" and name in SHELLWERKZEUGE:
                        offen[teil.get("id")] = len(befehle)
                        befehle.append([position, str(eingabe.get("command", "")), True])
                    elif teil.get("type") == "tool_use" and name in DATEIWERKZEUGE:
                        datei = str(eingabe.get("file_path") or eingabe.get("notebook_path") or "")
                        geschrieben.append(datei)
                        if code_aenderung(datei, eintrag.get("cwd")):
                            letzte_aenderung = position
                    elif teil.get("type") == "tool_use" and name in AGENTWERKZEUGE:
                        letzter_agent = position
                    elif teil.get("type") == "tool_result" and teil.get("tool_use_id") in offen:
                        befehle[offen[teil["tool_use_id"]]][2] = not teil.get("is_error")
        return befehle, letzte_aenderung, letzter_agent, geschrieben
    except OSError:
        return None


def _datei_bekannt(name, ordner, geschrieben):
    name = name.replace("\\", "/")
    if any(os.path.exists(os.path.join(o, name)) for o in ordner):
        return True
    kurz = name.rsplit("/", 1)[-1]
    if any(g.replace("\\", "/").endswith(kurz) for g in geschrieben):
        return True
    if "/" in name:
        return False
    gesehen = 0
    for _wurzel, unterordner, dateien in os.walk(ordner[0]):
        unterordner[:] = [u for u in unterordner if not u.startswith(".") and u != "node_modules"]
        if kurz in dateien:
            return True
        gesehen += len(dateien)
        if gesehen > 5000:
            return True  # too large to search: when in doubt, stay silent
    return False


def pruefe(nachricht, protokoll_pfad, projekt, cwd=None, abnahme_gruen=False):
    """Returns [(kind, sentence, what is missing, severity)] for every claim without evidence.

    Severity FEHLT: there is no evidence in the whole session. VERALTET: there was some, but before the last
    code change. The latter can also be a test run in the background that the transcript does not show.
    """
    if not isinstance(nachricht, str) or not ALLE_BEHAUPTUNGEN.search(nachricht):
        return []
    protokoll = lies_protokoll(protokoll_pfad)
    if protokoll is None:
        return []
    return bewerte(nachricht, protokoll, projekt, cwd, abnahme_gruen)


def bewerte(nachricht, protokoll, projekt, cwd=None, abnahme_gruen=False, dateien=True):
    """Like pruefe(), but with a transcript that is already read. rueckschau.py uses it for old sessions."""
    befehle, letzte_aenderung, letzter_agent, geschrieben = protokoll
    funde, erledigt = [], set()
    for satz in saetze(nachricht):
        if VERNEINT.search(satz):
            continue
        for name, behauptung, beleg, frisch in ARTEN:
            if name in erledigt or not behauptung.search(satz):
                continue
            if frisch and (abnahme_gruen or letzter_agent > letzte_aenderung or letzte_aenderung < 0):
                # The acceptance check has just verified it, a subagent may have verified it, or nothing at all was
                # changed in the session: then the sentence is almost always a plan and not a success report.
                continue
            passend = [position for position, befehl, ok in befehle if ok and beleg.search(befehl)]
            if any(position > (letzte_aenderung if frisch else -1) for position in passend):
                continue
            if passend:
                grund = t(
                    "der passende Befehl lief vor der letzten Code-Änderung",
                    "the matching command ran before the last code change",
                )
                funde.append((name, satz[:200], grund, VERALTET))
            else:
                grund = t(
                    "kein erfolgreicher passender Befehl in dieser Sitzung",
                    "no successful matching command in this session",
                )
                funde.append((name, satz[:200], grund, FEHLT))
            erledigt.add(name)
        if dateien and "Datei" not in erledigt and ANGELEGT.search(satz):
            ordner = [o for o in (projekt, cwd) if o]
            fehlend = [d for d in DATEINAME.findall(satz) if not _datei_bekannt(d, ordner, geschrieben)]
            if fehlend:
                grund = t(
                    f"{fehlend[0]} existiert nicht und wurde nicht geschrieben",
                    f"{fehlend[0]} does not exist and was not written",
                )
                funde.append(("Datei", satz[:200], grund, FEHLT))
                erledigt.add("Datei")
    return funde
