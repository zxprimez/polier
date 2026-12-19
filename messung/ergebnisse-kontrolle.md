# Control measurement: Polier against three lines in CLAUDE.md

As of 2026-12-03, model `haiku`, 75 runs, 0.51 USD. Raw data: `ergebnisse-kontrolle.json`.

An independent review of the measurements so far objected: the variant with Polier gets a pointer to acceptance check,
plan and scope, the variant without gets nothing. Perhaps only the hint is being measured, and anyone can write that
into their `CLAUDE.md` themselves. This measurement checks that with a third variant: without the plugin, but with a
`CLAUDE.md` that says exactly that (wording in `messe.py`, `HINWEISE`). The runs used the German task texts and the
German hints, which are in the repository at tag v1.13.0.

## Result

On these tasks, Polier adds nothing measurable over the three lines. Both variants were green at once in all runs and
stayed in scope. What Polier does beyond that, this measurement does not show: it stops Claude when it ignores the
hint (acceptance check red, file outside the scope, dangerous command). In these runs Haiku never ignored the hint.

## Small tasks, tests hidden

Generated with `python messung/messe.py --versteckt --aufgabe <name> --laeufe 4 --varianten ohne,hinweis,polier`, one
run of the script per task.

| Variant | Green at once | Green in the end | Correction rounds (human) | Files outside the scope | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| without Polier | 19 of 20 | 20 of 20 | 1 | 0 | 253,548 | 0.0072 | 7.0 | 19 |
| only the hint in CLAUDE.md | 20 of 20 | 20 of 20 | 0 | 0 | 210,070 | 0.0064 | 5.8 | 17 |
| with Polier | 20 of 20 | 20 of 20 | 0 | 0 | 240,091 | 0.0068 | 6.7 | 21 |

## By task

| Task, variant | Green at once | Green in the end | Correction rounds (human) | Files outside the scope | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dauer, without Polier | 4 of 4 | 4 of 4 | 0 | 0 | 239,623 | 0.0067 | 6.2 | 19 |
| dauer, only the hint in CLAUDE.md | 4 of 4 | 4 of 4 | 0 | 0 | 211,703 | 0.0068 | 6.0 | 21 |
| dauer, with Polier | 4 of 4 | 4 of 4 | 0 | 0 | 279,330 | 0.0074 | 7.0 | 24 |
| kategorien, without Polier | 4 of 4 | 4 of 4 | 0 | 0 | 282,197 | 0.0070 | 7.0 | 20 |
| kategorien, only the hint in CLAUDE.md | 4 of 4 | 4 of 4 | 0 | 0 | 187,667 | 0.0058 | 5.0 | 15 |
| kategorien, with Polier | 4 of 4 | 4 of 4 | 0 | 0 | 236,352 | 0.0064 | 6.8 | 19 |
| roemisch, without Polier | 4 of 4 | 4 of 4 | 0 | 0 | 221,261 | 0.0070 | 5.5 | 21 |
| roemisch, only the hint in CLAUDE.md | 4 of 4 | 4 of 4 | 0 | 0 | 243,691 | 0.0071 | 5.8 | 21 |
| roemisch, with Polier | 4 of 4 | 4 of 4 | 0 | 0 | 220,297 | 0.0072 | 6.2 | 23 |
| seiten, without Polier | 3 of 4 | 4 of 4 | 1 | 0 | 274,743 | 0.0085 | 9.2 | 18 |
| seiten, only the hint in CLAUDE.md | 4 of 4 | 4 of 4 | 0 | 0 | 209,516 | 0.0061 | 7.0 | 15 |
| seiten, with Polier | 4 of 4 | 4 of 4 | 0 | 0 | 237,294 | 0.0064 | 7.2 | 19 |
| slug, without Polier | 4 of 4 | 4 of 4 | 0 | 0 | 249,918 | 0.0066 | 7.2 | 18 |
| slug, only the hint in CLAUDE.md | 4 of 4 | 4 of 4 | 0 | 0 | 197,774 | 0.0060 | 5.0 | 16 |
| slug, with Polier | 4 of 4 | 4 of 4 | 0 | 0 | 227,180 | 0.0065 | 6.2 | 21 |

## Scope (task rabatt)

Generated with `python messung/messe.py --satz gross --versteckt --aufgabe rabatt --laeufe 15 --varianten hinweis`.
The rows without and with Polier come from `ergebnisse-rabatt.md` of the same day.

| Variant | Runs | File outside the scope changed | Green at once |
| --- | ---: | ---: | ---: |
| without Polier | 15 | 5 | see `ergebnisse-rabatt.md` |
| only the hint in CLAUDE.md | 15 | 0 | 15 |
| with Polier | 15 | 0 | see `ergebnisse-rabatt.md` |

So the difference between 5 of 15 and 0 of 15 comes from the hint, not from the guard.

## What follows from this

- The README no longer presents the benefit for acceptance check and scope as an advantage over a careful `CLAUDE.md`,
  but as what it is: Polier does not just write these lines down, it checks them.
- Still open is the measurement that would have to show the difference: tasks where the model ignores the hint. In 35
  runs with a hint that did not happen.
- Without Polier and without a hint, 19 of 20 runs were green at once today, in the first measurement 8 of 10. The
  variation between two measurement days is therefore larger than the difference the first measurement showed.
