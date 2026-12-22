# Polier

Claude Code plugin: plan (Grundriss), command guard (Bauaufsicht: hooks that stop commands which would lose work) and acceptance check (Abnahme: a Stop hook checks criteria).

## Commands

```bash
python -m ruff check .                 # lint
python -m ruff format --check .        # format
python -m unittest discover -s tests   # tests, including all case collections (about 5 minutes on Windows)
python -m unittest test_bauaufsicht -k faelle_deploy   # in tests/: one collection, modules and collections can run at the same time
claude --plugin-dir .                  # try the plugin in a real session
claude plugin validate .               # check manifest, hooks and skills
python messung/rueckschau.py           # run the gates over your own command history
python messung/betrieb.py              # evaluate the Polier logs of all projects, outcome of questions and hook duration
python messung/grundlast.py            # break down the first request of real sessions by origin: what does each plugin cost per request
python hooks/stand.py .                # show the project status Claude would get at session start
python hooks/lageplan.py .             # show the code map Claude and subagents would get
python hooks/lageplan.py . "task"      # show the selection a subagent would get for this task
```

Lint, format and tests must be green before anything goes to `main`.

## Structure

- `hooks/hooks.json`: wires up `SessionStart`, `SubagentStart`, `PreToolUse` (Bash/PowerShell, Edit/Write and Agent/Task), `PreCompact` and `Stop`.
- `hooks/start.sh`: starts every hook (`start.sh <hook> <seconds>`). Looks for a Python that really runs, remembers it in `CLAUDE_PLUGIN_DATA`, limits its time. If Python does not start: work goes on, the person gets a `systemMessage`, the command guard asks on risky words only (`ohne_python`), new attempt after two minutes. The timeout in `hooks.json` must be at least 10 seconds above the one passed here, `test_start.py` checks that.
- `hooks/bauaufsicht.py`: entry point for Bash and PowerShell. Asks all gates, picks the most severe verdict, writes the Polier log, knows `POLIER_MODUS`.
- `hooks/befehl.py`: splits commands into `Teil`e (parts) and embedded `Code`, also from `$(...)`, `bash -c`, scripts, heredocs and PowerShell here-strings. Resolves variables from the same line and writes out loops over a fixed list (`entrolle`). Committed, unchanged scripts are not searched.
- `hooks/schranke_*.py` (gates): each has `NAME`, `URTEIL` (default verdict), `AUSWEG` (safe alternative) and one or more of `pruefe_teil(teil)`, `pruefe_code(code)`, `pruefe_alle(teile, kontext)`. Return value: `None`, a reason (gets the default verdict) or `(verdict, reason)`.
- `hooks/schranke_loeschen.py`: judges by whether unsaved work would be lost (`bewerte_ziel`), not by the shape of the command. Code that only deletes its own `mkdtemp` folder passes (`_nur_eigener_temp`).
- `hooks/schranke_deploy.py`: asks before publishing and before foreign hosts. Exceptions only through the environment: `POLIER_VERTRAUTE_HOSTS` (`_vertraut`) and `POLIER_FREIGEGEBEN` (`_freigegeben`, always program plus subcommand).
- `hooks/schranke_pakete.py`: asks on `npm install x`, `pip install x` and relatives when `x` is neither in the project's manifest or lockfile (`_deklariert`) nor in `BEKANNT` or under `SCOPES`. No network. New names in `BEKANNT` only if the package certainly exists and is widely used.
- `hooks/schranke_umgehung.py`: asks on `--no-verify`, on `HUSKY=0`, `LEFTHOOK=0` and `SKIP=…` before a Git command that triggers hooks (`MIT_HOOKS`, `SCHALTER`), and on a `core.hooksPath` that points nowhere. Reads options without the values of other options (`_optionen`): `-m "--no-verify"` is a message.
- `hooks/schreibschutz.py`: asks on Edit/Write to `.env`, key files, committed acceptance criteria and committed migrations, on files that match no pattern in `.polier/umfang.txt` (`ausserhalb_umfang`), and when a change skips a test or lets a check fail that did not before (`weniger_pruefung`, rule "Prüfungen"). Also asks when a change alters Polier settings in a `.claude/settings.json` (`polier_schalter`, rule "Schalter"): otherwise Claude could enter loosening settings itself, bypassing the setup.
- `hooks/agentenbudget.py`: the one PreToolUse hook for Agent/Task. Counts the main session's subagent starts in the session record and asks on the eleventh, twenty-first and so on (`rueckfrage`, `POLIER_AGENTEN_MAX`, the crew is exempt). In large projects appends the code map for the task to the brief (`mit_lageplan`) and sets the model from `POLIER_SUBAGENTEN_MODELL`, never to a more expensive one (`wunschmodell`). With `POLIER_HANDWERKER=an` a call without its own role starts as `polier:handwerker` (`als_handwerker`). All through `updatedInput`, which replaces the whole input: hence one hook, not three. The role agents from `ROLLEN` start at most on the session's model.
- `hooks/komprimierung.py`: PreCompact, writes to stdout as plain text what the summary should keep. Only with a plan.
- `hooks/sitzungsstart.py`: SessionStart and SubagentStart. Short pointer to plan, acceptance check and scope, only if `.polier/grundriss.md` exists. Plus the project status from `stand.py` and the code map from `lageplan.py`, also without a plan (`POLIER_STAND=aus`, `POLIER_LAGEPLAN=aus`). Subagents get scope, status and code map with the sentence that their task remains the one in the brief (`fuer_subagent`, `POLIER_SUBAGENTEN=aus`); the reviewer gets nothing.
- `hooks/lageplan.py`: map of the code by fixed rules (`dateien`, `namen`, `karte`, `lageplan`), at most `GRENZE` characters. No map below `AB` source files or when the file names alone do not fit. For such projects `zum_auftrag`: selects by the words of a task (`waehle`, `genannte`, `FUELLWOERTER`), path and names count in full, content half. The map for the task reads only changed files through an index in the plugin's data folder (`index_datei`, `CLAUDE_PLUGIN_DATA`) and stops after `ZEIT` seconds: better no map than a hook that hits the time limit, because then budget and model choice are lost too.
- `hooks/entscheidungen.py`: design decisions from `.polier/entscheidungen.md` in the main checkout, also from a worktree (`hauptordner`), rules first, at most `GRENZE` characters. Written by `skills/varianten/entscheidung.py`.
- `hooks/stand.py`: excerpt from existing notes by fixed rules (`auszug`, `kandidaten`, `stand`), at most `GRENZE` characters. Sources: project folder, `docs/`, `notes/`, `notizen/`, `.polier/` and the paths in `.polier/notizen.txt`. A note that the work is more than 30 days ahead of, according to Git, is dropped (`letzte_arbeit`, also counts repos directly below the project folder).
- `hooks/abnahme_stop.py`: runs `.polier/abnahme.yaml`, blocks on red (at most 3 times per session), remembers the last green state, pauses on `.polier/grundriss.entwurf` and `.polier/kolonne.laeuft`, asks for the reviewer once on large changes and then calls the evidence check. At the end of a turn with more than `KONTEXT_AB` tokens of context the person gets a hint to start fresh, once per crossing (`kontext`, `kontext_hinweis`, `POLIER_KONTEXT_AB`), only as a `systemMessage`, never to Claude.
- `hooks/belege.py`: compares the final message with the session record. `FEHLT` (no evidence) is reported, `VERALTET` (evidence older than the last code change) only logged. `POLIER_BELEGE` = melden | sperren | aus.
- `hooks/gutachten.py`: writes `.polier/aenderung.diff` for the reviewer, with new imports that lack a declaration.
- `hooks/sprache.py`: `t("deutsch", "english")` and `sprache()`. English, German only with `POLIER_SPRACHE=de`. Deliberately tiny, like the log.
- `hooks/tagebuch.py`: one line into the Polier log, with session and call from the hook input. Deliberately tiny, so that every hook can load it cheaply.
- `skills/`: `grundriss` (draft first, templates in English as `*.en.*` and in German, `aenderung` as the short form for work on existing code), `skizze` (`skizze.py` builds HTML from `.polier/skizze.json`), `statik` (`statik.py` checks the mechanical part and knows the German and English headings; a plan with a "Current" section is a change, the files named there must exist), `kolonne`, `bericht` (`bericht.py` evaluates the Polier log), `einrichtung` (`einrichtung.py` shows the settings from `SCHALTER` and enters them under `env` in `settings.json`: preview without `--schreiben`, backup next to it, everything else stays; whatever loosens a check (`lockert`) it only writes in a terminal after a confirmation). `varianten` (2-3 working UI variants, the person chooses, the script records the choice). Only `grundriss` and `varianten` may be called by the model on their own.
- `agents/gutachter.md`: cold review subagent on Sonnet, without shell and without CLAUDE.md, reads `.polier/aenderung.diff` and the plan.
- `agents/handwerker.md` (Opus, builds code), `agents/rechercheur.md` (Sonnet, read-only, backs up every statement), `agents/schreiber.md` (Haiku, texts, no code): the roles. The `model` there and `ROLLEN` in `agentenbudget.py` must match, `test_budget.py` checks that. Every role needs a fixed tool list (`tools`), the test checks that too: without it an agent loads every tool schema and the skill list and starts with a multiple of the context.
- `messung/` (measurement): `messe.py` (with/without the plugin, costs tokens; `--satz gross` uses `aufgaben-gross/`, tasks may bring `grundriss.md` and `umfang.txt`; `--varianten ohne,hinweis,polier` adds the control: without the plugin, but with the lines from `HINWEISE` in `CLAUDE.md`), `rueckschau.py` (gates over the local command history; `--belege` runs the evidence check over all final messages, `--kontext` shows result text per tool, repeated reads and subagents per session, `--erkundung` the reading before the first change, `--subagenten` what subagents pull into their context, `--auftrag` whether the code map for the task hits the files a subagent then read; free), `betrieb.py` (all Polier logs of the history, outcome of every question from the session records, questions that were always allowed as candidates for loosening, plus hook duration from the records (`dauern`: certain with a command, only by position with "command hook N"); free), `grundlast.py` (first request of every session from the records, split by origin: Claude Code itself, per plugin, per connector or server, own instructions, Polier; period by start day, measurement runs in temp folders only with `--messlaeufe`; free). The scripts do not run in the tests, their functions do (`test_betrieb.py`, `test_messaufgaben.py`, `test_grundlast.py`).
- `docs/evidence.md`: all measurements and what they do not show. The README only has the summary.
- `.claude-plugin/`: `plugin.json` and `marketplace.json`. Keep the version there and in `pyproject.toml` the same.

## Rules

- Language: everything people read in the repo and on GitHub is English: docs, comments, docstrings, commits, releases, issues. Identifiers, file names, commands and settings stay German, renaming them would break existing installations.
- Hooks: Python 3.9+, standard library only, no network. Read stdin as UTF-8 bytes, write JSON as ASCII (Windows consoles otherwise use cp1252).
- Verdicts: `deny` only when unsaved work would be lost and Claude can save it itself, or for catastrophes. `ask` when something cannot be checked. When in doubt `ask` instead of `deny`, but never wave through.
- An outage of Polier itself must not stop the work: say it and let things pass that are not obviously risky. Real case: a hanging Store Python blocked 70 commands in six sessions within 45 minutes.
- Unreadable hook input ends with exit code 2; the command guard has `"onFailure": "block"` in `hooks.json`.
- Hook commands in `hooks.json`: `sh "${CLAUDE_PLUGIN_ROOT}/hooks/start.sh" <hook> <seconds>`, with quotes for paths with spaces. `start.sh` stays POSIX (`dash`), without bashisms.
- Save context: skills that are only needed as a command get `disable-model-invocation: true`. Keep descriptions short. Whatever a hook or script can do does not belong in a prompt: scripts build and check, the model describes and decides. Every skill limits its own answer. After changes to skills or agents measure the base load again (`docs/evidence.md`, "Cost in context").
- Keep hooks fast: import expensive modules (`subprocess`, `hashlib`, the gates) only where they are needed. The normal case of a hook ends without them.
- Run new checks over the real history first (`messung/rueckschau.py`) before they may block. Both checks so far had almost only false alarms in their first version.
- Scripts that print text switch stdout to UTF-8 (`sys.stdout.reconfigure`), otherwise umlauts arrive broken on Windows.
- Every gate has a case collection `tests/faelle_<schranke>.jsonl` with at least 100 cases; every false alarm and every gap becomes a new case. Run `messung/rueckschau.py` before larger changes to a gate.
- Never run tests or measurements with `claude -p` using commands that would do real damage if the hook failed, and always with the isolation prompt from `messung/messe.py`.
- No real or real-looking keys in the repo: test keys only as placeholders such as `<<AWS>>`, which the test builds at run time.
- Word blocking reasons factually and always name a safe alternative.
- Every text that Claude or the person reads at run time stands in both languages right where it is used: `t("deutsch", "english")`. Identifiers stay German and the same in every language: `NAME` of the gates, the fields in the Polier log, rule names, YAML keys. For the English display there are `NAME_EN` and `REGEL_EN`. No code may search for or compare a translated text.
- Tests run fixed in German and without the `POLIER_*` settings of the person who starts them: every test file that loads or calls hooks first imports `tests/testumgebung.py` (directly or through `test_schreibschutz`). English is checked by `tests/test_sprache.py` in subprocesses.
- Do not take over texts, skill names or terms from Code Guardian or precoder.ai.
- A new setting `POLIER_*` goes into `SCHALTER` in `skills/einrichtung/einrichtung.py` and into the table in the README, `test_einrichtung.py` checks both. If it loosens or switches off a check, it belongs in the loosening values there: no script may set such settings for the model.
