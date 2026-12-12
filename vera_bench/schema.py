"""The answer schema, a small validator and the field-by-field comparison.

The JSON Schema in ../schema/extraction.schema.json says the same thing for
other tools; this module is what the scorer uses (standard library only).
"""

from __future__ import annotations

import re
from typing import Any

INTENTS = (
    "new_booking",
    "reschedule",
    "cancellation",
    "delay",
    "address_change",
    "quote_request",
    "complaint",
    "status_question",
)

FIELDS = (
    "intent",
    "booking_ref",
    "customer_name",
    "service_date",
    "time_window",
    "from_address",
    "to_address",
    "volume_m3",
    "delay_minutes",
    "phone",
    "needs_human",
)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^\d{1,2}:\d{2}$")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate(obj: Any) -> list[str]:
    """Return a list of problems; an empty list means the answer is valid."""
    if not isinstance(obj, dict):
        return ["answer is not a JSON object"]
    errs: list[str] = []
    for f in FIELDS:
        if f not in obj:
            errs.append(f"missing key {f}")
    if errs:
        return errs
    if obj["intent"] not in INTENTS:
        errs.append("intent not one of the allowed values")
    for f in ("booking_ref", "customer_name", "from_address", "to_address", "phone"):
        if obj[f] is not None and not isinstance(obj[f], str):
            errs.append(f"{f} must be a string or null")
    sd = obj["service_date"]
    if sd is not None and not (isinstance(sd, str) and _DATE.match(sd)):
        errs.append("service_date must be YYYY-MM-DD or null")
    tw = obj["time_window"]
    if tw is not None:
        if not isinstance(tw, dict) or "start" not in tw or "end" not in tw:
            errs.append("time_window must be {start, end} or null")
        else:
            if not (isinstance(tw["start"], str) and _TIME.match(tw["start"])):
                errs.append("time_window.start must be HH:MM")
            if tw["end"] is not None and not (isinstance(tw["end"], str) and _TIME.match(tw["end"])):
                errs.append("time_window.end must be HH:MM or null")
    v = obj["volume_m3"]
    if v is not None and not _is_num(v):
        errs.append("volume_m3 must be a number or null")
    d = obj["delay_minutes"]
    if d is not None and not (_is_num(d) and float(d).is_integer()):
        errs.append("delay_minutes must be an integer or null")
    if not isinstance(obj["needs_human"], bool):
        errs.append("needs_human must be true or false")
    return errs


# --- comparison -----------------------------------------------------------

_POSTCODE = re.compile(r"\b\d{5}\b")
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def _norm_text(s: str) -> str:
    return " ".join(_NON_WORD.sub(" ", s.casefold()).split())


def _norm_addr(s: str) -> str:
    return _norm_text(_POSTCODE.sub(" ", s))


def _norm_ref(s: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", s.upper())


def _norm_phone(s: str) -> str:
    digits = re.sub(r"\D", "", s)
    if s.strip().startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = "358" + digits[1:]
    return digits


def _norm_time(s: str | None) -> str | None:
    if s is None:
        return None
    h, m = s.split(":")
    return f"{int(h):02d}:{m}"


def field_equal(field: str, gold: Any, pred: Any) -> bool:
    """True when the predicted value counts as the gold value."""
    if gold is None or pred is None:
        return gold is None and pred is None
    try:
        if field == "booking_ref":
            return _norm_ref(gold) == _norm_ref(pred)
        if field == "customer_name":
            return _norm_text(gold) == _norm_text(pred)
        if field in ("from_address", "to_address"):
            return _norm_addr(gold) == _norm_addr(pred)
        if field == "phone":
            return _norm_phone(gold) == _norm_phone(pred)
        if field == "volume_m3":
            return abs(float(gold) - float(pred)) < 0.01
        if field == "delay_minutes":
            return int(gold) == int(pred)
        if field == "time_window":
            return _norm_time(gold["start"]) == _norm_time(pred["start"]) and _norm_time(
                gold["end"]
            ) == _norm_time(pred["end"])
        return gold == pred
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
