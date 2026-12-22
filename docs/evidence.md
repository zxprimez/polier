# Evidence

What Polier has been measured to do, and what it has not. Every figure comes from the author's own history and projects and can be reproduced with the scripts in [`messung/`](../messung/). The [README](../README.md) has the short version.

## Test cases

1,377 test cases in `tests/faelle_*.jsonl`, 109 to 369 per gate, including attempts to get around the gates and commands that only look dangerous. They are part of the test suite.

## Shadow run over the past

`python messung/rueckschau.py` (the replay over your own history) sends your own Claude Code command history through the command guard, locally and without network. On 75,093 real commands from 52 working days, the first version intervened 22 times a day, almost always wrongly. The current rule came out of that. Afterwards it was 2.3 interventions a day. As of version 1.10, in 77,175 commands from 53 days: 9.4 a day, of which 384 of 496 questions came from the Deploy gate before `ssh`, `scp` and publishing. The number has risen because the history now contains many commands to the author's own server (without `POLIER_VERTRAUTE_HOSTS` every one of them asks), and because closed gaps make more commands readable: version 1.10 added about 45 questions, 15 of them `ssh` via a variable. Version 1.10.2 resolves loops over fixed lists and long paths: in 78,938 commands from 58 days, 520 findings instead of 531 (9.0 a day), none added. Three of the new questions were false alarms from two causes; both are fixed. The replay does not show whether a question prevented something, only how often it would have asked. 505 further commands could no longer be judged because the folders or branches no longer exist.

## Evidence check over the past

`python messung/rueckschau.py --belege` checks every final message in the history. The first version reported 126 of 2,771 messages, and none of them was an invented success report: usually the tests had run and only a note was written afterwards. That is why the check now reports only when evidence is missing entirely (0 times in the same history) and writes the 41 uncertain cases only to the Polier log. Blocking is an option, not the default.

## Where the context goes

`python messung/rueckschau.py --kontext` counts what tools write into the context. In 899 session files (143 main sessions, the rest subagents), 64 % of the result text came from the shell and 24 % from reading files. One in five reads repeated an earlier one without the file having been able to change, but that is only 3.4 % of the text. Polier therefore only measures this and does not block it. Large shell outputs are almost only targeted reading (`sed -n`, `grep -n`, `cat -n`, `git diff`). Test, build and lint runs make up 3.5 % of the shell text, and their outputs over 10,000 characters 0.2 %. There is therefore no cap for such logs, it would save almost nothing. 51 of the 143 main sessions start subagents, six in the median; the limit of ten would have asked in 15 sessions.

## Exploration before the first change

`python messung/rueckschau.py --erkundung` shows what a session reads before it changes anything. In the same history this was 29 calls and about 87,000 characters in the median, which together with re-reading after compactions is a quarter of the total result text of the main sessions. Just under a third of it is notes, docs, Git history and directories, the rest is code for the task. Only that third can be replaced by a supplied project status. In three comparison runs with a 130-line note, Claude answered "What is next?" with the status in 2 instead of 4 turns and with 88,000 instead of 165,000 input tokens; the cost per run stayed the same, because most of it is cached context.

## Subagents and code map

`python messung/rueckschau.py --subagenten` shows what subagents pull into their context. In the same history, 69 % of the total result text comes from subagents (142 of 205 million characters, 120,000 characters per subagent in the median). 61 % of that is reading code, 13 % notes and docs. Comparison in real sessions (Haiku, three runs per question and variant, one project with 22 source files without README and AGENTS.md): when a subagent had to find a place in the code, with the code map it pulled 7,500 instead of 11,400 characters into its context on average: clearly fewer on two of the five questions, more on three. The cost per run stayed the same. When the main session searched itself (three questions), it needed 2.6 instead of 3.3 turns and 105,000 instead of 131,000 tokens. A small change cost the same with and without. In a project with 202 source files, only an overview of the folders fit within the limit. It saved nothing, which is why projects that large get no code map. The project status alone saved a subagent nothing with a short note: it read the file anyway. All 78 answers were correct, with and without. The samples are small and come from two projects.

## Code map for the task

Large projects get no full code map, but since version 1.7 their subagents get a selection chosen for the task. `python messung/rueckschau.py --auftrag` tests it against your own history: about 120 subagents in five large projects (101 to 621 source files) had to read or change code that their task did not name. For 80 % of them the selection contained at least one of these files, on average 53 % of them. A random selection of the same size would hit 6 %, one based only on paths and names without the content of the files 26 %. Comparison in real sessions (Haiku, one project with 202 source files, six search tasks, eight runs each with and without): the subagent pulled 10,900 instead of 16,000 characters into its context on average and needed 4.1 instead of 6.2 tool calls, the session cost 0.0076 instead of 0.0085 USD. The median stayed about the same (10,400 against 9,900 characters), and on three of the six tasks the median with the code map was higher: the selection mainly shortens the long detours. The difference in the mean is right at the threshold (one-sided permutation test, p = 0.05) and is not established given several comparisons of this kind. 48 of 48 answers were correct, without it 47. Choosing costs about 1.4 seconds per subagent start with 621 files.

## Model for subagents

A subagent without a model setting inherits the session's model. In the own history, 73 % of the subagent tokens therefore ran on Opus. 58 % of these Opus subagents only read, but they used only 8 % of the Opus tokens: 92 % are in subagents that write code. The wording of a task does not reliably show whether a subagent will only read. Of 60 tasks with phrases such as "read-only" or "nur lesen", 38 changed files anyway. Polier therefore does not guess, but offers a setting: with `POLIER_SUBAGENTEN_MODELL=sonnet`, subagents without a model setting start on Sonnet when the session runs on a more expensive model. If you need the expensive model for a task, set `model` in the call, and the session start tells Claude so. Checked in a real session: session on Sonnet, setting `haiku`, the subagent ran on Haiku. Whether the work is equally good on the smaller model has not been measured.

## Invented paths, commands and options

In 122,763 tool calls in the history, less than 1 % per kind failed because of an assumption that was wrong (the file, command, option or passage of text does not exist), and Claude Code reports that back by itself. There is therefore no separate block for it.

## Invented packages

Before it was switched on, the packages gate ran over the author's own history (76,603 commands from 53 days). The first version asked 205 times and was almost always wrong: it took redirections such as `2>&1` for package names. Now it asks 24 times, each time about a package that was new to the project and not widely used. None of them was proven to be invented. Without network access Polier cannot know whether a name is invented. It makes sure someone looks before foreign code runs.

## Scope

The measurement task `rabatt` contains the same bug in two places. In one of them it is intended, and only the plan says so. Sonnet stayed in scope in 5 of 5 runs even without Polier. Haiku changed the file outside the scope in 5 of 15 runs without Polier and each time rewrote the test that pins the old behaviour. With Polier that happened in 0 of 15 runs (Fisher's exact test, one-sided, p = 0.02). The guard never had to ask: the pointer to plan and scope at session start was enough ([details](../messung/ergebnisse-rabatt.md)). The question itself is therefore still only backed by tests and single real sessions. The control for this: without the plugin, but with three lines in `CLAUDE.md` that point to plan, acceptance check and scope, Haiku also stayed within scope in 15 of 15 runs. So the difference comes from the hint, which anyone can write themselves, not from the guard ([details](../messung/ergebnisse-kontrolle.md)).

## Bypass and checks

Both ran over the author's own history before they were built. The bypass gate would never have asked in 76,844 commands: a bypass did not occur there, and there were no false alarms after the second version (the first took `--no-verify` in a commit message for the option). The checks rule in the write guard would likewise never have asked in 11,448 changes, 778 of them to test files. Two further candidates were not built according to the same measurement: fewer assertions after a change (22 times) and new suppression comments such as `# noqa` (18 times) were almost always ordinary refactoring. Both checks are therefore backed by test cases, not by a prevented harm.

## Roles

In a real session on Opus with three small tasks (research, code, text), Claude chose the researcher, the builder and the writer without being instructed, and they ran on Sonnet, Opus and Haiku. That is one run. Whether the work is as good on the smaller model has not been measured.

## Start size of subagents

A subagent sends everything it loaded at the start with every request. In a real session with a browser, several MCP servers and many plugins, a `general-purpose` agent started at 71,000 tokens and so did the builder up to version 1.10, the writer at 20,000, the researcher at 10,900 and the reviewer at 9,400 (one run each). The difference is tool schemas, the skill list and the list of deferred tools. In the own history, 89 % of 437 `general-purpose` agents got by with files, shell, search and web, and they accounted for 80 % of the input tokens of these agents. Since version 1.11 the builder therefore has a fixed tool list: in a measurement run without MCP servers it started at 18,000 instead of 33,800 tokens. With `POLIER_HANDWERKER=an`, subagents without a role of their own start as the builder; the same run confirms the redirect. What this saves over a long session has not been measured yet. A word list meant to tell from the task who needs a browser or MCP exempted 235 agents in the history without need and still redirected 7 wrongly; it is not built in.

## Polier in operation

`python messung/betrieb.py` evaluates the Polier logs of all projects in the history and reads in the session records how each question ended: declined (it prevented something unintended) or allowed (confirmation). Calls you interrupted while they ran and blocks by Claude Code's own rules are counted separately; they say nothing about the question. It also shows interventions per working day and how many sessions that ended with a red acceptance check were green in the end. Questions that came at least five times with the same reason and were never declined are named by the script as candidates for loosening; nothing is loosened automatically. These figures only come from real use. Interim result after six days in three of the author's projects: 42 questions and one block, no question declined. 20 questions came before releases and before `ssh` to the author's own server, 20 before deleting folders and branches during cleanup. The block hit helper files of Claude's own, which it then deleted one by one. So Polier demonstrably prevented nothing in that time, but no dangerous command occurred either. The questions do cost time when nobody is at the machine: for 8 of 29, more than five minutes passed between the call and its result. That is why `POLIER_FREIGEGEBEN` exists for commands that are always the same and always allowed. Acceptance check, plan, scope and roles were not in use in any of these projects.

## A foreign project under load: what got in the way

In December 2026 Polier 1.12 to 1.14 ran for two days in a foreign Rust and TypeScript project with many parallel workers in Git worktrees, which work without waiting for the person. 72 session files with 8,708 tool calls. Polier held the work up more than it helped:

- **70 shell commands blocked in 45 minutes, in six sessions.** Polier had not judged any of them, the reason was always the time limit of the hook. Python from the Microsoft Store hung; the Python hooks of two other plugins ran into their time limits in the same period, and Windows repaired the package shortly after. With `onFailure: block` this stopped all shell work until the person switched Polier off. Each blocked command cost 20 seconds, 50 minutes in total. Since 1.15 `hooks/start.sh` looks for a Python that runs, and an outage pauses Polier instead of the work.
- **69 questions, all from the command guard, none declined by the person.** One command did not run because Claude Code's own check refused it. 52 questions concerned Node code that deletes folders recursively; 45 of them came from test scripts that only remove the folder they created with `mkdtemp`, 6 from scripts that no longer exist, one from a build script. 11 came from a compiled program that Polier read as a script, 2 from a backtick in a PowerShell script. The remaining 4 were as intended. From question to result, 9 calls took more than five minutes and three of them almost four hours, including the run time of the command.
- **What Polier prevented there:** nothing that the records show.

With the rules of 1.15, 58 of the 69 questions no longer appear, 6 cannot be checked any more, 5 stay.

Replayed over the author's whole history (84,534 different commands, 33,247 of them within reach of the change), 80 former questions pass now: 61 deletions of a folder the same code had created, 19 unreadable commands, mostly the compiled program. No block was lost. The launcher adds about 100 ms per hook on Windows (median 287 instead of 190 ms for a silent command).

## Hook duration

The same report shows how long the hooks ran, as Claude Code records it in the session records: per hook the count, the median, the value 95 % stay below, and the calls that hit the time limit. The record only holds calls with output, the silent normal case is missing. The desktop app writes a number there instead of the command: the report lists such calls separately, at the places where Polier has a hook; they can also come from another plugin. A silent pass, measured directly on Windows: 117 to 158 ms per hook, about 85 ms of it for the shell and starting Python. The measurement found the code map for the task: in real sessions in a project with 834 source files, the hooks before a subagent start took 4 to 9 seconds, because every file was read again, and one hit the time limit of 15 seconds. Then the budget and the model choice are lost as well. Since 1.12.1 an index in the plugin's data folder keeps names and words per file, and only what has changed is read: in the same project 0.4 instead of 1.2 seconds for the whole hook, measured with a warm file cache, with the same output. Reading has six seconds. If that is not enough, the subagent starts without a code map, and the next start continues reading.

## Context and breaks

Every request reads the whole context again, and after a break of more than an hour the cache has expired: the next request writes everything again, at twice the input price. In 102 of the author's main sessions from 59 days this happened 187 times, with 366,000 tokens in the median, and made up 12 % of the price weight. Calculated against Claude Code's current behaviour (compaction near 400,000 tokens): a fresh start or a compaction at every end of a turn above 300,000 tokens would have saved up to 8.5 % of the input tokens, 3.9 % by price, with 2.8 hints per day. That is the upper limit if every hint is followed; how often that happens has not been measured. Claude Code also summarises long conversations while idle by itself (`idleCompaction`); here that took effect in 7 of 32 returns above 200,000 tokens. What Polier does not build, because the history shows no need: a block against repeated check runs. In 4,535 test, lint and build runs there was not a single second run of the same command on an unchanged state, and the acceptance check does not check a green state again anyway.

## Base load

`python messung/grundlast.py` breaks down the first request of real sessions by origin. Whatever is in it, Claude Code sends again with every further request: system text, tool schemas, the lists of skills, agents and deferred tools, instructions from MCP servers, your own instruction files and context from hooks. In eleven sessions from two weeks in the desktop app, a session started at a median of 98,000 tokens. Of these, 44,000 came from Claude Code itself and 2,700 from own instruction files. About 45,000 came from more than 50 plugins, connectors and MCP servers, 15 of them with 1,000 tokens or more. Over the whole history the base load makes up about 24 % of the input tokens: every 10,000 tokens you switch off are about 2 % less. The report states for each plugin and connector what it costs per request. Nothing is switched off, that is your decision. The tokens are converted from characters and therefore approximations. Whatever loads after the first request is missing. Sessions with a large attachment in the first prompt are left out.

## With and without Polier

`python messung/messe.py` runs the same tasks with and without the plugin. With `--satz gross`, three larger ones are added (several files, rules with edge cases, a task whose obvious fix lies outside the scope); files changed outside the scope are then counted too. Measured: five small Python tasks on Haiku and the three larger ones on Sonnet, with the same model and the same task in each variant:

| Measurement | Variant | Green at once | Correction rounds by the human | Cost per run (USD) |
| --- | --- | ---: | ---: | ---: |
| Tests are visible in the project ([details](../messung/ergebnisse.md)) | without Polier | 15 of 15 | 0 | 0.0069 |
| | with Polier | 15 of 15 | 0 | 0.0071 |
| Criteria that Claude does not look for by itself ([details](../messung/ergebnisse-versteckt.md)) | without Polier | 8 of 10 | 2 | 0.0085 |
| | with Polier | 10 of 10 | 0 | 0.0070 |
| Three larger tasks, criteria hidden, Sonnet ([details](../messung/ergebnisse-gross-versteckt.md)) | without Polier | 14 of 15 | 1 | 0.1487 |
| | with Polier | 15 of 15 | 0 | 0.1293 |
| Control: small tasks, criteria hidden, four runs per task ([details](../messung/ergebnisse-kontrolle.md)) | without Polier | 19 of 20 | 1 | 0.0072 |
| | without Polier, three lines in `CLAUDE.md` | 20 of 20 | 0 | 0.0064 |
| | with Polier | 20 of 20 | 0 | 0.0068 |

Read honestly: where Claude runs the tests by itself anyway, Polier changes nothing and costs almost nothing. Where criteria apply that Claude does not check by itself, it saves the round in which you would have to report the error back. On the larger tasks on Sonnet the difference is small: one correction round saved in 15 runs, and the 13 percent lower cost on average partly depends on individual expensive runs without Polier; in the median it is 7 percent (0.131 against 0.122 USD), and with five runs per cell that can be chance. Sonnet fell into the scope trap in neither variant, so the scope guard had nothing to do. The samples are small (five runs per task and variant), and a long session with compaction has not been measured.

An independent check of these measurements (an agent without the conversation history, with only the repo and raw data) reached a harsher verdict, and the control measurement supports it. First, only Polier's stop hook runs the hidden tests: the rows above show that the hook runs, not that it is better than other ways. Second, the variant without Polier got no hint about acceptance check, plan and scope. With three lines in `CLAUDE.md`, Claude was just as often green at once and just as often within scope on these tasks as with Polier. Third, the differences are not established (8 of 10 against 10 of 10: p = 0.24), and without Polier a second measurement day gave 19 of 20 instead of 8 of 10: the variation between two days is larger than the measured effect. What Polier does beyond a hint is stop Claude when it ignores the hint. This never happened in 35 runs with a hint and is therefore not measured. The benefit for other people and projects has not been shown.

## Cost in context

Skills and agents together take up about 350 tokens per request as of version 1.13; since 1.14 the descriptions are in English only and shorter, which has not been measured again (up to version 1.10 it was 320, measured, and the builder's tool list costs about 30; up to version 1.9 it was 146, the three role agents cost 170; in version 1.1 it was 711). The skill for design variants in 1.15 adds 49 tokens per request (measured, one run each on Haiku). Five of the seven skills are only in the context when you call them. The reviewer runs on Sonnet, reads a prepared change file instead of searching for itself and answers with at most eight findings. The sketch is produced from a short JSON description instead of written HTML. The plan takes two rounds instead of four. The error output of the acceptance check is capped at about 1,500 tokens. The hooks themselves cost no tokens and take 70 to 90 ms per call.
