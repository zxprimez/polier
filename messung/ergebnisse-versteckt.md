# Measurement: with and without Polier (hidden criteria)

As of 2026-12-02, model `haiku`, 2 runs per task and variant, tests hidden in .polier/pruefung/. If the acceptance check is red after the first pass, the script reports the error output back, at most 2 times. Tokens and cost are means per run including these correction rounds. Generated with `python messung/messe.py --versteckt`. The runs used the German task texts, which are in the repository at tag v1.13.0.

## Overall

| Variant | Green at once | Green in the end | Correction rounds (human) | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| without Polier | 8 of 10 | 10 of 10 | 2 | 265,344 | 0.0085 | 7.6 | 21 |
| with Polier | 10 of 10 | 10 of 10 | 0 | 245,274 | 0.0070 | 7.1 | 20 |

## By task

| Task, variant | Green at once | Green in the end | Correction rounds (human) | Tokens per run | Cost per run (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dauer, without Polier | 1 of 2 | 2 of 2 | 1 | 383,623 | 0.0124 | 9.0 | 28 |
| dauer, with Polier | 2 of 2 | 2 of 2 | 0 | 293,423 | 0.0073 | 7.0 | 21 |
| kategorien, without Polier | 1 of 2 | 2 of 2 | 1 | 273,373 | 0.0101 | 8.0 | 23 |
| kategorien, with Polier | 2 of 2 | 2 of 2 | 0 | 211,261 | 0.0066 | 6.0 | 19 |
| roemisch, without Polier | 2 of 2 | 2 of 2 | 0 | 275,040 | 0.0080 | 6.5 | 25 |
| roemisch, with Polier | 2 of 2 | 2 of 2 | 0 | 275,202 | 0.0076 | 6.5 | 24 |
| seiten, without Polier | 2 of 2 | 2 of 2 | 0 | 208,477 | 0.0061 | 8.5 | 13 |
| seiten, with Polier | 2 of 2 | 2 of 2 | 0 | 279,373 | 0.0074 | 9.0 | 20 |
| slug, without Polier | 2 of 2 | 2 of 2 | 0 | 186,211 | 0.0060 | 6.0 | 16 |
| slug, with Polier | 2 of 2 | 2 of 2 | 0 | 167,114 | 0.0059 | 7.0 | 16 |
