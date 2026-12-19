"""Polier gate "Geheimnisse" (secrets): stops git commit when keys or key files would be included."""

import os
import re

from befehl import git, git_unterbefehl
from sprache import t as _t

NAME = "Geheimnisse"
NAME_EN = "Secrets"
URTEIL = "deny"
AUSWEG = _t(
    "Schlüssel in eine .env auslagern, die in .gitignore steht, die Datei mit 'git restore --staged <datei>' "
    "aus dem Commit nehmen und einen schon geleakten Schlüssel beim Anbieter sperren.",
    "Move the key into a .env listed in .gitignore, take the file out of the commit with "
    "'git restore --staged <file>', and revoke a key that has already leaked with its provider.",
)

MUSTER = [
    (
        _t("OpenAI- oder Anthropic-Schlüssel", "OpenAI or Anthropic key"),
        re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"),
    ),
    (_t("AWS-Zugangsschlüssel", "AWS access key"), re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (_t("privater Schlüssel", "private key"), re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (_t("GitHub-Token", "GitHub token"), re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})")),
    (_t("GitLab-Token", "GitLab token"), re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    (_t("Slack-Token", "Slack token"), re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    (_t("Google-API-Schlüssel", "Google API key"), re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (_t("Stripe-Live-Schlüssel", "Stripe live key"), re.compile(r"\b[rs]k_live_[0-9A-Za-z]{20,}")),
    (_t("npm-Token", "npm token"), re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
]
VORLAGEN = (".example", ".sample", ".template", ".dist", ".defaults")
SCHLUESSELDATEIEN = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".netrc", ".pypirc"}
SCHLUESSELENDUNGEN = (".key", ".p12", ".pfx", ".jks", ".keystore")
MAX_DATEIEN = 200
MAX_GROESSE = 1024 * 1024


def heikle_datei(pfad):
    name = pfad.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name == ".env" or (name.startswith(".env.") and not name.endswith(VORLAGEN)):
        return _t(".env-Datei", ".env file")
    if name in SCHLUESSELDATEIEN or name.endswith(SCHLUESSELENDUNGEN):
        return _t("Schlüsseldatei", "key file")
    return None


def _git(cwd, *args):
    code, ausgabe = git(cwd, *args)
    return ausgabe if code == 0 else ""


def _neue_zeilen(diff):
    """(file, line) for every added line of a diff."""
    datei = ""
    for zeile in diff.splitlines():
        if zeile.startswith("+++ "):
            datei = zeile[4:].removeprefix("b/")
        elif zeile.startswith("+"):
            yield datei, zeile[1:]


def _lies(pfad):
    try:
        if os.path.getsize(pfad) > MAX_GROESSE:
            return ""
        with open(pfad, "rb") as f:
            daten = f.read()
    except OSError:
        return ""
    return "" if b"\0" in daten else daten.decode("utf-8", "replace")


def _scanne(cwd, getrackt, neue_dateien, erzwungen=()):
    """Searches everything the commit would include for keys."""
    namen = _git(cwd, "diff", "--cached", "--name-only", "-z").split("\0")
    zeilen = list(_neue_zeilen(_git(cwd, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff")))
    if getrackt:
        namen += _git(cwd, "diff", "--name-only", "-z").split("\0")
        zeilen += _neue_zeilen(_git(cwd, "diff", "-U0", "--no-color", "--no-ext-diff"))
    if neue_dateien:
        for name in _git(cwd, "ls-files", "--others", "--exclude-standard", "-z").split("\0")[:MAX_DATEIEN]:
            if name:
                namen.append(name)
                zeilen += [(name, z) for z in _lies(os.path.join(cwd, name)).splitlines()]
    for name in erzwungen:  # git add -f also includes files that Git otherwise ignores
        namen.append(name)
        zeilen += [(name, z) for z in _lies(os.path.join(cwd, name)).splitlines()]
    for name in namen:
        art = name and heikle_datei(name)
        if art:
            return _t(f"{art} {name} soll in den Commit", f"{art} {name} is about to be committed")
    for datei, zeile in zeilen:
        for art, muster in MUSTER:
            if muster.search(zeile):
                return _t(f"{art} in {datei or 'den neuen Zeilen'}", f"{art} in {datei or 'the new lines'}")
    return None


def pruefe_alle(teile, kontext):
    add_gesehen, erzwungen = False, []
    for t in teile:
        if t.prog != "git" or not t.woerter:
            continue
        sub, rest, cwd = git_unterbefehl(t.woerter, t.cwd)
        if sub in ("add", "stage"):
            add_gesehen = True
            if "--force" in rest or any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a) for a in rest):
                erzwungen += [a for a in rest if not a.startswith("-")]
        elif sub == "commit":
            alles = "--all" in rest or any(re.fullmatch(r"-[a-zA-Z]*a[a-zA-Z]*", a) for a in rest)
            # git commit -m x app.py takes the current state of the named files, even without git add
            pfade = any(not a.startswith("-") and os.path.lexists(os.path.join(cwd, a)) for a in rest)
            grund = _scanne(cwd, add_gesehen or alles or pfade, add_gesehen, erzwungen)
            if grund:
                return grund
    return None
