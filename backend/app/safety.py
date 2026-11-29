"""Never store or repeat secrets. If a victim starts saying an OTP, PIN, CVV,
card number or password, we stop them and scrub it from the record."""
from __future__ import annotations

import re

SECRET_PATTERNS = [
    re.compile(r"\b(otp|o\s?t\s?p|one time password)\b[^0-9]{0,15}(\d[\d\s]{3,8}\d)", re.I),
    re.compile(r"\b(upi\s*pin|atm\s*pin|pin|mpin|cvv|cvc)\b[^0-9]{0,12}(\d[\d\s]{2,6}\d)", re.I),
    re.compile(r"\b(password|passcode|paswword)\b\s*(hai|is|:)?\s*(\S+)", re.I),
    re.compile(r"\b((?:\d[\s-]?){15}\d)\b"),                                  # 16-digit card number
]
MENTION_ONLY = re.compile(r"\b(mera|my|apna)\s+(otp|pin|upi pin|cvv|password)\s+(hai|is|tha)\b", re.I)


def find_secrets(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS) or bool(MENTION_ONLY.search(text))


def scrub(text: str) -> str:
    out = text
    for p in SECRET_PATTERNS:
        out = p.sub(lambda m: m.group(0).replace(m.group(m.lastindex or 0), "[hata diya]"), out)
    return out
