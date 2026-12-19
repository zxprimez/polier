---
name: skizze
description: Clickable flow as HTML from the plan
disable-model-invocation: true
---

# Skizze (sketch)

The person should click through their idea in the browser and see gaps before anything is built. You only describe the flows as JSON. A script builds the HTML, do not write it yourself.

1. Read `.polier/grundriss.md`. If it is missing, suggest `/polier:grundriss` and stop.
2. Write `.polier/skizze.json` in this format. The keys are fixed, the values are in the person's language:

```json
{"projekt": "Name", "ablaeufe": [{"name": "Flow", "rolle": "Role", "schritte": [
  {"titel": "What the person sees", "text": "optional", "felder": [{"name": "Field", "wert": "Example"}],
   "aktion": "Verb of the action", "regel": "optional",
   "fehler": [{"aktion": "What triggers the error", "titel": "What went wrong", "meldung": "Text with a way out"}]}]}]}
```

   - One entry per flow in the plan, one screen per step, one `fehler` per error case, at the step where it occurs.
   - `aktion` is the label of the button to the next step: the verb of the action ("Create account"), not "Next".
   - `regel` only where a rule from the plan applies.
   - Real fields and example values that fit the project. Names are always neutral (Jane Doe, John Doe).
   - Only what is in the plan. If something is missing there, do not fill it in silently.
3. Run `python3 skizze.py <project folder>` from this skill folder (`python` on Windows). If the script reports gaps, fix them in the JSON and run it again.
4. Answer in at most five lines: the path to `.polier/skizze.html`, what the script's summary says, and as questions the gaps you noticed in the plan (a flow without an end, an error case without a way out, a missing role). Whatever the person then names goes into the plan first, then into the sketch.

Answer and write in the person's language.
