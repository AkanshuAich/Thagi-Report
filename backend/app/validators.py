"""Format checks for the details a complaint needs."""
from __future__ import annotations

import re

UPI_RE = re.compile(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z][a-zA-Z0-9]{1,64}$")
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
UTR_RE = re.compile(r"^\d{12}$")


def clean_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def is_valid_phone(raw: str) -> bool:
    return bool(PHONE_RE.match(clean_phone(raw)))


def is_valid_upi(raw: str) -> bool:
    return bool(UPI_RE.match(raw.strip()))


def is_valid_utr(raw: str) -> bool:
    return bool(UTR_RE.match(re.sub(r"\s", "", raw)))


def is_valid_amount(value: int | None) -> bool:
    return value is not None and 1 <= value <= 10_00_00_000   # up to ₹10 crore


def is_valid_time(value: str | None) -> bool:
    if not value:
        return False
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
    return bool(m) and int(m.group(1)) < 24 and int(m.group(2)) < 60


def validate_field(field: str, value: str) -> tuple[bool, str]:
    """Return (ok, reason_code)."""
    v = value.strip()
    if field == "upi_id":
        return (is_valid_upi(v), "upi_needs_at")
    if field == "phone":
        return (is_valid_phone(v), "phone_10_digits")
    if field == "utr":
        return (is_valid_utr(v), "utr_12_digits")
    return (bool(v), "empty")
