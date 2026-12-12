"""Score the answers in results/raw against the correct answers.

    python -m vera_bench.score
    python -m vera_bench.score --baseline MODEL_ID

Writes results/summary.json and results/summary.md. For every model:
valid output rate, field accuracy (all 11 fields, an invalid answer scores 0
on every field), exact-match rate (all fields right), accuracy per field and
per language, speed (median and p95 of answered calls), and run-to-run
consistency. With --baseline, each model's field accuracy is compared with
that model's, for the "within 2 points" pass mark.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from .prompt import parse_answer
from .run import load_cases
from .schema import FIELDS, field_equal, validate

PASS = {"valid_rate": 0.98, "median_s": 10.0, "p95_s": 20.0, "max_gap_points": 2.0}


def _p95(xs: list[float]) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = max(0, min(len(xs) - 1, round(0.95 * (len(xs) - 1))))
    return xs[k]


def score_model(rows: list[dict], cases: dict[str, dict]) -> dict:
    # keep the last answered row per (case, run)
    latest: dict[tuple[str, int], dict] = {}
    for r in rows:
        if r["case_id"] in cases:
            latest[(r["case_id"], r["run"])] = r
    n = len(latest)
    valid = 0
    exact = 0
    field_hits: dict[str, int] = defaultdict(int)
    lang_hits: dict[str, list[float]] = defaultdict(list)
    intent_hits: dict[str, list[float]] = defaultdict(list)
    latencies: list[float] = []
    failures = 0
    by_case: dict[str, list[str]] = defaultdict(list)
    errors: list[dict] = []
    for (cid, run), r in sorted(latest.items()):
        case = cases[cid]
        gold = case["gold"]
        if r.get("status") != 200:
            failures += 1
        else:
            latencies.append(float(r.get("latency_s") or 0))
        pred = None
        if r.get("status") == 200:
            try:
                obj = parse_answer(r.get("content"))
                if not validate(obj):
                    pred = obj
            except (ValueError, TypeError):
                pred = None
        hits = 0
        if pred is not None:
            valid += 1
            wrong = []
            for f in FIELDS:
                if field_equal(f, gold[f], pred.get(f)):
                    hits += 1
                    field_hits[f] += 1
                else:
                    wrong.append(f)
            if not wrong:
                exact += 1
            elif len(errors) < 40:
                errors.append({"case_id": cid, "run": run, "wrong": wrong})
            by_case[cid].append(json.dumps(pred, sort_keys=True, ensure_ascii=False))
        else:
            by_case[cid].append("<invalid>")
        acc = hits / len(FIELDS)
        lang_hits[case["lang"]].append(acc)
        intent_hits[gold["intent"]].append(acc)
    total_fields = n * len(FIELDS) or 1
    multi = [v for v in by_case.values() if len(v) > 1]
    return {
        "answers": n,
        "failed_calls": failures,
        "valid_rate": valid / n if n else 0.0,
        "field_accuracy": sum(field_hits.values()) / total_fields,
        "exact_match_rate": exact / n if n else 0.0,
        "per_field": {f: field_hits[f] / n if n else 0.0 for f in FIELDS},
        "per_language": {k: statistics.fmean(v) for k, v in sorted(lang_hits.items())},
        "per_intent": {k: statistics.fmean(v) for k, v in sorted(intent_hits.items())},
        "median_s": statistics.median(latencies) if latencies else None,
        "p95_s": _p95(latencies),
        "consistency": (sum(1 for v in multi if len(set(v)) == 1) / len(multi)) if multi else None,
        "sample_errors": errors,
    }


def verdict(m: dict, baseline_acc: float | None) -> dict:
    checks = {
        "valid_rate": m["valid_rate"] >= PASS["valid_rate"],
        "median_s": m["median_s"] is not None and m["median_s"] <= PASS["median_s"],
        "p95_s": m["p95_s"] is not None and m["p95_s"] <= PASS["p95_s"],
    }
    if baseline_acc is not None:
        checks["within_2_points"] = (baseline_acc - m["field_accuracy"]) * 100 <= PASS["max_gap_points"]
    return {"checks": checks, "pass": all(checks.values())}


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.1f}%"


def _sec(x: float | None) -> str:
    return "–" if x is None else f"{x:.1f} s"


def render_md(summary: dict) -> str:
    lines = [
        "# VERA extraction benchmark results",
        "",
        f"Cases: {summary['cases']} · scored {summary['scored_at']}",
        "",
        "| Model | Answers | Valid | Field accuracy | Exact match | Median | p95 | Consistent | Pass |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, m in summary["models"].items():
        v = m["verdict"]
        lines.append(
            f"| {name} | {m['answers']} | {_pct(m['valid_rate'])} | {_pct(m['field_accuracy'])} | "
            f"{_pct(m['exact_match_rate'])} | {_sec(m['median_s'])} | {_sec(m['p95_s'])} | "
            f"{_pct(m['consistency'])} | {'yes' if v['pass'] else 'no'} |"
        )
    lines += ["", "Pass marks: valid output at least 98%, median at most 10 s, p95 at most 20 s"
              + (f", field accuracy within 2 points of {summary['baseline']}." if summary.get("baseline") else ".")]
    lines += ["", "## Accuracy per field", "", "| Field | " + " | ".join(summary["models"]) + " |",
              "| --- |" + " ---: |" * len(summary["models"])]
    for f in FIELDS:
        lines.append(f"| {f} | " + " | ".join(_pct(m["per_field"][f]) for m in summary["models"].values()) + " |")
    lines += ["", "## Field accuracy per language", "", "| Language | " + " | ".join(summary["models"]) + " |",
              "| --- |" + " ---: |" * len(summary["models"])]
    langs = sorted({lg for m in summary["models"].values() for lg in m["per_language"]})
    for lg in langs:
        lines.append(f"| {lg} | " + " | ".join(_pct(m["per_language"].get(lg)) for m in summary["models"].values()) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    from datetime import datetime, timezone

    ap = argparse.ArgumentParser(description="Score the VERA extraction benchmark.")
    ap.add_argument("--cases", default="cases/cases.jsonl")
    ap.add_argument("--raw", default="results/raw")
    ap.add_argument("--out", default="results")
    ap.add_argument("--baseline", help="model id to compare field accuracy against")
    a = ap.parse_args(argv)

    cases = {c["id"]: c for c in load_cases(a.cases)}
    models: dict[str, dict] = {}
    for f in sorted(Path(a.raw).glob("*.jsonl")):
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        if rows:
            models[rows[0]["model"]] = score_model(rows, cases)
    if not models:
        raise SystemExit(f"no answers in {a.raw}")
    base_acc = models[a.baseline]["field_accuracy"] if a.baseline in models else None
    for m in models.values():
        m["verdict"] = verdict(m, base_acc)
    summary = {"cases": len(cases), "scored_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "baseline": a.baseline if base_acc is not None else None, "pass_marks": PASS, "models": models}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_md(summary)
    (out / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
