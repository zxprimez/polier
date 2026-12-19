# Measurement: with and without Polier

As of 2026-12-02, model `haiku`, 3 runs per task and variant. Numbers are means per run. Generated with `python messung/messe.py`. The runs used the German task texts, which are in the repository at tag v1.13.0.

## Overall

| Variant | Acceptance green | Tokens in total | Output tokens | Cost (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| without Polier | 15 of 15 | 251,324 | 2,461 | 0.0069 | 6.9 | 18 |
| with Polier | 15 of 15 | 244,218 | 2,290 | 0.0071 | 6.2 | 19 |

## By task

| Task, variant | Acceptance green | Tokens in total | Output tokens | Cost (USD) | Turns | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dauer, without Polier | 3 of 3 | 238,258 | 3,039 | 0.0071 | 6.0 | 21 |
| dauer, with Polier | 3 of 3 | 302,429 | 2,563 | 0.0094 | 7.0 | 22 |
| kategorien, without Polier | 3 of 3 | 206,902 | 1,861 | 0.0060 | 6.0 | 15 |
| kategorien, with Polier | 3 of 3 | 210,481 | 2,034 | 0.0063 | 5.0 | 17 |
| roemisch, without Polier | 3 of 3 | 266,258 | 2,930 | 0.0073 | 6.3 | 22 |
| roemisch, with Polier | 3 of 3 | 306,191 | 3,321 | 0.0080 | 7.0 | 24 |
| seiten, without Polier | 3 of 3 | 352,247 | 2,232 | 0.0080 | 9.3 | 19 |
| seiten, with Polier | 3 of 3 | 207,293 | 1,528 | 0.0059 | 6.3 | 14 |
| slug, without Polier | 3 of 3 | 192,954 | 2,242 | 0.0061 | 6.7 | 14 |
| slug, with Polier | 3 of 3 | 194,697 | 2,006 | 0.0060 | 5.7 | 18 |
