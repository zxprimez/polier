---
name: grundriss
description: Plan and testable criteria before building or changing something
---

# Grundriss (plan)

You settle an idea before anything is built. The result is `.polier/grundriss.md` (the plan), `.polier/abnahme.yaml` (commands that must be green) and `.polier/umfang.txt` (where the work happens). The acceptance hook runs exactly these commands before Claude may report "done", so the criteria must be genuinely checkable.

1. **Look at what exists.** If there already is a `.polier/grundriss.md`, read it and ask whether to extend or replace it. Read from `package.json`, `pyproject.toml`, `Makefile` or the README what is already there: language, framework, test commands. Ask nothing that is answered there.

2. **Draft first.** In one message, write a complete proposal with these six points, short and concrete:
   Goal (what, for whom) · Roles (who may do what) · Flows (steps, one error case each) · Rules (what must never happen) · Out of scope · Done (how to check it).
   If it is about existing code (bug, refactoring, extension), use the short form: Goal · Current (what happens today and where in the code; really read the files you name first, do not guess paths) · Target · Stays unchanged · Out of scope · Done. Template `vorlagen/aenderung.en.md`. For a bug, the task includes a test that shows it and is red before the fix. The existing tests for "Stays unchanged" belong in the acceptance check. Roles, flows and data are dropped.
   Mark every assumption with "(assumption)". End with at most three questions, only about what you cannot sensibly assume. If the idea shows no goal, ask only about that first.

   If the look or operation of a screen is open, do not settle it in text: the plan names the screens, and after the yes `/polier:varianten` comes first for each of them.

3. **Work in the answers.** Only follow up when an answer raises something new, then one question per message. Whatever stays open goes under "Open questions".

4. **Write.** First create the empty file `.polier/grundriss.entwurf`: as long as it exists, the acceptance hook waits, because nothing has been built yet. Then:
   - `.polier/grundriss.md` from `vorlagen/grundriss.en.md` in this skill folder. Only what the person said or confirmed. Delete sections without content, leave no placeholders.
   - `.polier/abnahme.yaml` from `vorlagen/abnahme.en.yaml`: only `name`, `befehl` and optionally `timeout`. Only commands that exist or that you set up in the same turn. Every rule and every flow needs a test that a criterion points to. If the test is missing, it is part of the task. A criterion that is always green is none.
   - `.polier/umfang.txt`: one pattern per line for the files and folders this plan touches, for example `src/`, `tests/`, `README.md`, `package*.json`. Wide enough for tests, configuration and docs, but not `*`. Polier asks before changes outside it. If the scope cannot be narrowed down, leave the file out.
   - Add these lines to `.gitignore`, so that logs stay out and the plan stays in:
     ```
     .polier/*
     !.polier/grundriss.md
     !.polier/abnahme.yaml
     !.polier/umfang.txt
     !.polier/skizze.json
     !.polier/kolonne.md
     !.polier/entscheidungen.md
     ```

5. **Check.** Run `python3 statik.py <project folder>` from the neighbouring folder `../statik/` (`python` on Windows) and fix what the script reports.

6. **Get confirmation.** At most ten lines: the goal in one sentence, the flows, the rules, the acceptance commands. Ask whether to build. After the yes, first delete `.polier/grundriss.entwurf`, then build.

No code before the yes. Never weaken criteria later to get them green: if the person wants to change them, the plan changes too. Example names are always neutral (Jane Doe).

If the person writes German, use the templates `vorlagen/grundriss.md` (short form: `vorlagen/aenderung.md`) and `vorlagen/abnahme.yaml`.

Answer and write in the person's language.
