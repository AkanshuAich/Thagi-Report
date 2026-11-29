"""Understand a bank SMS that the person reads out loud.

Some people cannot forward or paste an SMS, but they can read it. Speech turns
"Ref no 4335 1288 7601" into many shapes: "ref number four three three five,
one two double eight, seven six zero one", "chaar teen teen paanch ...",
"forty nine thousand nine hundred ninety nine rupees". This module turns that
back into something the normal SMS reader understands.
"""
from __future__ import annotations

import re
from typing import Optional

from .normalize import romanise_devanagari

DIGIT_WORDS = {
    # English
    # (no "to", "for", "no": they sound like digits but are ordinary words in an SMS; guessing a digit is worse than asking)
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    # Hindi / Hinglish
    "shunya": "0", "shoonya": "0", "sunya": "0", "ek": "1", "do": "2", "teen": "3", "tin": "3", "char": "4",
    "chaar": "4", "paanch": "5", "panch": "5", "pach": "5", "chhe": "6", "chhah": "6", "che": "6", "chah": "6",
    "saat": "7", "aath": "8", "ath": "8", "nau": "9",
}
REPEAT = {"double": 2, "dabal": 2, "dubble": 2, "triple": 3, "tripal": 3}

ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
        "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "lac": 100000, "crore": 10000000}

REF_WORDS = re.compile(
    r"\b(ref(?:erence)?\s*(?:no|number|num)?|refno|utr(?:\s*(?:no|number))?|rrn|upi\s*ref(?:\s*no)?|"
    r"transaction\s*(?:id|number|no)|txn\s*(?:id|no)?)\b\.?\s*:?\s*", re.I)


def digits_from_speech(text: str) -> str:
    """'four three three five, one two double eight' / '4335 1288 7601' / 'chaar teen teen' -> '43351288...'."""
    t = romanise_devanagari(text).lower()
    tokens = re.findall(r"\d+|[a-z]+", t)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            out.append(tok)
        elif tok in REPEAT and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            d = nxt if nxt.isdigit() and len(nxt) == 1 else DIGIT_WORDS.get(nxt)
            if d:
                out.append(d * REPEAT[tok])
                i += 1
        elif tok in DIGIT_WORDS:
            out.append(DIGIT_WORDS[tok])
        i += 1
    return "".join(out)


def english_number(words: list[str]) -> Optional[int]:
    """'forty nine thousand nine hundred ninety nine' -> 49999."""
    total, current, seen = 0, 0, False
    for w in words:
        if w in ONES:
            current += ONES[w]
        elif w in TENS:
            current += TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w in SCALES:
            total += (current or 1) * SCALES[w]
            current = 0
        elif w == "and":
            continue
        else:
            return None
        seen = True
    return total + current if seen else None


NUMBER_WORD = "|".join(sorted(list(ONES) + list(TENS) + list(SCALES) + ["and"], key=len, reverse=True))
ENGLISH_RUN = re.compile(rf"\b((?:(?:{NUMBER_WORD})[\s-]+)*(?:{NUMBER_WORD}))\b", re.I)


def _replace_english_amounts(text: str) -> str:
    def repl(m: re.Match) -> str:
        words = [w for w in re.split(r"[\s-]+", m.group(1).lower()) if w]
        if not any(w in SCALES or w in TENS or w in ("ten", "eleven", "twelve") for w in words):
            return m.group(1)          # "one two three" is digits, not an amount: leave it for digit reading
        n = english_number(words)
        return str(n) if n else m.group(1)
    return ENGLISH_RUN.sub(repl, text)


def normalise_spoken_sms(text: str) -> tuple[str, Optional[str]]:
    """Return (text the SMS reader can parse, the Ref/UTR digits heard or None)."""
    t = romanise_devanagari(text)
    t = re.sub(r"\ba\s*/?\s*c\b|\baccount\b", "A/c", t, flags=re.I)
    t = re.sub(r"\brupees?\b|\brupaye\b|\brupay\b", "Rs", t, flags=re.I)

    # the Ref number: everything spoken after "ref no" until we have 12 digits or the words stop being digits
    utr: Optional[str] = None
    m = REF_WORDS.search(t)
    if m:
        tail = t[m.end():]
        tokens = re.findall(r"\d+|[A-Za-z]+|[^\sA-Za-z\d]", tail)
        taken, digits = [], ""
        for tok in tokens:
            low = tok.lower()
            if tok.isdigit() or low in DIGIT_WORDS or low in REPEAT:
                taken.append(tok)
                digits = digits_from_speech(" ".join(taken))
                if len(digits) >= 12:
                    break
            elif tok in ",.-" and taken:
                continue
            elif taken:
                break
        utr = digits or None
        consumed = 0
        if taken:
            last = taken[-1]
            pos = tail.find(last, 0)
            for tok in taken:
                pos = tail.find(tok, consumed)
                consumed = pos + len(tok)
        t = t[:m.start()] + f" Ref No {utr or ''} " + tail[consumed:]

    t = _replace_english_amounts(t)
    t = re.sub(r"(?<=\d)\s*point\s*(zero|oh|0)\s*(zero|oh|0)\b", ".00", t, flags=re.I)
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)                 # "49 999" -> "49999"
    t = re.sub(r"\b(\d[\d,]*(?:\.\d{1,2})?)\s*Rs\b", r"Rs \1", t)      # "4,999 rupaye" -> "Rs 4,999"
    return re.sub(r"\s+", " ", t).strip(), utr


def group_utr(utr: str) -> str:
    """'433512887601' -> '4335 1288 7601' (how we read it back)."""
    return " ".join(utr[i:i + 4] for i in range(0, len(utr), 4))
