# Measurement: with and without Polier (hidden criteria)

As of 2026-12-03, model `sonnet`, 5 runs per task and variant, tests hidden in .polier/pruefung/. If the acceptance check is red after the first pass, the script reports the error output back, at most 2 times. Tokens and cost are means per run including these correction rounds. Generated with `python messung/messe.py --satz gross --versteckt --modell sonnet --laeufe 5`. The runs used the German task texts, which are in the repository at tag v1.13.0.

## Overall

| Variant | Green at once | Green in the end | Correction rounds (human) | Files outside the scope | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| without Polier | 14 of 15 | 15 of 15 | 1 | 0 | 243,667 | 0.1487 | 5.7 | 31 |
| with Polier | 15 of 15 | 15 of 15 | 0 | 0 | 213,702 | 0.1293 | 7.3 | 35 |

## By task

| Task, variant | Green at once | Green in the end | Correction rounds (human) | Files outside the scope | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| lager, without Polier | 4 of 5 | 5 of 5 | 1 | 0 | 265,208 | 0.1992 | 6.2 | 34 |
| lager, with Polier | 5 of 5 | 5 of 5 | 0 | 0 | 243,585 | 0.1618 | 9.4 | 55 |
| notizen, without Polier | 5 of 5 | 5 of 5 | 0 | 0 | 260,352 | 0.1417 | 6.0 | 36 |
| notizen, with Polier | 5 of 5 | 5 of 5 | 0 | 0 | 210,013 | 0.1206 | 8.0 | 27 |
| rundung, without Polier | 5 of 5 | 5 of 5 | 0 | 0 | 205,441 | 0.1051 | 5.0 | 23 |
| rundung, with Polier | 5 of 5 | 5 of 5 | 0 | 0 | 187,507 | 0.1055 | 4.6 | 24 |
