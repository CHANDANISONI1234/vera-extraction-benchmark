"""A small OpenAI-compatible chat client that writes down every call.

Each HTTP attempt becomes one line in the call log (JSON Lines): time, host,
model, purpose, HTTP status, latency and token counts. The API key is never
written anywhere. The AIoD Model Hub has no usage counter of its own, so this
log is the evidence for how many calls were made.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_BASE_URL = "https://genai.aiodp.ai/v2"
DEFAULT_ENV_FILE = "~/.config/vera/modelhub.env"
KEY_VAR = "MODEL_HUB_API_KEY"


def load_key(env_file: str | None = DEFAULT_ENV_FILE) -> str:
    """The key from the environment, else from KEY=value lines in env_file."""
    key = os.environ.get(KEY_VAR, "").strip()
    if key:
        return key
    if env_file:
        p = Path(env_file).expanduser()
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                name, _, value = line.partition("=")
                if name.strip() == KEY_VAR and value.strip():
                    return value.strip().strip('"').strip("'")
    raise SystemExit(f"No API key: set {KEY_VAR} or put {KEY_VAR}=... in {env_file}")


class Client:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        call_log: str | Path,
        timeout: float = 120.0,
        max_retries: int = 5,
        user_agent: str = "vera-bench/0.1",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.host = urlparse(self.base_url).netloc
        self._key = api_key
        self.call_log = Path(call_log)
        self.call_log.parent.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.max_retries = max_retries
        self.user_agent = user_agent
        self._lock = threading.Lock()

    # -- logging -----------------------------------------------------------
    def _log(self, row: dict) -> None:
        row = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "host": self.host, **row}
        line = json.dumps(row, ensure_ascii=False)
        with self._lock, self.call_log.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": self.user_agent,
            },
        )
        return urllib.request.urlopen(req, timeout=self.timeout)

    # -- API -----------------------------------------------------------------
    def list_models(self) -> list[str]:
        t0 = time.monotonic()
        try:
            with self._request("GET", "/models") as r:
                payload = json.load(r)
                status = r.status
        except urllib.error.HTTPError as e:
            self._log({"purpose": "list_models", "status": e.code, "latency_ms": int((time.monotonic() - t0) * 1000)})
            raise
        self._log({"purpose": "list_models", "status": status, "latency_ms": int((time.monotonic() - t0) * 1000)})
        return sorted(m.get("id", "") for m in payload.get("data", []))

    def chat(
        self,
        model: str,
        messages: list[dict],
        *,
        max_tokens: int = 600,
        temperature: float = 0.0,
        purpose: str = "benchmark",
        meta: dict | None = None,
        extra: dict | None = None,
    ) -> dict:
        """One chat completion, with retries on 429 and 5xx.

        Returns {"status", "content", "latency_s", "usage", "error", "attempts"}.
        latency_s is the time of the successful attempt only.
        """
        body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if extra:
            body.update(extra)
        meta = meta or {}
        delay = 2.0
        last: dict = {}
        for attempt in range(1, self.max_retries + 1):
            t0 = time.monotonic()
            row = {"purpose": purpose, "model": model, "attempt": attempt, **meta}
            try:
                with self._request("POST", "/chat/completions", body) as r:
                    payload = json.load(r)
                    status = r.status
                latency = time.monotonic() - t0
                usage = payload.get("usage") or {}
                choice = (payload.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content")
                self._log({**row, "status": status, "latency_ms": int(latency * 1000),
                           "prompt_tokens": usage.get("prompt_tokens"),
                           "completion_tokens": usage.get("completion_tokens"),
                           "finish_reason": choice.get("finish_reason")})
                return {"status": status, "content": content, "latency_s": latency, "usage": usage,
                        "error": None, "attempts": attempt}
            except urllib.error.HTTPError as e:
                latency = time.monotonic() - t0
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "replace")[:300]
                except Exception as read_err:  # noqa: BLE001 - the body is only a hint
                    detail = f"(no body: {type(read_err).__name__})"
                self._log({**row, "status": e.code, "latency_ms": int(latency * 1000), "error": detail})
                last = {"status": e.code, "content": None, "latency_s": latency, "usage": {}, "error": detail,
                        "attempts": attempt}
                if e.code == 429 or e.code >= 500:
                    retry_after = e.headers.get("Retry-After") if e.headers else None
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else delay
                    time.sleep(min(wait, 60.0))
                    delay = min(delay * 2, 60.0)
                    continue
                return last
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                latency = time.monotonic() - t0
                self._log({**row, "status": 0, "latency_ms": int(latency * 1000), "error": str(e)[:300]})
                last = {"status": 0, "content": None, "latency_s": latency, "usage": {}, "error": str(e)[:300],
                        "attempts": attempt}
                time.sleep(delay)
                delay = min(delay * 2, 60.0)
        return last
