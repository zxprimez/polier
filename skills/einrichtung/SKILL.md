---
name: einrichtung
description: Shows and sets Polier settings
disable-model-invocation: true
argument-hint: "[NAME=value]"
---

# Einrichtung (setup)

Run `python3 einrichtung.py $ARGUMENTS` from this skill folder (`python` on Windows) and repeat the output unchanged.

- Without arguments this is the overview. Add nothing to it.
- With `NAME=value` this is the preview, nothing has been written yet. Ask once whether the change should be made. Only after a yes, run the same call with `--schreiben` and again repeat only the output.
- If the script reports that a setting loosens a check, do not set it, not by any other route either. Give the person the command from the output so that they can run it in a terminal themselves.

Never change `settings.json` yourself with Edit, Write or the shell: the script backs up the file and leaves everything else untouched.

Answer and write in the person's language.
