#!/usr/bin/env python3
"""Records a design decision or a confirmed rule in .polier/entscheidungen.md of the main checkout.

python entscheidung.py <project folder> --thema X --wahl Y [--gegen "A, B"] [--grund "…"]
python entscheidung.py <project folder> --regel "…"
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))
from entscheidungen import datei, lies  # noqa: E402
from sprache import t  # noqa: E402

VORSCHLAG_ALLE = 3  # decisions without a new rule in between


def zeile(text):
    return " ".join(text.split())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("projekt")
    for name in ("thema", "wahl", "gegen", "grund", "regel"):
        p.add_argument(f"--{name}", default="", type=zeile)
    a = p.parse_args()
    if not a.regel and not (a.thema and a.wahl):
        p.error(t("--thema und --wahl fehlen, oder --regel", "--thema and --wahl are missing, or --regel"))
    if not Path(a.projekt).is_dir():
        p.error(t(f"Ordner fehlt: {a.projekt}", f"folder is missing: {a.projekt}"))
    if a.regel:
        eintrag = f"- {t('Regel', 'Rule')}: {a.regel}"
    else:
        eintrag = f"- {time.strftime('%Y-%m-%d')} {a.thema}: **{a.wahl}**"
        eintrag += t(f" statt {a.gegen}", f" instead of {a.gegen}") if a.gegen else ""
        eintrag += f". {t('Grund', 'Why')}: {a.grund}" if a.grund else ""
    pfad = Path(datei(a.projekt))
    pfad.parent.mkdir(exist_ok=True)
    neu = not pfad.exists()
    with pfad.open("a", encoding="utf-8", newline="\n") as f:
        if neu:
            f.write(t("# Design-Entscheidungen\n\n", "# Design decisions\n\n"))
        f.write(eintrag + "\n")
    print(t(f"Festgehalten in {pfad}", f"Recorded in {pfad}"))
    seit = 0
    for z in lies(a.projekt):
        seit = 0 if z.startswith(("- Regel:", "- Rule:")) else seit + 1
    if seit and seit % VORSCHLAG_ALLE == 0:
        print(
            t(
                f"{seit} Entscheidungen ohne neue Regel: Zeigen zwei davon dasselbe Muster, schlag eine Regel vor.",
                f"{seit} decisions without a new rule: if at least two show the same pattern, propose a rule.",
            )
        )


if __name__ == "__main__":
    main()
