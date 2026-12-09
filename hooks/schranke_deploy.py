"""Polier-Schranke "Deploy": fragt nach, bevor etwas auf fremde Rechner oder in Produktion geht."""

import os
import re

from befehl import basis, git_unterbefehl, ohne_runner, trockenlauf
from sprache import t as _t

NAME = "Deploy"
NAME_EN = "Deploy"
URTEIL = "ask"
AUSWEG = _t(
    "Nur nach ausdrücklicher Freigabe durch den Nutzer ausführen; "
    "zum Testen eine Vorschau- oder Staging-Umgebung nutzen.",
    "Run only after the user has explicitly approved it; use a preview or staging environment for testing.",
)

ALIASE = {"netlify-cli": "netlify", "firebase-tools": "firebase"}
PROD_REMOTES = {"heroku", "dokku", "production", "prod", "live"}
SSH_MIT_WERT = set("BbcDEeFIiJLlmOoPpQRSWw")
# scp und rsync: Optionen, deren nächstes Wort ein Wert und kein Pfad ist
KOPIE_MIT_WERT = set(
    "-P -i -o -F -c -l -J -S -e -f -T -B -M --rsh --exclude --include --exclude-from --include-from --files-from "
    "--filter --chmod --chown --rsync-path --port --password-file --log-file --link-dest --compare-dest "
    "--copy-dest --backup-dir --partial-dir --temp-dir --bwlimit --timeout --max-size --min-size --suffix".split()
)
SCRIPT_RUNNER = {"npm", "pnpm", "yarn", "bun"}
ZIEL_RUNNER = {"make", "just", "task", "mage"}
HEIKLE_NAMEN = re.compile(r"deploy|release|publish", re.I)

# Programm -> Unterbefehle, die veröffentlichen oder Produktion ändern
UNTERBEFEHLE = {
    "firebase": {"deploy"},
    "fly": {"deploy"},
    "flyctl": {"deploy"},
    "wrangler": {"deploy", "publish"},
    "railway": {"up", "deploy"},
    "serverless": {"deploy"},
    "sls": {"deploy"},
    "cdk": {"deploy", "destroy"},
    "terraform": {"apply", "destroy"},
    "tofu": {"apply", "destroy"},
    "pulumi": {"up", "destroy"},
    "kubectl": {"apply", "delete", "replace", "rollout", "scale", "patch", "edit", "create", "set"},
    "helm": {"install", "upgrade", "uninstall", "rollback", "delete"},
    "eb": {"deploy"},
    "kamal": {"deploy", "rollback"},
    "cap": {"deploy"},
    "dep": {"deploy"},
    "gcloud": {"deploy"},
    "az": {"deploy"},
    "npm": {"publish"},
    "pnpm": {"publish"},
    "yarn": {"publish"},
    "bun": {"publish"},
    "cargo": {"publish"},
    "twine": {"upload"},
    "gem": {"push"},
    "poetry": {"publish"},
    "uv": {"publish"},
    "flit": {"publish"},
    "hatch": {"publish"},
    "dotnet": {"push"},
    "docker": {"push", "deploy"},
    "podman": {"push"},
    "eas": {"submit"},
    "fastlane": {"deliver", "supply", "pilot", "release", "upload_to_app_store", "upload_to_play_store"},
}


def _entfernt(arg):
    """host:pfad oder user@host:pfad, aber kein Laufwerk wie C:/."""
    if arg.startswith(("rsync://", "ssh://", "sftp://")):
        return True
    return bool(re.match(r"^(?:[\w.-]+@)?[\w.-]{2,}:", arg))


def _vertraut(p, args):
    """True, wenn jeder Zielrechner in POLIER_VERTRAUTE_HOSTS steht (Komma-Liste, z. B. der eigene Server)."""
    vertraut = {h.strip().lower() for h in os.environ.get("POLIER_VERTRAUTE_HOSTS", "").split(",") if h.strip()}
    if not vertraut:
        return False
    if p in ("scp", "rsync"):
        ziele = [a for a in args if _entfernt(a)]
    else:
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if len(args[i]) == 2 and args[i][1] in SSH_MIT_WERT else 1
        ziele = args[i : i + 1]
    hosts = {re.sub(r"^\w+://", "", z).split("@")[-1].split(":")[0].lower() for z in ziele}
    return bool(hosts) and hosts <= vertraut


def _freigegeben(p, al):
    """True, wenn der Befehl in POLIER_FREIGEGEBEN steht, etwa "gh release create, npm publish".

    Ein Eintrag braucht Programm und Unterbefehl: ein Programmname allein gäbe alles frei, was es kann.
    """
    w = [a for a in al if not a.startswith("-")]
    for eintrag in os.environ.get("POLIER_FREIGEGEBEN", "").lower().split(","):
        prog, sub = eintrag.split()[:1], eintrag.split()[1:]
        # am Stück, aber nicht zwingend vorn: vor dem Unterbefehl kann der Wert einer Option stehen (--repo x)
        if sub and prog == [p] and any(w[i : i + len(sub)] == sub for i in range(len(w))):
            return True
    return False


def _ssh_befehl(args):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if len(args[i]) == 2 and args[i][1] in SSH_MIT_WERT else 1
    return len(args) > i + 1


def _kopieziel(args):
    """Das letzte Pfad-Argument von scp oder rsync, also das Ziel; Optionen dürfen auch dahinter stehen."""
    # shortcut: unbekannte Optionen mit getrenntem Wert verschieben das Ziel; KOPIE_MIT_WERT ergänzen, wenn das auffällt
    pfade, i = [], 0
    while i < len(args):
        if args[i].startswith("-"):
            i += 2 if args[i] in KOPIE_MIT_WERT else 1
        else:
            pfade.append(args[i])
            i += 1
    return pfade[-1] if len(pfade) > 1 else ""


def _s3_schreibt(al):
    """aws s3: True, wenn in einen Bucket geschrieben oder dort gelöscht wird. Herunterladen bleibt frei."""
    if "s3" not in al:
        return False
    sub = next((a for a in al[al.index("s3") + 1 :] if not a.startswith("-")), "")
    if sub in ("rm", "rb", "mv"):
        return True
    urls = [i for i, a in enumerate(al) if a.startswith("s3://")]
    if sub not in ("cp", "sync") or not urls:
        return False
    # Beim Herunterladen folgt auf die eine s3-Adresse das lokale Ziel
    folgt = al[urls[0] + 1 : urls[0] + 2]
    return len(urls) > 1 or not folgt or folgt[0].startswith("-")


def _gh(al):
    """gh: Release, öffentlich machen, auf GitHub löschen oder einen Deploy-Workflow starten."""
    w = [a for a in al if not a.startswith("-")]
    befehl = " ".join(w[:2])
    if "release" in al and "create" in al:
        return _t("gh release create veröffentlicht ein Release", "gh release create publishes a release")
    oeffentlich = "--public" in al or "--visibility=public" in al or ("--visibility" in al and "public" in w)
    if befehl in ("repo edit", "repo create", "gist create") and (
        oeffentlich or befehl == "gist create" and "-p" in al
    ):
        return _t(f"gh {befehl} macht etwas öffentlich", f"gh {befehl} makes something public")
    # Einen Zweig per API löschen ist wie git push --delete und bleibt frei
    zweig = any("/git/refs/heads/" in a for a in al)
    if not zweig and (w[1:2] in (["delete"], ["delete-asset"]) or (w[:1] == ["api"] and "delete" in al)):
        return _t(f"gh {befehl} löscht auf GitHub", f"gh {befehl} deletes on GitHub")
    if befehl == "workflow run" and HEIKLE_NAMEN.search(" ".join(w[2:3])):  # nur der Name, nicht -f-Werte
        return _t(
            "gh workflow run startet einen Deploy- oder Release-Workflow",
            "gh workflow run starts a deploy or release workflow",
        )
    return None


def _skriptname(p, al):
    if p in SCRIPT_RUNNER and al:
        if al[0] in ("run", "run-script") and len(al) > 1:
            return al[1]
        if p in ("yarn", "bun") and not al[0].startswith("-"):
            return al[0]
    if p in ZIEL_RUNNER:
        return " ".join(a for a in al if not a.startswith("-"))
    return ""


def pruefe_teil(teil):
    w = ohne_runner(teil.woerter or [])
    if not w:
        return None
    p, args = basis(w[0]), w[1:]
    p = ALIASE.get(p.split("@")[0], p.split("@")[0]) if not p.startswith("@") else p  # vercel@latest
    al = [a.lower() for a in args]
    if trockenlauf(al) or _freigegeben(p, al):
        return None
    if p in ("ssh", "scp", "rsync", "sftp") and _vertraut(p, args):
        return None
    if p in ("scp", "rsync") and _entfernt(_kopieziel(args)):
        return _t(f"{p} überträgt Dateien auf einen anderen Rechner", f"{p} copies files to another machine")
    if p == "sftp":
        return _t("sftp überträgt Dateien auf einen anderen Rechner", "sftp copies files to another machine")
    if p == "ssh" and _ssh_befehl(args):
        return _t("ssh führt einen Befehl auf einem anderen Rechner aus", "ssh runs a command on another machine")
    if p == "git":
        sub, rest, _ = git_unterbefehl(w, "")
        ziel = next((a for a in rest if not a.startswith("-")), "")
        if sub == "push" and ziel.lower() in PROD_REMOTES:
            return _t(f"git push auf das Remote {ziel} veröffentlicht", f"git push to the remote {ziel} publishes")
        return None
    if p == "vercel" and ({"--prod", "--production"} & set(al) or al[:1] in (["promote"], ["rollback"])):
        return _t("vercel veröffentlicht in Produktion", "vercel deploys to production")
    if p == "netlify" and "deploy" in al and {"--prod", "-p"} & set(al):
        return _t("netlify veröffentlicht in Produktion", "netlify deploys to production")
    if p == "aws" and ("deploy" in al or _s3_schreibt(al)):
        return _t(
            "aws lädt in die Cloud hoch, löscht dort oder deployt", "aws uploads to the cloud, deletes there or deploys"
        )
    if p == "gh":
        return _gh(al)
    if p in ("docker", "podman") and ("--push" in al or any("type=registry" in a for a in al)):
        return _t(f"{p} lädt das gebaute Image in eine Registry", f"{p} pushes the built image to a registry")
    if p == "ansible-playbook":
        return _t("ansible-playbook verändert entfernte Rechner", "ansible-playbook changes remote machines")
    if p in UNTERBEFEHLE and UNTERBEFEHLE[p] & set(al):
        befehl = f"{p} {sorted(UNTERBEFEHLE[p] & set(al))[0]}"
        return _t(f"{befehl} veröffentlicht oder ändert Produktion", f"{befehl} publishes or changes production")
    name = _skriptname(p, al)
    if name and HEIKLE_NAMEN.search(name):
        return _t(
            f"{p} {name} startet ein Deploy- oder Release-Skript", f"{p} {name} starts a deploy or release script"
        )
    return None
