"""The instruction every model gets, and how a case becomes a chat request."""

from __future__ import annotations

import json
import re
from datetime import datetime

SYSTEM_PROMPT = """You extract facts from messages sent to a moving and logistics company in Finland. Messages are in Finnish, Swedish or English.

Answer with one JSON object and nothing else. It has exactly these keys:
- intent: one of "new_booking", "reschedule", "cancellation", "delay", "address_change", "quote_request", "complaint", "status_question".
- booking_ref: the booking reference written as "BK-" and its digits, or null.
- customer_name: the customer's name as written in the message, or null. A driver or dispatcher is not the customer.
- service_date: the date of the move or job as YYYY-MM-DD, or null. For a reschedule, the new date.
- time_window: {"start": "HH:MM", "end": "HH:MM" or null} in 24-hour time, or null.
- from_address: the pickup address as written, or null.
- to_address: the delivery address as written, or null.
- volume_m3: the volume in cubic metres as a number, or null.
- delay_minutes: how many minutes late a job is running, as an integer, or null.
- phone: the customer's phone number in international format without spaces, for example "+358401234567", or null. A number without a country code is Finnish.
- needs_human: true if the message reports damage or a complaint, reports a delay of 120 minutes or more, or asks to be called back; otherwise false.

Rules:
- Use null when the message does not say. Do not guess.
- Dates are written day first. Work out dates from the received date. A date without a year is the next such date on or after the received date.
- "Tomorrow" (huomenna, i morgon) is the day after the received date. A weekday on its own (perjantaina, på fredag, this Friday) is the first such weekday after the received date.
- If a message corrects itself, use the corrected value."""


def user_message(case: dict) -> str:
    received = datetime.fromisoformat(case["received_at"])
    stamp = received.strftime("%Y-%m-%d %H:%M (%A)")
    return f"Received: {stamp}\nChannel: {case['channel']}\n\nMessage:\n{case['text']}"


def messages_for(case: dict) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message(case)},
    ]


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def parse_answer(content: str | None):
    """Parse a model reply. Returns the object, or raises ValueError.

    Reasoning blocks (<think>...</think>) and one surrounding code fence are
    removed first; anything else around the JSON makes the answer invalid.
    """
    if content is None:
        raise ValueError("empty reply")
    text = _THINK.sub("", content).strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1).strip()
    return json.loads(text)
