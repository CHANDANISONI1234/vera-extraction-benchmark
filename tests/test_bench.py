"""Offline tests: the cases, the scorer, and a full run against a fake endpoint.

    python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vera_bench import calls, generate, run, score
from vera_bench.prompt import parse_answer, user_message
from vera_bench.schema import FIELDS, INTENTS, field_equal, validate

CASES_FILE = ROOT / "cases" / "cases.jsonl"


class CaseTests(unittest.TestCase):
    def setUp(self):
        self.cases = generate.generate()

    def test_deterministic_and_matches_committed_file(self):
        self.assertEqual(self.cases, generate.generate())
        committed = run.load_cases(CASES_FILE)
        self.assertEqual(self.cases, committed, "cases/cases.jsonl is stale: run python -m vera_bench.generate")

    def test_size_and_balance(self):
        self.assertGreaterEqual(len(self.cases), 300)
        for intent in INTENTS:
            self.assertEqual(sum(c["gold"]["intent"] == intent for c in self.cases), 40)
        self.assertEqual({c["lang"] for c in self.cases}, {"fi", "sv", "en"})

    def test_gold_is_valid_and_grounded(self):
        for c in self.cases:
            self.assertEqual(validate(c["gold"]), [], c["id"])
            self.assertNotIn("{", c["text"], c["id"])
            text = c["text"].casefold()
            for f in ("from_address", "to_address", "customer_name"):
                if c["gold"][f]:
                    self.assertIn(c["gold"][f].casefold(), text, (c["id"], f))
            if c["gold"]["booking_ref"]:
                digits = c["gold"]["booking_ref"][3:]
                self.assertIn(digits, c["text"], c["id"])

    def test_dates_are_after_received(self):
        for c in self.cases:
            sd = c["gold"]["service_date"]
            if sd:
                self.assertGreater(date.fromisoformat(sd), date.fromisoformat(c["received_at"][:10]), c["id"])

    def test_needs_human_rules(self):
        for c in self.cases:
            g = c["gold"]
            expected = g["intent"] == "complaint" or (g["delay_minutes"] or 0) >= 120 or "soittakaa" in c["text"].lower() \
                or "call me back" in c["text"] or "ring mig" in c["text"].lower()
            self.assertEqual(g["needs_human"], expected, c["id"])


class ScoringTests(unittest.TestCase):
    def test_field_equal_normalisation(self):
        self.assertTrue(field_equal("booking_ref", "BK-12345", "bk 12345"))
        self.assertTrue(field_equal("phone", "+358401234567", "040 123 4567"))
        self.assertTrue(field_equal("to_address", "Kauppakatu 12 B 7, 55100 Imatra", "Kauppakatu 12 B 7 Imatra"))
        self.assertTrue(field_equal("time_window", {"start": "08:00", "end": None}, {"start": "8:00", "end": None}))
        self.assertTrue(field_equal("volume_m3", 12.5, 12.5))
        self.assertFalse(field_equal("customer_name", None, "Matti"))
        self.assertFalse(field_equal("delay_minutes", 45, 40))

    def test_parse_answer(self):
        self.assertEqual(parse_answer('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_answer("<think>hmm</think>\n{\"a\": 1}"), {"a": 1})
        with self.assertRaises(ValueError):
            parse_answer("Here you go: {\"a\": 1}")

    def test_perfect_and_invalid_answers(self):
        cases = {c["id"]: c for c in generate.generate()[:20]}
        rows = [{"case_id": cid, "run": 1, "model": "m", "status": 200, "latency_s": 1.0,
                 "content": json.dumps(c["gold"])} for cid, c in cases.items()]
        m = score.score_model(rows, cases)
        self.assertEqual(m["valid_rate"], 1.0)
        self.assertEqual(m["field_accuracy"], 1.0)
        bad = [dict(r, content="not json") for r in rows]
        m = score.score_model(bad, cases)
        self.assertEqual(m["valid_rate"], 0.0)
        self.assertEqual(m["field_accuracy"], 0.0)


class FakeEndpoint(BaseHTTPRequestHandler):
    """Answers with the gold answer; the very first chat call gets a 429."""

    gold_by_message: ClassVar[dict[str, dict]] = {}
    first = True
    lock = threading.Lock()

    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, code: int, payload: dict, headers: dict | None = None):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {"data": [{"id": "fake-model"}]})

    def do_POST(self):
        assert self.headers["Authorization"] == "Bearer test-key"
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with FakeEndpoint.lock:
            if FakeEndpoint.first:
                FakeEndpoint.first = False
                self._send(429, {"error": "slow down"}, {"Retry-After": "0"})
                return
        gold = FakeEndpoint.gold_by_message[req["messages"][1]["content"]]
        self._send(200, {"choices": [{"message": {"content": json.dumps(gold)}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 400, "completion_tokens": 80}})


class EndToEndTests(unittest.TestCase):
    def test_run_score_and_count(self):
        cases = run.load_cases(CASES_FILE)[:12]
        FakeEndpoint.gold_by_message = {user_message(c): c["gold"] for c in cases}
        FakeEndpoint.first = True
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeEndpoint)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                t = Path(tmp)
                cases_file = t / "cases.jsonl"
                cases_file.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
                env = t / "key.env"
                env.write_text("MODEL_HUB_API_KEY=test-key\n", encoding="utf-8")
                base = f"http://127.0.0.1:{server.server_port}"
                common = ["--base-url", base, "--env-file", str(env), "--cases", str(cases_file),
                          "--out", str(t / "raw"), "--call-log", str(t / "calls.jsonl")]
                self.assertEqual(run.main(common + ["--models", "fake-model", "--runs", "2", "--concurrency", "3"]), 0)
                # a second run finds everything answered and makes no calls
                n_before = len((t / "calls.jsonl").read_text().splitlines())
                self.assertEqual(run.main(common + ["--models", "fake-model", "--runs", "2"]), 0)
                self.assertEqual(len((t / "calls.jsonl").read_text().splitlines()), n_before)

                score.main(["--cases", str(cases_file), "--raw", str(t / "raw"), "--out", str(t)])
                summary = json.loads((t / "summary.json").read_text())
                m = summary["models"]["fake-model"]
                self.assertEqual(m["answers"], 24)
                self.assertEqual(m["field_accuracy"], 1.0)
                self.assertEqual(m["consistency"], 1.0)
                self.assertTrue(m["verdict"]["pass"])

                rows = [json.loads(x) for x in (t / "calls.jsonl").read_text().splitlines()]
                s = calls.summarize(rows)
                self.assertEqual(s["answered"], 24)
                self.assertEqual(s["rate_limited"], 1)
                self.assertNotIn("test-key", (t / "calls.jsonl").read_text())
                self.assertEqual(len(FIELDS), 11)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
