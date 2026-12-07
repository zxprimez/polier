"""Polier-Belege: findet Aussagen in Claudes Schlussnachricht, für die es in der Sitzung keinen Beleg gibt.

Geprüft wird nur, was sich hart nachweisen lässt:
- "Tests/Lint/Build grün" braucht einen erfolgreichen passenden Befehl nach der letzten Dateiänderung;
  ohne Dateiänderung in der Sitzung wird das nicht geprüft
- "committet", "gepusht", "deployt" brauchen den passenden erfolgreichen Befehl in der Sitzung
- eine als angelegt genannte Datei muss existieren oder in der Sitzung geschrieben worden sein

Sätze mit Verneinung oder Bedingung ("nicht getestet", "sobald die Tests grün sind") zählen nicht als Behauptung.
Im Zweifel bleibt die Prüfung still: ein falscher Alarm kostet mehr Vertrauen als eine verpasste Aussage.
Nur Python-Standardbibliothek.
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
MAX_PROTOKOLL = 80 * 1024 * 1024  # größere Protokolle nicht lesen, dann lieber still bleiben
WORT = r"[^.!?\n]{0,40}"

VERNEINT = re.compile(
    r"\b(nicht|nichts|nie|niemals|kein\w*|ohne|statt|ungetestet|ungeprüft|fehlgeschlagen\w*|rot|scheiter\w*|fehl|offen"
    r"|übersprungen|nothing|none"
    # Pläne und Kriterien sind keine Erfolgsmeldung: "Fertig: python -m unittest ist grün (Annahme)"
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
    """Nur vollendete Aussagen zählen: "ist committet", "habe gepusht", "wurde deployt".

    Das Wort allein reicht nicht. In echten Sitzungen stand es fast immer in Sätzen über andere ("die andere
    Sitzung hat gepusht"), in Beschreibungen ("der Workflow veröffentlicht") oder in Code (committed = true).
    """
    return re.compile(
        rf"\b{HILFSVERB}\b[^.!?\n`]{{0,40}}\b(?:{partizip})\b|\b(?:{partizip})\b[^.!?\n`]{{0,12}}\b(?:ist|sind|wurde|wurden)\b",
        re.I,
    )


# (Name, Muster der Behauptung, Muster eines belegenden Befehls, muss nach der letzten Dateiänderung liegen)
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
# die Endung braucht einen Buchstaben: `release/4.20.0` und `v1.10.0` sind Zweige und Versionen, keine Dateien
DATEINAME = re.compile(r"`([\w./\\-]+\.(?=\d*[A-Za-z])[A-Za-z0-9]{1,6})`")
ALLE_BEHAUPTUNGEN = re.compile("|".join([a[1].pattern for a in ARTEN] + [ANGELEGT.pattern]), re.I)


def saetze(text):
    """Die Sätze der Nachricht ohne Codeblöcke und Zitate, denn dort stehen Beispiele, keine Aussagen."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith(">"))
    # Kein Schnitt am Doppelpunkt: "Abnahmekriterium: Tests grün" muss ein Satz bleiben
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s.strip()]


def code_aenderung(datei, cwd):
    """True, wenn das Schreiben dieser Datei einen früheren Testlauf entwertet.

    Notizen, Doku und Dateien außerhalb des Projekts tun das nicht: Sitzungen enden oft damit, dass nach den
    Tests noch ein Protokoll oder ein Changelog geschrieben wird.
    """
    pfad = datei.replace("\\", "/").lower()
    if pfad.endswith(DOKU_ENDUNGEN) or "/.polier/" in pfad or "/memory/" in pfad:
        return False
    wurzel = str(cwd or "").replace("\\", "/").lower().rstrip("/")
    absolut = pfad.startswith("/") or pfad[1:3] == ":/"
    return not (wurzel and absolut and not pfad.startswith(wurzel + "/"))


def lies_protokoll(pfad):
    """Was in der Sitzung geschah: (Befehle als (Position, Text, erfolgreich), Position der letzten
    Dateiänderung, Position des letzten Subagenten, geschriebene Dateien). None, wenn nicht lesbar."""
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
            return True  # zu groß zum Suchen: im Zweifel still bleiben
    return False


def pruefe(nachricht, protokoll_pfad, projekt, cwd=None, abnahme_gruen=False):
    """Gibt [(Art, Satz, was fehlt, Schwere)] zurück für jede Aussage ohne Beleg.

    Schwere FEHLT: in der ganzen Sitzung gibt es keinen Beleg. VERALTET: es gab einen, aber vor der letzten
    Code-Änderung. Das zweite kann auch ein Testlauf im Hintergrund sein, den das Protokoll nicht zeigt.
    """
    if not isinstance(nachricht, str) or not ALLE_BEHAUPTUNGEN.search(nachricht):
        return []
    protokoll = lies_protokoll(protokoll_pfad)
    if protokoll is None:
        return []
    return bewerte(nachricht, protokoll, projekt, cwd, abnahme_gruen)


def bewerte(nachricht, protokoll, projekt, cwd=None, abnahme_gruen=False, dateien=True):
    """Wie pruefe(), aber mit schon gelesenem Protokoll. Die Rückschau nutzt das für alte Sitzungen."""
    befehle, letzte_aenderung, letzter_agent, geschrieben = protokoll
    funde, erledigt = [], set()
    for satz in saetze(nachricht):
        if VERNEINT.search(satz):
            continue
        for name, behauptung, beleg, frisch in ARTEN:
            if name in erledigt or not behauptung.search(satz):
                continue
            if frisch and (abnahme_gruen or letzter_agent > letzte_aenderung or letzte_aenderung < 0):
                # Die Abnahme hat es gerade geprüft, ein Subagent kann es geprüft haben, oder in der Sitzung
                # wurde gar nichts geändert: dann ist der Satz fast immer ein Plan und keine Erfolgsmeldung.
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
