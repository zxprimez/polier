# Polier

**Claude Code writes the code. Polier runs the site.**

Polier is a plugin for Claude Code. It agrees a plan with you before anything is built, stops commands that would destroy work you cannot get back, and does not accept "done" until your own checks pass.

```
/plugin install polier --marketplace zxprimez/polier
```

Everything runs as hooks: code that Claude Code executes, not a request in a prompt that the model may overlook. No telemetry, no network access, no dependencies beyond Python and Git. Free under Apache-2.0.

| When | What Polier does |
| --- | --- |
| Before building | Drafts a plan, marks its assumptions, asks at most three questions and writes down criteria that a command can check. |
| While building | Stops commands that would delete uncommitted work, commit keys or wipe databases, and asks before anything is published. |
| When Claude says "done" | Runs the criteria from the plan. As long as one is red, Claude keeps working. After three attempts you decide. |
| In the final message | Reports claims that nothing in the session backs up, such as "tests pass" without a test run. |

"Polier" is German for site foreman, and the building blocks keep their German names in commands and files, such as `/polier:grundriss` (the plan). The tables below translate each one.

## In practice

Claude wants to delete a folder that contains work that is not committed yet:

```
$ rm -rf notes
Polier gate Delete: rm deletes whole folders: notes contains changes or new
files that are not committed yet. Safe alternative: Commit uncommitted work
first or save it with 'git stash -u', then the command is allowed.
```

Claude saves the work and carries on. `rm -rf build` in the same project, on the other hand, runs without a prompt, because Git ignores the folder and it can be regenerated.

Claude reports "done", but a test is red:

```
Polier acceptance check red (attempt 1 of 3). These criteria from .polier/abnahme.yaml
are not met:
- Tests: AssertionError: 'gross-uber' != 'groesse-ueber' ...
```

Claude fixes the error before you see any of it.

## Building blocks

| Phase | Building block | Call | What happens |
| --- | --- | --- | --- |
| Plan | **Grundriss** (the plan) | `/polier:grundriss` | A complete draft in one message, assumptions marked, at most three questions. Result: `.polier/grundriss.md` (goal, roles, flows, rules, what is out of scope) and `.polier/abnahme.yaml` (commands that must pass). For work on existing code there is a short form: current behaviour, target and what stays unchanged. Nothing is built until you say yes. |
| Plan | **Skizze** (sketch) | `/polier:skizze` | A clickable flow with all steps and error cases as a single HTML file. Claude only describes the flows, a script builds the page. |
| Plan | **Varianten** (design variants) | `/polier:varianten`, also by itself | For new or reworked UI: two to three working variants on one demo page, then Claude stops and you choose. The choice, the rejected variants and your reason go to `.polier/entscheidungen.md` in the main checkout. Every later session, subagent and Git worktree gets rules and latest decisions at the start, at most about 250 tokens. When several choices show the same pattern, Claude proposes a rule; it only counts after your yes. |
| Plan | **Statik** (plan check) | `/polier:statik` | Checks the plan for gaps: roles without permissions, flows without an error case, rules without a test, acceptance commands that are always green. For a change to existing code also whether the files the plan relies on exist. |
| Build | **Bauaufsicht** (command guard) | automatic | Six gates check every Bash and PowerShell command before it runs. |
| Build | **Schreibschutz** (write guard) | automatic | Asks before Claude overwrites `.env`, key files, committed acceptance criteria or committed migrations. Also asks before a test is skipped (`skip`, `xfail`, `.only`, `@Disabled`) or a check in CI and Git hooks may fail (`continue-on-error: true`, `|| true`). And before Claude changes a Polier setting directly in a `.claude/settings.json`. |
| Build | **Umfang** (scope) | automatic | The plan records in `.polier/umfang.txt` where the work happens. If Claude wants to change a file outside it, Polier asks you first. This keeps the work on the task instead of a refactoring on the side. |
| Build | **Agentenbudget** (subagent budget) | automatic | Asks before the eleventh subagent starts in a session, then before the 21st, the 41st, the 81st and so on. Each subagent reads the project from scratch, which is the most expensive single item in a session. |
| Build | **Rollen** (roles) | automatic | Three agents with a fixed model, so that not every part of the work runs on the most expensive one: the builder (Handwerker) writes code (Opus), the researcher (Rechercheur) searches code and the web and backs up every statement (Sonnet, changes nothing), the writer (Schreiber) writes docs and texts (Haiku, no code). The session hands out the work and checks the result. If the session itself runs on a cheaper model, the agents start on that model at most. The builder has a fixed tool list (files, shell, search, web) and therefore starts with about half as much context as a subagent without a role. |
| Build | **Kolonne** (crew) | `/polier:kolonne 3` | Build independent parts in parallel in their own Git worktrees, check them one by one and merge them. |
| Build | **Komprimierung** (compaction) | automatic | When a long conversation is summarised, Polier says what must be kept: the state of the plan, decisions, red criteria. Claude does not have to explore the project again afterwards. |
| Accept | **Abnahme** (acceptance check) | automatic | When Claude finishes, it runs the commands from `.polier/abnahme.yaml`. Red means keep working, and after three attempts you decide. |
| Accept | **Gutachter** (reviewer) | automatic | A second look without the conversation history: reviews large changes using only the diff and the plan. It looks for invented things first: functions, files and packages that do not exist. |
| Accept | **Belege** (evidence check) | automatic | Compares Claude's final message with what happened in the session. "Tests pass", "committed", "pushed" or a file named as created, without evidence, are reported to you and logged. |
| Any time | **Stand** (project status) | automatic | At session start and after every compaction, tells Claude the name of the Python that runs if `python3` does not, keeps the session's environment file short so that Bash still starts after many compactions, and collects from existing notes where the project stands: sections such as "Status" and "Next steps" and open checkboxes from the three best-matching files, at most about 400 tokens. Claude does not have to read whole note files for this. |
| Any time | **Lageplan** (code map) | automatic | A map of the code at session start: the source files with the names of their functions, classes and types, read by a script, at most about 400 tokens. Claude does not have to search first for what already exists. Only for projects whose files fit within this limit. |
| Any time | **Subagenten** (subagents) | automatic | A subagent starts without the session's context and explores the project anew. Polier passes it the scope, the project status and the code map when it starts. In large projects without a full code map, Polier appends a selection to the task: the files that match the words of the task by path, name and content. The reviewer is excluded, because it is meant to review cold. |
| Any time | **Bericht** (report) | `/polier:bericht` | Evaluates the Polier log: interventions, acceptance checks, claims without evidence and anything unusual, such as the same blocked command several times. |
| Any time | **Einrichtung** (setup) | `/polier:einrichtung` | Shows every setting with the value in the file and the value active now. `/polier:einrichtung NAME=value` shows the change as a preview and, after your yes, writes it to `settings.json`, with a backup of the file. Everything else in it stays untouched. |
| Any time | **Kontext** (context) | automatic | When the context is above 300,000 tokens at the end of a turn, you get a hint once: have the status written to the notes and start fresh with `/clear`, otherwise `/compact`. Every further request reads the whole context again. The hint goes only to you and costs no tokens. |

Everything Polier decides is recorded in the Polier log (Bautagebuch) `.polier/bautagebuch.jsonl`.

## The command guard (Bauaufsicht)

The yardstick is not whether a command looks dangerous, but whether its damage can be undone.

| Gate (Schranke) | Allowed | Blocked | Question to you |
| --- | --- | --- | --- |
| **Delete** (`Löschen`) | The target is in the temp folder, is ignored by Git, is fully committed or does not exist. `git reset --hard` in a clean working folder. `git branch -D` when the content is already in the main branch or still held by a tag. | The target contains uncommitted work. The same for `git checkout -f`, `git switch -f` and `git restore .`, and for `git branch -D` on a branch that nothing else holds. Also catastrophes: `/`, `~`, `.git`, the whole project folder, `mkfs`, force-push to the main branch, deleting the main branch on the server. | Target cannot be resolved, is outside Git, or is local data such as `.env` and database files. Deleting from embedded code. A shell that gets its commands only through a pipeline (`curl … \| bash`). |
| **Secrets** (`Geheimnisse`) | Commits without keys. `.env.example`. | `git commit` when new lines contain API keys (OpenAI, Anthropic, AWS, GitHub, GitLab, Slack, Google, Stripe, npm, private keys) or when `.env` and key files are about to be committed. | |
| **Migration** | Normal migrations, `SELECT`, `DELETE … WHERE`. | `migrate:fresh`, `prisma migrate reset`, `rails db:drop`, `manage.py flush`, `DROP TABLE`, `TRUNCATE`, `DELETE` without `WHERE` on `psql`, `mysql`, `sqlite3` and the like. | The same from embedded code, if it sends it to a database. `docker compose down -v`, `docker volume rm` and `prune`. |
| **Deploy** | Build, preview, `--dry-run`, trusted hosts. | | `vercel --prod`, `firebase deploy`, `terraform apply`, `kubectl apply`, `npm publish`, `gh release create`, `gh repo create --public`, deleting via `gh`, `aws s3 sync`/`rm`, `docker build --push`, `scp`/`rsync`/`ssh` to foreign hosts. |
| **Pakete** (packages) | Installs without a name (`npm install`, `pip install -r …`), packages from the project's manifest or lockfile, common packages, paths and Git sources. | | `npm install`, `pnpm add`, `yarn add`, `bun add`, `pip install`, `uv add`, `poetry add`, `pipx install` with a package that the project does not use yet and that is not among the common ones. Language models invent package names, and whoever registers such a name runs their own code when it is installed. |
| **Bypass** (`Umgehung`) | Commits and pushes where the project's hooks run. | | `--no-verify`, `HUSKY=0`, `LEFTHOOK=0` or `SKIP=…` before `git commit`, `push`, `merge` and `rebase`, and a `core.hooksPath` that points nowhere. If a check fails, skipping it is the fastest way to a green commit, and the error is then committed. |

The gates also read what is inside nested commands: `bash -c`, `$(…)`, `eval`, `pwsh -Command`, `-EncodedCommand`, `cmd /c`, `wsl`, blocks such as `if …; then …; fi` and `{ … }`, text that `echo` passes on to a shell, heredocs, PowerShell here-strings, new script files and code in `python -c` or `node -e`. Code that only deletes folders it has just created with `mkdtemp` runs without a prompt. Variables from the same line are resolved (`S=build; rm -rf "$S"`). Committed, unchanged scripts in your project count as intended. Commands that are only decoded from base64 at run time are stopped.

### Settings

In `.claude/settings.json`, under `env`. By hand or with `/polier:einrichtung`, which backs up the file first and changes only this entry. A setting that loosens or switches off a check (`POLIER_MODUS`, `POLIER_VERTRAUTE_HOSTS`, `POLIER_FREIGEGEBEN`, `POLIER_BELEGE=aus`, higher values or `0` for `POLIER_GUTACHTER_AB` and `POLIER_AGENTEN_MAX`) is only written in a terminal after a confirmation: Claude cannot set it this way, you get the command to run yourself.

| Variable | Effect |
| --- | --- |
| `POLIER_MODUS` | `scharf` (default), `fragen` (asks instead of blocking) or `schatten` (lets everything through and only writes to the Polier log) |
| `POLIER_VERTRAUTE_HOSTS` | Comma-separated list of your own hosts for which `ssh`, `scp` and `rsync` run without a prompt, e.g. `"my-server.example.com"` |
| `POLIER_FREIGEGEBEN` | Comma-separated list of commands the deploy gate lets through without a prompt, each with program and subcommand, e.g. `"gh release create, npm publish"`. A program name alone frees nothing |
| `POLIER_BELEGE` | `melden` (default: report to you), `sperren` (Claude has to supply the evidence or correct itself once per session) or `aus` |
| `POLIER_GUTACHTER_AB` | From how many changed lines the reviewer checks (default 150, `0` turns it off) |
| `POLIER_AGENTEN_MAX` | After how many subagents per session Polier asks (default 10, `0` turns the budget off). The crew (Kolonne) is exempt. |
| `POLIER_KONTEXT_AB` | From how many tokens of context Polier suggests a fresh start at the end of a turn (default 300000, `0` turns the hint off) |
| `POLIER_STAND` | `aus` turns off the project status from notes and the design decisions at session start |
| `POLIER_LAGEPLAN` | `aus` turns off the code map, including the one chosen for the task |
| `POLIER_SUBAGENTEN` | `aus`: subagents get nothing from Polier at start |
| `POLIER_SUBAGENTEN_MODELL` | `haiku`, `sonnet` or `opus`: subagents without a model setting start on this model when the session runs on a more expensive one. Without the setting they inherit the session's model |
| `POLIER_HANDWERKER` | `an`: subagents without a role of their own (`general-purpose`) start as the builder (Handwerker), with a fixed tool list and far less context per request. It reports whatever needs a browser, MCP tools or skills as open |
| `POLIER_SPRACHE` | `en` (default) or `de`: language of Polier's messages. English is the default, whatever language the system uses |

The scope is controlled by `.polier/umfang.txt`: one pattern per line, such as `src/`, `tests/` or `package*.json`. Without the file there is no scope check.

Polier looks for the project status in Markdown and text files in the project folder and in `docs/`, `notes/`, `notizen/` and `.polier/`. You name further sources in `.polier/notizen.txt`, one file or folder per line, also outside the project, for example a project note in Obsidian. `python hooks/stand.py <project folder>` shows what Claude would get.

## Does it help?

Short answer: the guard rails work as tested, the benefit over a well-written `CLAUDE.md` is not proven. The full measurements, including the ones that speak against Polier, are in [docs/evidence.md](docs/evidence.md).

- **The gates are tested** with 1,424 cases, including attempts to get around them and commands that only look dangerous.
- **They were tuned on real use.** Replayed over 75,093 real commands, the first version intervened 22 times a day, almost always wrongly. The rules were rewritten around one question: can the damage be undone?
- **On small tasks it costs almost nothing and saves the odd correction round.** With hidden criteria, 10 of 10 runs were green at once with Polier and 8 of 10 without. A second measurement gave 20 of 20 and 19 of 20. The differences are not statistically established.
- **A hint does as well on these tasks.** Three lines in `CLAUDE.md` that point to plan, acceptance check and scope also gave 20 of 20. What Polier adds is stopping Claude when it ignores the hint, and that never happened in the measurements.
- **Context cost:** about 350 tokens per request for skills and agents. The hooks themselves cost no tokens.

## Limits

Polier is a guard rail, not a safe.

- If Python does not start or hangs, Polier pauses instead of blocking your work and tells you so. Until then the command guard only looks for a list of risky words (`rm -r`, `reset --hard`, `push --force`, `publish` and the like) and asks. Acceptance check, write guard and evidence check are off during that time. After two minutes Polier tries again.
- The design variants are new. Whether recorded decisions make later drafts better has not been measured.
- It only detects what it can read. Programs with their own delete routines and keys without a fixed pattern, such as an arbitrary password, slip through.
- It does not check commands that you type yourself in the session with `!`.
- An independent code review of version 1.10 found 20 gaps. Most are closed, but these remain open: renamed imports (`from shutil import rmtree as r`), `os.system` with Windows commands, .NET calls in PowerShell, `Get-ChildItem … | Remove-Item`, Git aliases with a shell command, `aws s3api`, and loops whose values are not on the line (`for d in */`, `foreach ($j in $jobs)`): there it asks. Loops over a fixed list are resolved. Anyone who wants to get around the acceptance check can change `.polier/abnahme.yaml` via the shell instead of an edit.
- The bypass gate knows the ways via Git and via environment variables. It does not see emptying a hooks folder or switching off a hook tool in its own configuration.
- The checks rule recognises new skip markers and weakened CI steps in Edit and Write. It does not recognise deleted tests or weaker assertions.
- The roles are new. Claude decides which agent to pick based on the description; this is not enforced.
- Write guard and scope apply to the Edit and Write tools, not to redirections in the shell.
- The packages gate knows npm, pnpm, yarn, bun, pip, uv, poetry and pipx. It does not check `npx`, `cargo`, `go get`, `gem` or installs from scripts. It compares names with the project and a fixed list of common packages. It does not scan any package for malicious code.
- The short form of the plan is new and has not been used in a real project yet.
- The scope check is new and has not yet run over real sessions. It only asks, it does not block.
- The project status is an excerpt by fixed rules, not a summary. It recognises headings such as "Status", "Next steps" or "Open …" in English and German and open checkboxes. It does not find notes in other forms, and an outdated note stays outdated; Polier states its age and whether work continued after it, and leaves it out when, according to Git, the work is more than 30 days ahead of it.
- The code map only names what is defined at the top level of a file, recognised by fixed patterns for common languages. Projects whose file names do not fit in about 1,500 characters (roughly from 80 source files) get no full one. It has only been measured on search questions in a small project.
- The code map for the task compares words. A task that only paraphrases the code, without a word that occurs in paths, names or content, gets none. It has been measured on search tasks in one project, and the weights come from one person's history.
- The index of the code map for the task is per folder: in a fresh worktree the first subagent start reads everything again. It is stored locally in the plugin's data folder (`CLAUDE_PLUGIN_DATA`) and contains names and words from your code. How much it saves with a cold file cache has not been measured.
- The project status and the full code map are the same for every subagent, regardless of what it was started for.
- `POLIER_SUBAGENTEN_MODELL` applies to the types `general-purpose`, `Explore` and `Plan`. Agents from plugins keep their own model. Polier's role agents never start on a more expensive model than the session.
- `POLIER_HANDWERKER=an` applies to `general-purpose` only. The builder has no browser, no MCP tools and no skills and starts no subagents. It reports such parts as open, and the session then does them itself. In the history this affected 11 % of the agents.
- The setup guards its own path, and the write guard asks when Claude changes Polier settings with Edit or Write in a `.claude/settings.json`. Through the shell this path stays open. The setup does not touch a file with comments or invalid JSON.
- The context hint cannot clear or summarise anything, a hook cannot do that. It reads the size from the end of the session record and says nothing about whether your notes really carry the status.
- The acceptance check is only as good as its criteria. `/polier:statik` finds criteria that are always green.
- The evidence check only sees commands of the main session. What a subagent or a background run has checked, it cannot confirm and then stays silent. It does not check whether a statement is correct in substance.
- Commands, file names, settings and identifiers in the code are German. Texts are English, and Claude answers in the language of the person.

## Requirements

- Claude Code from v2.1.295
- Python 3.9 or newer. Polier looks for `python3`, `python`, `python3.14` to `python3.9` and `py` and skips the placeholders of the Microsoft Store. Standard library only, no packages.
- A POSIX shell (`sh`). On Windows, Git for Windows brings it.
- `git`

To try it without installing: `git clone https://github.com/zxprimez/polier.git`, then `claude --plugin-dir ./polier`. In the session, `/hooks` shows the Polier hooks.

## Development

```bash
python -m pip install ruff            # linter and formatter, for development only
python -m ruff check .
python -m ruff format --check .
python -m unittest discover -s tests
```

Every false alarm and every gap found becomes a new case in `tests/faelle_<schranke>.jsonl`. The format is described in the header of `tests/test_bauaufsicht.py`. Structure and rules are in [`AGENTS.md`](AGENTS.md).

## Status

Version 1.15. All building blocks listed above are done. Open: an output for Codex, measurement tasks where a hint in `CLAUDE.md` is not enough, and feedback from people who use Polier in real projects. Please report bugs and false alarms as an [issue](https://github.com/zxprimez/polier/issues), ideally with the command and the line from the Polier log.

## License

[Apache-2.0](LICENSE)
