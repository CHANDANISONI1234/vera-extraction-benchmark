"""Count the calls in the call log: the evidence for the Model Hub call KPI.

    python -m vera_bench.calls
    python -m vera_bench.calls --log results/calls.jsonl --host genai.aiodp.ai

Counts every HTTP call, and separately the answered ones (HTTP 200), per day,
per model and per purpose.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def summarize(rows: list[dict]) -> dict:
    ok = [r for r in rows if r.get("status") == 200]
    return {
        "calls": len(rows),
        "answered": len(ok),
        "rate_limited": sum(1 for r in rows if r.get("status") == 429),
        "other_errors": sum(1 for r in rows if r.get("status") not in (200, 429)),
        "answered_by_day": dict(sorted(Counter(r["ts"][:10] for r in ok).items())),
        "answered_by_model": dict(Counter(r.get("model", "-") for r in ok).most_common()),
        "answered_by_purpose": dict(Counter(r.get("purpose", "-") for r in ok).most_common()),
        "tokens": {
            "prompt": sum(r.get("prompt_tokens") or 0 for r in ok),
            "completion": sum(r.get("completion_tokens") or 0 for r in ok),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Count calls in the call log.")
    ap.add_argument("--log", default="results/calls.jsonl")
    ap.add_argument("--host", help="only calls to this host, e.g. genai.aiodp.ai")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    p = Path(a.log)
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.is_file() else []
    if a.host:
        rows = [r for r in rows if r.get("host") == a.host]
    s = summarize(rows)
    if a.json:
        print(json.dumps(s, indent=2))
        return 0
    print(f"calls {s['calls']} · answered {s['answered']} · rate-limited {s['rate_limited']} · other errors {s['other_errors']}")
    print(f"tokens: {s['tokens']['prompt']} in, {s['tokens']['completion']} out")
    for title, key in (("by day", "answered_by_day"), ("by model", "answered_by_model"), ("by purpose", "answered_by_purpose")):
        print(f"\nanswered {title}:")
        for k, v in s[key].items():
            print(f"  {k}  {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
