"""The tests run without the Polier settings of the person who starts them, and always in German.

Every test file imports this module before the hooks. Without it, the tests inherit settings from that person's
settings.json: with POLIER_HANDWERKER=an, seven tests failed that have nothing to do with the setting.
"""

import os

for _name in [name for name in os.environ if name.startswith("POLIER_")]:
    del os.environ[_name]
os.environ.pop("CLAUDE_PLUGIN_DATA", None)  # otherwise the code map would write its index to the real data folder
os.environ["POLIER_SPRACHE"] = "de"  # the tests compare German texts, even on an English system
