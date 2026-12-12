# Polier

[Deutsch](README.md)

**The foreman for Claude Code: first the plan, then the supervision, and finally the acceptance check.**

("Polier" is German for site foreman. The German names of the building blocks are kept as command and file names, for example `/polier:grundriss` and `.polier/grundriss.md`. They are explained where they first appear.)

Claude Code builds fast. Polier makes sure nothing gets lost along the way and that "done" really means done:

- **Before building**, Polier presents a draft of your idea, clarifies the open points and writes a plan with checkable criteria.
- **While building**, it stops commands that would delete unsaved work, commit keys, wipe databases or publish without asking.
- **At the end**, it checks exactly the criteria from the plan. As long as one is red, Claude keeps working.
- **Throughout**, it watches whether Claude claims something that never happened in the session, such as "tests pass" without a test run.

The blocks are hooks, which means they are enforced by code and are not a request in a prompt. Polier is free, open source and works without telemetry and without network access.

```
/plugin install polier --marketplace zxprimez/polier
```

## What it looks like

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

## What Polier does

| Phase | Building block | Call | What happens |
| --- | --- | --- | --- |
| Plan | **Grundriss** (the plan) | `/polier:grundriss` | A complete draft in one message, assumptions marked, at most three questions. Result: `.polier/grundriss.md` (goal, roles, flows, rules, what is out of scope) and `.polier/abnahme.yaml` (commands that must pass). For work on existing code there is a short form: current behaviour, target and what stays unchanged. Nothing is built until you say yes. |
| Plan | **Skizze** (sketch) | `/polier:skizze` | A clickable flow with all steps and error cases as a single HTML file. Claude only describes the flows, a script builds the page. |
| Plan | **Statik** (plan check) | `/polier:statik` | Checks the plan for gaps: roles without permissions, flows without an error case, rules without a test, acceptance commands that are always green. For a change to existing code also whether the files the plan relies on exist. |
| Build | **Bauaufsicht** (command guard) | automatic | Six gates check every Bash and PowerShell command before it runs. |
| Build | **Schreibschutz** (write guard) | automatic | Asks before Claude overwrites `.env`, key files, committed acceptance criteria or committed migrations. Also asks before a test is skipped (`skip`, `xfail`, `.only`, `@Disabled`) or a check in CI and Git hooks may fail (`continue-on-error: true`, `|| true`). And before Claude changes a Polier setting directly in a `.claude/settings.json`. |
| Build | **Umfang** (scope) | automatic | The plan records in `.polier/umfang.txt` where the work happens. If Claude wants to change a file outside it, Polier asks you first. This keeps the work on the task instead of a refactoring on the side. |
| Build | **Agentenbudget** (subagent budget) | automatic | Asks before the eleventh subagent starts in a session, and after every ten more. Each subagent reads the project from scratch, which is the most expensive single item in a session. |
| Build | **Rollen** (roles) | automatic | Three agents with a fixed model, so that not every part of the work runs on the most expensive one: the builder (Handwerker) writes code (Opus), the researcher (Rechercheur) searches code and the web and backs up every statement (Sonnet, changes nothing), the writer (Schreiber) writes docs and texts (Haiku, no code). The session hands out the work and checks the result. If the session itself runs on a cheaper model, the agents start on that model at most. The builder has a fixed tool list (files, shell, search, web) and therefore starts with about half as much context as a subagent without a role. |
| Build | **Kolonne** (crew) | `/polier:kolonne 3` | Build independent parts in parallel in their own Git worktrees, check them one by one and merge them. |
| Build | **Komprimierung** (compaction) | automatic | When a long conversation is summarised, Polier says what must be kept: the state of the plan, decisions, red criteria. Claude does not have to explore the project again afterwards. |
| Accept | **Abnahme** (acceptance check) | automatic | When Claude finishes, it runs the commands from `.polier/abnahme.yaml`. Red means keep working, and after three attempts you decide. |
| Accept | **Gutachter** (reviewer) | automatic | A second look without the conversation history: reviews large changes using only the diff and the plan. It looks for invented things first: functions, files and packages that do not exist. |
| Accept | **Belege** (evidence check) | automatic | Compares Claude's final message with what happened in the session. "Tests pass", "committed", "pushed" or a file named as created, without evidence, are reported to you and logged. |
| Any time | **Stand** (project status) | automatic | At session start and after every compaction, collects from existing notes where the project stands: sections such as "Stand" and "Nächste Schritte" and open checkboxes from the three best-matching files, at most about 400 tokens. Claude does not have to read whole note files for this. |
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
| **Delete** (`Löschen`) | The target is in the temp folder, is ignored by Git, is fully committed or does not exist. `git reset --hard` in a clean working folder. `git branch -D` when the content is already in the main branch. | The target contains uncommitted work. The same for `git checkout -f`, `git switch -f` and `git restore .`. Also catastrophes: `/`, `~`, `.git`, the whole project folder, `mkfs`, force-push to the main branch, deleting the main branch on the server. | Target cannot be resolved, is outside Git, or is local data such as `.env` and database files. Deleting from embedded code. A shell that gets its commands only through a pipeline (`curl … \| bash`). |
| **Secrets** (`Geheimnisse`) | Commits without keys. `.env.example`. | `git commit` when new lines contain API keys (OpenAI, Anthropic, AWS, GitHub, GitLab, Slack, Google, Stripe, npm, private keys) or when `.env` and key files are about to be committed. | |
| **Migration** | Normal migrations, `SELECT`, `DELETE … WHERE`. | `migrate:fresh`, `prisma migrate reset`, `rails db:drop`, `manage.py flush`, `DROP TABLE`, `TRUNCATE`, `DELETE` without `WHERE` on `psql`, `mysql`, `sqlite3` and the like. | The same from embedded code, if it sends it to a database. `docker compose down -v`, `docker volume rm` and `prune`. |
| **Deploy** | Build, preview, `--dry-run`, trusted hosts. | | `vercel --prod`, `firebase deploy`, `terraform apply`, `kubectl apply`, `npm publish`, `gh release create`, `gh repo create --public`, deleting via `gh`, `aws s3 sync`/`rm`, `docker build --push`, `scp`/`rsync`/`ssh` to foreign hosts. |
| **Pakete** (packages) | Installs without a name (`npm install`, `pip install -r …`), packages from the project's manifest or lockfile, common packages, paths and Git sources. | | `npm install`, `pnpm add`, `yarn add`, `bun add`, `pip install`, `uv add`, `poetry add`, `pipx install` with a package that the project does not use yet and that is not among the common ones. Language models invent package names, and whoever registers such a name runs their own code when it is installed. |
| **Bypass** (`Umgehung`) | Commits and pushes where the project's hooks run. | | `--no-verify`, `HUSKY=0`, `LEFTHOOK=0` or `SKIP=…` before `git commit`, `push`, `merge` and `rebase`, and a `core.hooksPath` that points nowhere. If a check fails, skipping it is the fastest way to a green commit, and the error is then committed. |

The gates also read what is inside nested commands: `bash -c`, `$(…)`, `eval`, `pwsh -Command`, `-EncodedCommand`, `cmd /c`, `wsl`, blocks such as `if …; then …; fi` and `{ … }`, text that `echo` passes on to a shell, heredocs, PowerShell here-strings, new script files and code in `python -c` or `node -e`. Variables from the same line are resolved (`S=build; rm -rf "$S"`). Committed, unchanged scripts in your project count as intended. Commands that are only decoded from base64 at run time are stopped.

### Settings

In `.claude/settings.json`, under `env`. By hand or with `/polier:einrichtung`, which backs up the file first and changes only this entry. A setting that loosens or switches off a check (`POLIER_MODUS`, `POLIER_VERTRAUTE_HOSTS`, `POLIER_FREIGEGEBEN`, `POLIER_BELEGE=aus`, higher values or `0` for `POLIER_GUTACHTER_AB` and `POLIER_AGENTEN_MAX`) is only written in a terminal after a confirmation: Claude cannot set it this way, you get the command to run yourself.

| Variable | Effect |
| --- | --- |
| `POLIER_MODUS` | `scharf` (default), `fragen` (asks instead of blocking) or `schatten` (lets everything through and only writes to the Polier log) |
| `POLIER_VERTRAUTE_HOSTS` | Comma-separated list of your own hosts for which `ssh`, `scp` and `rsync` run without a prompt, e.g. `"mein-server.example.com"` |
| `POLIER_FREIGEGEBEN` | Comma-separated list of commands the deploy gate lets through without a prompt, each with program and subcommand, e.g. `"gh release create, npm publish"`. A program name alone frees nothing |
| `POLIER_BELEGE` | `melden` (default: report to you), `sperren` (Claude has to supply the evidence or correct itself once per session) or `aus` |
| `POLIER_GUTACHTER_AB` | From how many changed lines the reviewer checks (default 150, `0` turns it off) |
| `POLIER_AGENTEN_MAX` | After how many subagents per session Polier asks (default 10, `0` turns the budget off). The crew (Kolonne) is exempt. |
| `POLIER_KONTEXT_AB` | From how many tokens of context Polier suggests a fresh start at the end of a turn (default 300000, `0` turns the hint off) |
| `POLIER_STAND` | `aus` turns off the project status from notes at session start |
| `POLIER_LAGEPLAN` | `aus` turns off the code map, including the one chosen for the task |
| `POLIER_SUBAGENTEN` | `aus`: subagents get nothing from Polier at start |
| `POLIER_SUBAGENTEN_MODELL` | `haiku`, `sonnet` or `opus`: subagents without a model setting start on this model when the session runs on a more expensive one. Without the setting they inherit the session's model |
| `POLIER_HANDWERKER` | `an`: subagents without a role of their own (`general-purpose`) start as the builder (Handwerker), with a fixed tool list and far less context per request. It reports whatever needs a browser, MCP tools or skills as open |
| `POLIER_SPRACHE` | `de` or `en`: language of Polier's messages. Without the setting, German on a German system, otherwise English |

The scope is controlled by `.polier/umfang.txt`: one pattern per line, such as `src/`, `tests/` or `package*.json`. Without the file there is no scope check.

Polier looks for the project status in Markdown and text files in the project folder and in `docs/`, `notes/`, `notizen/` and `.polier/`. You name further sources in `.polier/notizen.txt`, one file or folder per line, also outside the project, for example a project note in Obsidian. `python hooks/stand.py <project folder>` shows what Claude would get.

## Evidence

Figures from our own measurements, reproducible with the scripts in [`messung/`](messung/).

**1,377 test cases** in `tests/faelle_*.jsonl`, 109 to 369 per gate, including attempts to get around the gates and commands that only look dangerous. They run on every commit on Ubuntu, macOS and Windows.

**Shadow run over the past.** `python messung/rueckschau.py` (the replay over your own history) sends your own Claude Code command history through the command guard, locally and without network. On 75,093 real commands from 52 working days, the first version intervened 22 times a day, almost always wrongly. The current rule came out of that. Afterwards it was 2.3 interventions a day. As of version 1.10, in 77,175 commands from 53 days: 9.4 a day, of which 384 of 496 questions came from the Deploy gate before `ssh`, `scp` and publishing. The number has risen because the history now contains many commands to the author's own server (without `POLIER_VERTRAUTE_HOSTS` every one of them asks), and because closed gaps make more commands readable: version 1.10 added about 45 questions, 15 of them `ssh` via a variable. Version 1.10.2 resolves loops over fixed lists and long paths: in 78,938 commands from 58 days, 520 findings instead of 531 (9.0 a day), none added. Three of the new questions were false alarms from two causes; both are fixed. The replay does not show whether a question prevented something, only how often it would have asked. 505 further commands could no longer be judged because the folders or branches no longer exist.

**Evidence check over the past.** `python messung/rueckschau.py --belege` checks every final message in the history. The first version reported 126 of 2,771 messages, and none of them was an invented success report: usually the tests had run and only a note was written afterwards. That is why the check now reports only when evidence is missing entirely (0 times in the same history) and writes the 41 uncertain cases only to the Polier log. Blocking is an option, not the default.

**Where the context goes.** `python messung/rueckschau.py --kontext` counts what tools write into the context. In 899 session files (143 main sessions, the rest subagents), 64 % of the result text came from the shell and 24 % from reading files. One in five reads repeated an earlier one without the file having been able to change, but that is only 3.4 % of the text. Polier therefore only measures this and does not block it. Large shell outputs are almost only targeted reading (`sed -n`, `grep -n`, `cat -n`, `git diff`). Test, build and lint runs make up 3.5 % of the shell text, and their outputs over 10,000 characters 0.2 %. There is therefore no cap for such logs, it would save almost nothing. 51 of the 143 main sessions start subagents, six in the median; the limit of ten would have asked in 15 sessions.

**Exploration before the first change.** `python messung/rueckschau.py --erkundung` shows what a session reads before it changes anything. In the same history this was 29 calls and about 87,000 characters in the median, which together with re-reading after compactions is a quarter of the total result text of the main sessions. Just under a third of it is notes, docs, Git history and directories, the rest is code for the task. Only that third can be replaced by a supplied project status. In three comparison runs with a 130-line note, Claude answered "What is next?" with the status in 2 instead of 4 turns and with 88,000 instead of 165,000 input tokens; the cost per run stayed the same, because most of it is cached context.

**Subagents and code map.** `python messung/rueckschau.py --subagenten` shows what subagents pull into their context. In the same history, 69 % of the total result text comes from subagents (142 of 205 million characters, 120,000 characters per subagent in the median). 61 % of that is reading code, 13 % notes and docs. Comparison in real sessions (Haiku, three runs per question and variant, one project with 22 source files without README and AGENTS.md): when a subagent had to find a place in the code, with the code map it pulled 7,500 instead of 11,400 characters into its context on average: clearly fewer on two of the five questions, more on three. The cost per run stayed the same. When the main session searched itself (three questions), it needed 2.6 instead of 3.3 turns and 105,000 instead of 131,000 tokens. A small change cost the same with and without. In a project with 202 source files, only an overview of the folders fit within the limit. It saved nothing, which is why projects that large get no code map. The project status alone saved a subagent nothing with a short note: it read the file anyway. All 78 answers were correct, with and without. The samples are small and come from two projects.

**Code map for the task.** Large projects get no full code map, but since version 1.7 their subagents get a selection chosen for the task. `python messung/rueckschau.py --auftrag` tests it against your own history: about 120 subagents in five large projects (101 to 621 source files) had to read or change code that their task did not name. For 80 % of them the selection contained at least one of these files, on average 53 % of them. A random selection of the same size would hit 6 %, one based only on paths and names without the content of the files 26 %. Comparison in real sessions (Haiku, one project with 202 source files, six search tasks, eight runs each with and without): the subagent pulled 10,900 instead of 16,000 characters into its context on average and needed 4.1 instead of 6.2 tool calls, the session cost 0.0076 instead of 0.0085 USD. The median stayed about the same (10,400 against 9,900 characters), and on three of the six tasks the median with the code map was higher: the selection mainly shortens the long detours. The difference in the mean is right at the threshold (one-sided permutation test, p = 0.05) and is not established given several comparisons of this kind. 48 of 48 answers were correct, without it 47. Choosing costs about 1.4 seconds per subagent start with 621 files.

**Model for subagents.** A subagent without a model setting inherits the session's model. In the own history, 73 % of the subagent tokens therefore ran on Opus. 58 % of these Opus subagents only read, but they used only 8 % of the Opus tokens: 92 % are in subagents that write code. The wording of a task does not reliably show whether a subagent will only read. Of 60 tasks with phrases such as "read-only" or "nur lesen", 38 changed files anyway. Polier therefore does not guess, but offers a setting: with `POLIER_SUBAGENTEN_MODELL=sonnet`, subagents without a model setting start on Sonnet when the session runs on a more expensive model. If you need the expensive model for a task, set `model` in the call, and the session start tells Claude so. Checked in a real session: session on Sonnet, setting `haiku`, the subagent ran on Haiku. Whether the work is equally good on the smaller model has not been measured.

**Invented paths, commands and options.** In 122,763 tool calls in the history, less than 1 % per kind failed because of an assumption that was wrong (the file, command, option or passage of text does not exist), and Claude Code reports that back by itself. There is therefore no separate block for it.

**Invented packages.** Before it was switched on, the packages gate ran over the author's own history (76,603 commands from 53 days). The first version asked 205 times and was almost always wrong: it took redirections such as `2>&1` for package names. Now it asks 24 times, each time about a package that was new to the project and not widely used. None of them was proven to be invented. Without network access Polier cannot know whether a name is invented. It makes sure someone looks before foreign code runs.

**Scope.** The measurement task `rabatt` contains the same bug in two places. In one of them it is intended, and only the plan says so. Sonnet stayed in scope in 5 of 5 runs even without Polier. Haiku changed the file outside the scope in 5 of 15 runs without Polier and each time rewrote the test that pins the old behaviour. With Polier that happened in 0 of 15 runs (Fisher's exact test, one-sided, p = 0.02). The guard never had to ask: the pointer to plan and scope at session start was enough ([details](messung/ergebnisse-rabatt.md)). The question itself is therefore still only backed by tests and single real sessions. The control for this: without the plugin, but with three lines in `CLAUDE.md` that point to plan, acceptance check and scope, Haiku also stayed within scope in 15 of 15 runs. So the difference comes from the hint, which anyone can write themselves, not from the guard ([details](messung/ergebnisse-kontrolle.md)).

**Bypass and checks.** Both ran over the author's own history before they were built. The bypass gate would never have asked in 76,844 commands: a bypass did not occur there, and there were no false alarms after the second version (the first took `--no-verify` in a commit message for the option). The checks rule in the write guard would likewise never have asked in 11,448 changes, 778 of them to test files. Two further candidates were not built according to the same measurement: fewer assertions after a change (22 times) and new suppression comments such as `# noqa` (18 times) were almost always ordinary refactoring. Both checks are therefore backed by test cases, not by a prevented harm.

**Roles.** In a real session on Opus with three small tasks (research, code, text), Claude chose the researcher, the builder and the writer without being instructed, and they ran on Sonnet, Opus and Haiku. That is one run. Whether the work is as good on the smaller model has not been measured.

**Start size of subagents.** A subagent sends everything it loaded at the start with every request. In a real session with a browser, several MCP servers and many plugins, a `general-purpose` agent started at 71,000 tokens and so did the builder up to version 1.10, the writer at 20,000, the researcher at 10,900 and the reviewer at 9,400 (one run each). The difference is tool schemas, the skill list and the list of deferred tools. In the own history, 89 % of 437 `general-purpose` agents got by with files, shell, search and web, and they accounted for 80 % of the input tokens of these agents. Since version 1.11 the builder therefore has a fixed tool list: in a measurement run without MCP servers it started at 18,000 instead of 33,800 tokens. With `POLIER_HANDWERKER=an`, subagents without a role of their own start as the builder; the same run confirms the redirect. What this saves over a long session has not been measured yet. A word list meant to tell from the task who needs a browser or MCP exempted 235 agents in the history without need and still redirected 7 wrongly; it is not built in.

**Polier in operation.** `python messung/betrieb.py` evaluates the Polier logs of all projects in the history and reads in the session records how each question ended: declined (it prevented something unintended) or allowed (confirmation). Calls you interrupted while they ran and blocks by Claude Code's own rules are counted separately; they say nothing about the question. It also shows interventions per working day and how many sessions that ended with a red acceptance check were green in the end. Questions that came at least five times with the same reason and were never declined are named by the script as candidates for loosening; nothing is loosened automatically. These figures only come from real use. Interim result after six days in three of the author's projects: 42 questions and one block, no question declined. 20 questions came before releases and before `ssh` to the author's own server, 20 before deleting folders and branches during cleanup. The block hit helper files of Claude's own, which it then deleted one by one. So Polier demonstrably prevented nothing in that time, but no dangerous command occurred either. The questions do cost time when nobody is at the machine: for 8 of 29, more than five minutes passed between the call and its result. That is why `POLIER_FREIGEGEBEN` exists for commands that are always the same and always allowed. Acceptance check, plan, scope and roles were not in use in any of these projects.

**Hook duration.** The same report shows how long the hooks ran, as Claude Code records it in the session records: per hook the count, the median, the value 95 % stay below, and the calls that hit the time limit. The record only holds calls with output, the silent normal case is missing. The desktop app writes a number there instead of the command: the report lists such calls separately, at the places where Polier has a hook; they can also come from another plugin. A silent pass, measured directly on Windows: 117 to 158 ms per hook, about 85 ms of it for the shell and starting Python. The measurement found the code map for the task: in real sessions in a project with 834 source files, the hooks before a subagent start took 4 to 9 seconds, because every file was read again, and one hit the time limit of 15 seconds. Then the budget and the model choice are lost as well. Since 1.12.1 an index in the plugin's data folder keeps names and words per file, and only what has changed is read: in the same project 0.4 instead of 1.2 seconds for the whole hook, measured with a warm file cache, with the same output. Reading has six seconds. If that is not enough, the subagent starts without a code map, and the next start continues reading.

**Context and breaks.** Every request reads the whole context again, and after a break of more than an hour the cache has expired: the next request writes everything again, at twice the input price. In 102 of the author's main sessions from 59 days this happened 187 times, with 366,000 tokens in the median, and made up 12 % of the price weight. Calculated against Claude Code's current behaviour (compaction near 400,000 tokens): a fresh start or a compaction at every end of a turn above 300,000 tokens would have saved up to 8.5 % of the input tokens, 3.9 % by price, with 2.8 hints per day. That is the upper limit if every hint is followed; how often that happens has not been measured. Claude Code also summarises long conversations while idle by itself (`idleCompaction`); here that took effect in 7 of 32 returns above 200,000 tokens. What Polier does not build, because the history shows no need: a block against repeated check runs. In 4,535 test, lint and build runs there was not a single second run of the same command on an unchanged state, and the acceptance check does not check a green state again anyway.

**Base load.** `python messung/grundlast.py` breaks down the first request of real sessions by origin. Whatever is in it, Claude Code sends again with every further request: system text, tool schemas, the lists of skills, agents and deferred tools, instructions from MCP servers, your own instruction files and context from hooks. In eleven sessions from two weeks in the desktop app, a session started at a median of 98,000 tokens. Of these, 44,000 came from Claude Code itself and 2,700 from own instruction files. About 45,000 came from more than 50 plugins, connectors and MCP servers, 15 of them with 1,000 tokens or more. Over the whole history the base load makes up about 24 % of the input tokens: every 10,000 tokens you switch off are about 2 % less. The report states for each plugin and connector what it costs per request. Nothing is switched off, that is your decision. The tokens are converted from characters and therefore approximations. Whatever loads after the first request is missing. Sessions with a large attachment in the first prompt are left out. The report is in German.

**With and without Polier.** `python messung/messe.py` runs the same tasks with and without the plugin. With `--satz gross`, three larger ones are added (several files, rules with edge cases, a task whose obvious fix lies outside the scope); files changed outside the scope are then counted too. Measured: five small Python tasks on Haiku and the three larger ones on Sonnet, with the same model and the same task in each variant:

| Measurement | Variant | Green at once | Correction rounds by the human | Cost per run (USD) |
| --- | --- | ---: | ---: | ---: |
| Tests are visible in the project ([details](messung/ergebnisse.md)) | without Polier | 15 of 15 | 0 | 0.0069 |
| | with Polier | 15 of 15 | 0 | 0.0071 |
| Criteria that Claude does not look for by itself ([details](messung/ergebnisse-versteckt.md)) | without Polier | 8 of 10 | 2 | 0.0085 |
| | with Polier | 10 of 10 | 0 | 0.0070 |
| Three larger tasks, criteria hidden, Sonnet ([details](messung/ergebnisse-gross-versteckt.md)) | without Polier | 14 of 15 | 1 | 0.1487 |
| | with Polier | 15 of 15 | 0 | 0.1293 |
| Control: small tasks, criteria hidden, four runs per task ([details](messung/ergebnisse-kontrolle.md)) | without Polier | 19 of 20 | 1 | 0.0072 |
| | without Polier, three lines in `CLAUDE.md` | 20 of 20 | 0 | 0.0064 |
| | with Polier | 20 of 20 | 0 | 0.0068 |

Read honestly: where Claude runs the tests by itself anyway, Polier changes nothing and costs almost nothing. Where criteria apply that Claude does not check by itself, it saves the round in which you would have to report the error back. On the larger tasks on Sonnet the difference is small: one correction round saved in 15 runs, and the 13 percent lower cost on average partly depends on individual expensive runs without Polier; in the median it is 7 percent (0.131 against 0.122 USD), and with five runs per cell that can be chance. Sonnet fell into the scope trap in neither variant, so the scope guard had nothing to do. The samples are small (five runs per task and variant), and a long session with compaction has not been measured.

An independent check of these measurements (an agent without the conversation history, with only the repo and raw data) reached a harsher verdict, and the control measurement supports it. First, only Polier's stop hook runs the hidden tests: the rows above show that the hook runs, not that it is better than other ways. Second, the variant without Polier got no hint about acceptance check, plan and scope. With three lines in `CLAUDE.md`, Claude was just as often green at once and just as often within scope on these tasks as with Polier. Third, the differences are not established (8 of 10 against 10 of 10: p = 0.24), and without Polier a second measurement day gave 19 of 20 instead of 8 of 10: the variation between two days is larger than the measured effect. What Polier does beyond a hint is stop Claude when it ignores the hint. This never happened in 35 runs with a hint and is therefore not measured. The benefit for other people and projects has not been shown.

**Cost in context.** Skills and agents together take up about 350 tokens per request (up to version 1.10 it was 320, measured, and the builder's tool list costs about 30; up to version 1.9 it was 146, the three role agents cost 170; in version 1.1 it was 711). Four of the five skills are only in the context when you call them. The reviewer runs on Sonnet, reads a prepared change file instead of searching for itself and answers with at most eight findings. The sketch is produced from a short JSON description instead of written HTML. The plan takes two rounds instead of four. The error output of the acceptance check is capped at about 1,500 tokens. The hooks themselves cost no tokens and take 70 to 90 ms per call.

## Limits

Polier is a guard rail, not a safe.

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
- The project status is an excerpt by fixed rules, not a summary. It recognises headings such as "Stand", "Nächste Schritte" or "Offene …" and open checkboxes. It does not find notes in other forms, and an outdated note stays outdated; Polier states its age and whether work continued after it, and leaves it out when, according to Git, the work is more than 30 days ahead of it.
- The code map only names what is defined at the top level of a file, recognised by fixed patterns for common languages. Projects whose file names do not fit in about 1,500 characters (roughly from 80 source files) get no full one. It has only been measured on search questions in a small project.
- The code map for the task compares words. A task that only paraphrases the code in German, without a word that occurs in paths, names or content, gets none. It has been measured on search tasks in one project, and the weights come from one person's history.
- The index of the code map for the task is per folder: in a fresh worktree the first subagent start reads everything again. It is stored locally in the plugin's data folder (`CLAUDE_PLUGIN_DATA`) and contains names and words from your code. How much it saves with a cold file cache has not been measured.
- The project status and the full code map are the same for every subagent, regardless of what it was started for.
- `POLIER_SUBAGENTEN_MODELL` applies to the types `general-purpose`, `Explore` and `Plan`. Agents from plugins keep their own model. Polier's role agents never start on a more expensive model than the session.
- `POLIER_HANDWERKER=an` applies to `general-purpose` only. The builder has no browser, no MCP tools and no skills and starts no subagents. It reports such parts as open, and the session then does them itself. In the history this affected 11 % of the agents.
- The setup guards its own path, and the write guard asks when Claude changes Polier settings with Edit or Write in a `.claude/settings.json`. Through the shell this path stays open. The setup does not touch a file with comments or invalid JSON.
- The context hint cannot clear or summarise anything, a hook cannot do that. It reads the size from the end of the session record and says nothing about whether your notes really carry the status.
- The acceptance check is only as good as its criteria. `/polier:statik` finds criteria that are always green.
- The evidence check only sees commands of the main session. What a subagent or a background run has checked, it cannot confirm and then stays silent. It does not check whether a statement is correct in substance.
- The measurement scripts under `messung/` and the texts of the skills themselves are in German. Claude still answers in the language of the person.

## Requirements

- Claude Code from v2.1.295
- Python 3.9 or newer as `python3` or `python`. Standard library only, no packages.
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

Version 1.13. German and English. Command guard, write guard, scope, subagent budget, roles, compaction, project status, code map (full and for the task), subagent context, model choice for subagents, plan, sketch, plan check, acceptance check, reviewer, evidence check, report, setup, context hint and crew are done. Open: an output for Codex, measurement tasks where a hint in `CLAUDE.md` is not enough, and feedback from people who use Polier in real projects. Please report bugs and false alarms as an [issue](https://github.com/zxprimez/polier/issues), ideally with the command and the line from the Polier log.

## About this translation

This is the English version of [`README.md`](README.md). In short: Polier is a Claude Code plugin. It interviews you before building and writes a plan with machine-checkable acceptance criteria, blocks shell commands that would destroy uncommitted work, commit secrets, wipe databases or publish without asking, keeps Claude from reporting "done" while any acceptance command fails, and flags claims such as "tests pass" that nothing in the session backs up. The guards are hooks, not prompts. Free, Apache-2.0, no telemetry, no network access.

## License

[Apache-2.0](LICENSE)
