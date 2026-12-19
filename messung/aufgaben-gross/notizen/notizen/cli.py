"""Command line: python -m notizen.cli <datei> liste"""

import argparse
import sys

from notizen.ablage import lade
from notizen.ausgabe import zeile


def main(argv=None, aus=None) -> int:
    aus = aus or sys.stdout
    parser = argparse.ArgumentParser(prog="notizen")
    parser.add_argument("datei")
    unter = parser.add_subparsers(dest="befehl", required=True)
    unter.add_parser("liste")
    args = parser.parse_args(argv)
    for notiz in lade(args.datei):
        print(zeile(notiz), file=aus)
    return 0


if __name__ == "__main__":
    sys.exit(main())
