"""Die Tests laufen ohne die Polier-Einstellungen der Person, die sie startet, und fest auf Deutsch.

Jede Testdatei importiert dieses Modul vor den Hooks. Ohne das erben die Tests Schalter aus der eigenen
settings.json: Mit POLIER_HANDWERKER=an scheiterten sieben Tests, die nichts mit dem Schalter zu tun haben.
"""

import os

for _name in [name for name in os.environ if name.startswith("POLIER_")]:
    del os.environ[_name]
os.environ.pop("CLAUDE_PLUGIN_DATA", None)  # sonst schriebe der Lageplan seinen Index in den echten Datenordner
os.environ["POLIER_SPRACHE"] = "de"  # die Tests vergleichen deutsche Texte, auch auf einem englischen System
