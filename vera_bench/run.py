"""Run the benchmark against one or more models on an OpenAI-compatible endpoint.

    python -m vera_bench.run --list-models
    python -m vera_bench.run --models MODEL_A,MODEL_B --runs 3
    python -m vera_bench.run --models MODEL_A --sample 25 --purpose nightly

Answers go to results/raw/<model>.jsonl, one line per case and run. A rerun
skips what is already answered, so a run stopped by a rate limit can simply be
started again. Every HTTP call is written to results/calls.jsonl.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from .client import DEFAULT_BASE_URL, DEFAULT_ENV_FILE, Client, load_key
from .prompt import messages_for


def safe_name(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def load_cases(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _done(raw_file: Path) -> set[tuple[str, int]]:
    done: set[tuple[str, int]] = set()
    if raw_file.is_file():
        for line in raw_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("status") == 200:
                    done.add((r["case_id"], r["run"]))
    return done


def run_model(client: Client, model: str, cases: list[dict], runs: int, out_dir: Path, *,
              concurrency: int, max_tokens: int, purpose: str, json_mode: bool, progress=print) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_file = out_dir / f"{safe_name(model)}.jsonl"
    done = _done(raw_file)
    todo = [(c, r) for r in range(1, runs + 1) for c in cases if (c["id"], r) not in done]
    progress(f"{model}: {len(done)} answers on file, {len(todo)} to go")
    lock = threading.Lock()
    extra = {"response_format": {"type": "json_object"}} if json_mode else None
    stats = {"ok": 0, "failed": 0}

    def one(case: dict, run: int) -> dict:
        res = client.chat(model, messages_for(case), max_tokens=max_tokens, purpose=purpose,
                          meta={"case_id": case["id"], "run": run}, extra=extra)
        return {"case_id": case["id"], "run": run, "model": model, "status": res["status"],
                "content": res["content"], "latency_s": round(res["latency_s"], 3),
                "usage": res["usage"], "error": res["error"], "attempts": res["attempts"],
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(one, c, r) for c, r in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            row = fut.result()
            with lock, raw_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            stats["ok" if row["status"] == 200 else "failed"] += 1
            if i % 50 == 0 or i == len(futures):
                progress(f"{model}: {i}/{len(futures)} done ({stats['failed']} failed)")
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the VERA extraction benchmark.")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--env-file", default=DEFAULT_ENV_FILE, help="file with MODEL_HUB_API_KEY=...")
    ap.add_argument("--list-models", action="store_true", help="list the endpoint's models and stop")
    ap.add_argument("--models", help="comma-separated model ids")
    ap.add_argument("--cases", default="cases/cases.jsonl")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--limit", type=int, help="only the first N cases")
    ap.add_argument("--sample", type=int, help="a random sample of N cases (see --seed)")
    ap.add_argument("--seed", type=int, help="seed for --sample (default: today's date)")
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--max-tokens", type=int, default=600)
    ap.add_argument("--json-mode", action="store_true", help="ask for response_format json_object")
    ap.add_argument("--purpose", default="benchmark", help="label written to the call log")
    ap.add_argument("--out", default="results/raw")
    ap.add_argument("--call-log", default="results/calls.jsonl")
    a = ap.parse_args(argv)

    client = Client(a.base_url, load_key(a.env_file), a.call_log)
    if a.list_models:
        for m in client.list_models():
            print(m)
        return 0
    if not a.models:
        ap.error("--models is required (or use --list-models)")

    cases = load_cases(a.cases)
    if a.limit:
        cases = cases[: a.limit]
    if a.sample:
        seed = a.seed if a.seed is not None else int(datetime.now(timezone.utc).strftime("%Y%m%d"))
        cases = random.Random(seed).sample(cases, min(a.sample, len(cases)))
    total = {"ok": 0, "failed": 0}
    for model in [m.strip() for m in a.models.split(",") if m.strip()]:
        s = run_model(client, model, cases, a.runs, Path(a.out), concurrency=a.concurrency,
                      max_tokens=a.max_tokens, purpose=a.purpose, json_mode=a.json_mode)
        total["ok"] += s["ok"]
        total["failed"] += s["failed"]
    print(f"finished: {total['ok']} answered, {total['failed']} failed")
    return 0 if total["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
