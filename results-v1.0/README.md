# Results v1.0 · 8 December 2026

The first full run of the benchmark on the AIoD European Model Hub
(`https://genai.aiodp.ai/v2`), on the four free demo models hosted by
Fraunhofer. All 3,840 scored calls were answered: no HTTP errors, no rate
limits, no answer cut off.

| Model | Field accuracy | All 11 right | Median | p95 | Pass |
| --- | ---: | ---: | ---: | ---: | --- |
| Qwen3.8-27B | 99.9% | 99.3% | 8.0 s | 14.1 s | yes |
| Mistral-Small-3.2-24B-Instruct-2506 | 98.9% | 87.6% | 2.1 s | 3.1 s | yes |
| Gemma-4-E4B-IT | 98.2% | 81.2% | 2.5 s | 3.1 s | yes |
| Gemma-4-E2B-IT | 92.5% | 58.1% | 2.5 s | 3.0 s | no (96.9% valid output) |

Baseline for "within 2 points": Qwen3.8-27B, the most accurate model. Times
were measured with all four models running at the same time.

Main misses:
- Mistral: weekday dates one day off ("this Saturday"), and a first name
  alone at the end of a message not read as the customer's name.
- Gemma-4-E4B: the Finnish sign-off "T." (terveisin) read as part of the
  name, and more mistakes on `needs_human`.
- Gemma-4-E2B: 3% of answers are not valid JSON; 77% of dates are right.

## How it was run

- Code: version 1.0 of this benchmark, `cases/cases.jsonl` (320 cases, seed 20261208).
- Host: vera-main (Nex0's EU server), Python 3.12.3. Started 13:35:30 UTC,
  last model finished 14:43:05 UTC.
- Each model: `python3 -m vera_bench.run --models <id> --runs 3 --concurrency 2`
  (temperature 0). `--max-tokens 4000` for Qwen3.8-27B, which reasons before
  answering (longest answer 1,440 tokens); 600 for the others.
- Scored with `python3 -m vera_bench.score --baseline Qwen3.8-27B`.

## Files

| File | What |
| --- | --- |
| `summary.md` | The full tables: per model, per field, per language. |
| `summary.json` | The same with per-intent scores and sample errors. |
| `calls-summary.json` | Output of `python3 -m vera_bench.calls --json` for the key on that day: 3,865 answered calls (3,840 benchmark, 20 smoke test, 4 tool-call checks, 1 model list), 2.13M prompt tokens and 0.74M completion tokens. |

The full call log (one line per call, no key and no message text) and every
raw answer are kept on the server and can be exported on request.
