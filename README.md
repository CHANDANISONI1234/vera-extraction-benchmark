# VERA logistics extraction benchmark

A small, reproducible test of how well a language model reads the messages a
moving and logistics company gets every day, and turns them into facts an
agent can act on. Built by Nex0 Oy for VERA, as an open asset of the AIoD
Open Call 1 project. Licence: Apache-2.0.

- **320 messages** in Finnish (167), English (90) and Swedish (63): emails,
  text messages, call notes, driver messages and a web form.
- **8 intents**, 40 messages each: new booking, reschedule, cancellation,
  delay, address change, quote request, complaint, status question.
- **11 fields** per message: intent, booking reference, customer name, date,
  time window, pickup and delivery address, volume, delay, phone, and whether
  a person needs to step in.
- **Correct by construction.** Each message is written from its parameters,
  and the correct answer comes from the same parameters.
- **No real data.** Every case comes from `vera_bench/generate.py` with seed
  20261208, so you can rebuild the file yourself and get the same bytes. Names
  are common first and last names picked at random, streets are common street
  names with random house numbers, and phone numbers are random digits in
  Finnish mobile format. If one of them happens to belong to a real person,
  that is a coincidence: tell us and we will change it.

What it tests: relative dates ("huomenna", "på fredag"), Finnish and Swedish
date and decimal formats, phone numbers in many shapes, self-corrections,
and leaving a field empty instead of guessing.

## Results

First full run, 8 December 2026, on the AIoD Model Hub's four free models:
Qwen3.8-27B 99.9%, Mistral-Small-3.2-24B 98.9%, Gemma-4-E4B 98.2% field
accuracy (all pass), Gemma-4-E2B 92.5% (fails). Details in
[`results-v1.0/`](results-v1.0/README.md).

## Run it

Python 3.10 or newer, standard library only. Works with any OpenAI-compatible
endpoint. The default is the AIoD European Model Hub.

```sh
# the key: MODEL_HUB_API_KEY in the environment, or in ~/.config/vera/modelhub.env
python -m vera_bench.run --list-models

# a quick check: 5 cases, 1 run
python -m vera_bench.run --models MODEL_ID --limit 5 --runs 1

# the full benchmark: 320 cases x 3 runs per model
python -m vera_bench.run --models MODEL_A,MODEL_B,MODEL_C,MODEL_D --runs 3

# scores, and the call count
python -m vera_bench.score --baseline MODEL_A
python -m vera_bench.calls
```

A stopped run can be started again: answered cases are skipped. Every HTTP
call is written to `results/calls.jsonl` (time, model, status, speed, tokens;
never the key). That log is how the calls are counted.

## Scores

`results/summary.md` and `results/summary.json`, per model:

| Score | Meaning |
| --- | --- |
| Valid output | The reply is one JSON object with all 11 keys and the right types. A `<think>` block or a code fence around it is allowed. |
| Field accuracy | Share of the 11 fields that are right, over all answers. An invalid answer scores 0 on every field. |
| Exact match | Share of answers with all 11 fields right. |
| Median / p95 | Response time of answered calls. |
| Consistent | Share of cases where all runs gave the same answer. |

Pass marks used for VERA: valid output at least 98%, field accuracy within 2
points of the baseline model, median at most 10 s, p95 at most 20 s.

Comparison is forgiving where it should be: references, phone numbers,
addresses (postcode optional) and names are normalised before comparing.
Dates, times, numbers and the intent must be exact.

## Files

| Path | What |
| --- | --- |
| `cases/cases.jsonl` | The 320 cases with their correct answers. |
| `schema/extraction.schema.json` | The answer format as JSON Schema. |
| `vera_bench/generate.py` | Makes the cases (`python -m vera_bench.generate`; seed 20261208). |
| `vera_bench/prompt.py` | The instruction every model gets. |
| `vera_bench/run.py`, `client.py` | Runs models and logs every call. |
| `vera_bench/score.py`, `calls.py` | Scores the answers and counts the calls. |
| `tests/` | Offline tests, including a full run against a fake endpoint: `python -m unittest discover -s tests`. |

## Licence and contact

Apache-2.0, see [`LICENSE`](LICENSE). Questions, bugs and new cases: open an
issue in this repository.

Made by Nex0 Oy (https://nex0.tech/), Finland.

## Funding

VERA has received funding from EC through DeployAI (Grant Agreement no.
101146490). Funded by the European Union. Views and opinions expressed are
however those of the author(s) only and do not necessarily reflect those of
the European Union or Digital Europe Programme (DIGITAL). Neither the European
Union nor the granting authority can be held responsible for them.
