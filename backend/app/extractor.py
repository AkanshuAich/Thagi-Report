"""Rule-based fact extraction from a spoken fraud story.

Works with no API keys. It reads the cleaned transcript and pulls out the fraud
type, every payment (amount + time), the bank, the payment app, and the
fraudster's phone numbers, UPI IDs, links and apps. Numbers are never guessed:
anything unsure is asked back to the user.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from . import normalize as nz
from .models import Case, Fraudster, Transaction
from .validators import clean_phone, is_valid_amount, is_valid_phone, is_valid_upi
from .vocab import CHANNELS, FRAUD_TYPES

MONEY_WORDS = r"(?:rs\.?|inr|rupaye|rupees?|rupay|rupiya|rupye|rupee)"
DEBIT_WORDS = r"(?:kat|kate|kategaye|gaye|gaya|gye|nikal|chale|debit|debited|deducted|bheje|bheja|transfer|paid|pay\s?kiya|bhej|gone|lost|cut|le liye|liye|dalwa|dalwaye|karwaye|karwa liye|shopping|payment|de diye|diye|took|taken|stolen)"
TOTAL_WORDS = re.compile(r"\b(kul|total|milakar|mila kar|sab milakar|in all|altogether|overall)\b[^\d]{0,14}$", re.I)
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\s*(am|pm|baje)?", re.I)
HOUR_RE = re.compile(r"\b(subah|dopahar|shaam|sham|raat|rat|morning|evening|night)?\s*([1-9]|1[0-2])\s*(baje|am|pm|o'?clock)\b", re.I)
UPI_FIND = re.compile(r"\b[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z][a-zA-Z0-9]{1,30}\b")
URL_FIND = re.compile(r"\b(?:https?://)?(?:www\.)?[a-z0-9\-]+\.(?:com|in|net|org|xyz|top|info|online|site|link|app|co|me|live|shop)(?:/[^\s]*)?", re.I)
PHONE_FIND = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
NUMBER_FIND = re.compile(r"(?<![\d:@.])(\d{1,9})(?![\d:@])")
EMAIL_FIND = re.compile(r"\b[\w.\-]+@[\w\-]+\.[a-z]{2,}\b", re.I)

IDENTITY_HINTS = {
    "bank": ["bank se", "bank wala", "bank manager", "from bank", "bank official"],
    "police": ["police", "cbi", "crime branch", "ed officer", "customs", "narcotics"],
    "electricity board": ["bescom", "bijli vibhag", "electricity board", "electricity department", "msedcl", "uppcl"],
    "courier company": ["fedex", "courier", "dhl", "bluedart"],
    "telecom (TRAI)": ["trai", "sim band", "sim block"],
    "customer care": ["customer care", "customer support"],
}


def _contains(text: str, phrases: list[str]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", text) for p in phrases)


def detect_fraud_type(low: str, remote_apps: list[str]) -> str:
    scores = {k: sum(1 for p in v if re.search(rf"(?<![a-z]){re.escape(p)}", low)) for k, v in FRAUD_TYPES.items()}
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "remote_access" if remote_apps else "other"
    return best


def detect_channel(low: str) -> Optional[str]:
    for name, words in CHANNELS.items():           # ordered: most specific first
        if _contains(low, words):
            return name
    return None


def detect_identity(low: str, banks: list[str]) -> Optional[str]:
    for identity, words in IDENTITY_HINTS.items():
        if _contains(low, words):
            if identity == "bank" and banks:
                return banks[0]
            return identity
    m = re.search(r"bol[ae]\s+(\w+)\s+se\s+(?:hoon|hu|hun|hai)", low)   # "bola SBI se hoon"
    if m:
        return m.group(1).upper() if len(m.group(1)) <= 5 else m.group(1).title()
    return None


def _to_24h(hour: int, minute: int, marker: str | None, period: str | None) -> str:
    marker = (marker or "").lower()
    period = (period or "").lower()
    late_night = period in {"raat", "rat", "night"} and hour <= 4          # "raat 2 baje" = 2 am
    if (marker == "pm" or period in {"dopahar", "shaam", "sham", "raat", "rat", "evening", "night"}) and not late_night:
        if hour < 12:
            hour += 12
    if marker == "am" and hour == 12:
        hour = 0
    if marker == "baje" and not period and 1 <= hour <= 7 and minute == 0:
        hour += 12          # "3 baje" in a daytime story usually means 3 pm; it is read back to confirm
    return f"{hour:02d}:{minute:02d}"


def find_times(text: str) -> list[tuple[int, str]]:
    """Return (position, 'HH:MM') for every time mentioned.

    Spoken times rarely say am/pm. Two rules, always read back to the person to confirm:
    "12:40 ... phir 1:05" means 13:05, and a bare 1-6 o'clock (no 'raat'/'subah') means afternoon.
    """
    out = []
    for m in TIME_RE.finditer(text):
        before = text[max(0, m.start() - 12):m.start()].lower()
        period = re.search(r"\b(subah|dopahar|shaam|sham|raat|rat|morning|evening|night)\s*$", before)
        h, mi = int(m.group(1)), int(m.group(2))
        marker = (m.group(3) or "").lower()
        if not period and marker not in ("am", "pm") and 1 <= h <= 6:
            h += 12
        out.append((m.start(), _to_24h(h, mi, marker if marker in ("am", "pm") else None, period.group(1) if period else None)))
    taken = {pos for pos, _ in out}
    for m in HOUR_RE.finditer(text):
        if not any(abs(m.start() - p) < 6 for p in taken):
            out.append((m.start(), _to_24h(int(m.group(2)), 0, m.group(3), m.group(1))))
    out.sort()
    fixed = []
    for pos, tm in out:
        if fixed:
            prev_h, h = int(fixed[-1][1][:2]), int(tm[:2])
            if h < prev_h and h < 12 and prev_h >= 11:
                tm = f"{h + 12:02d}:{tm[3:]}"
        fixed.append((pos, tm))
    return fixed


def _language_of(text: str) -> str:
    found = nz.detect_language(text)
    return found if found in ("en", "bn", "mr", "ta", "kn") else "hi"


def find_date(low: str) -> Optional[str]:
    today = date.today()
    if re.search(r"\b(aaj|today|abhi)\b", low):
        return today.isoformat()
    if re.search(r"\b(kal raat|kal|yesterday)\b", low) and not re.search(r"kal subah aana|kal milna", low):
        return (today - timedelta(days=1)).isoformat()
    if re.search(r"\b(parso|day before yesterday)\b", low):
        return (today - timedelta(days=2)).isoformat()
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", low)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        y = int(m.group(3)) if m.group(3) else today.year
        y = y + 2000 if y < 100 else y
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return None


def find_amounts(text: str, reserved: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return (position, rupees) for numbers that look like money, skipping phones/UTRs/times."""
    found: list[tuple[int, int]] = []
    for m in NUMBER_FIND.finditer(text):
        start, end = m.span(1)
        if any(a <= start < b for a, b in reserved):
            continue
        value = int(m.group(1))
        before = text[max(0, start - 18):start].lower()
        after = text[end:end + 22].lower()
        is_money = bool(
            re.search(MONEY_WORDS + r"\s*$", before)
            or re.match(r"\s*(?:/-|" + MONEY_WORDS + ")", after)
            or re.match(r"\s*(?:ka|ke|ki)?\s*" + DEBIT_WORDS, after)
            or re.search(DEBIT_WORDS + r"\s*(?:hue|ho gaye)?\s*$", before)
        )
        # a bare number >= 100 next to fraud verbs is very likely money
        wide = text[max(0, start - 40):end + 30].lower()
        if not is_money and value >= 100 and re.search(DEBIT_WORDS, wide):
            is_money = True
        if re.match(r"\s*(baje|am|pm|minute|min|second|sec|din|days?|ghante|hours?|baar|times|saal|years?|%)", after):
            is_money = False
        if TOTAL_WORDS.search(text[max(0, start - 22):start]):
            is_money = False          # "kul 70,000" / "total" is a sum, not another payment
        if is_money and is_valid_amount(value):
            found.append((start, value))
    return found


SPLITTERS = re.compile(r"\b(?:aur|phir|fir|uske baad|iske baad|then|and then|and|after that)\b|[,.;!?]", re.I)


def pair_amounts_and_times(text: str, amounts: list[tuple[int, int]], times: list[tuple[int, str]]) -> list[tuple[int, Optional[str]]]:
    """Give each payment the time said in the same part of the sentence.

    "12:40 ke kareeb 50,000 kat gaye aur 1:05 ke kareeb 20,000" -> (50000, 12:40), (20000, 13:05).
    A time alone in the part just before or after is used only if that part has no amount of its own.
    """
    bounds = [0] + [m.start() for m in SPLITTERS.finditer(text)] + [len(text) + 1]
    part = lambda pos: next(i for i in range(len(bounds) - 1) if bounds[i] <= pos < bounds[i + 1])
    amount_parts = {part(p) for p, _ in amounts}
    free = {i: (part(p), tm) for i, (p, tm) in enumerate(times)}
    out = []
    for pos, value in amounts:
        ap = part(pos)
        pick = None
        same = [i for i, (tp, _) in free.items() if tp == ap]
        if same:
            pick = min(same, key=lambda i: abs(times[i][0] - pos))
        else:
            for near in (ap - 1, ap + 1, ap - 2, ap + 2):
                cand = [i for i, (tp, _) in free.items() if tp == near and near not in amount_parts]
                if cand:
                    pick = cand[0]
                    break
        tm = None
        if pick is not None:
            tm = free.pop(pick)[1]
        out.append((value, tm))
    return out


def sort_by_time(txns: list[Transaction]) -> list[Transaction]:
    return sorted(txns, key=lambda t: (t.time is None, t.time or ""))


def extract(text: str, previous: Optional[Case] = None) -> Case:
    clean = nz.normalise(text)
    low = clean.lower()

    banks = nz.find_banks(clean)
    apps = nz.find_upi_apps(clean)
    remote = nz.find_remote_apps(clean)

    reserved: list[tuple[int, int]] = []
    emails = {m.group(0) for m in EMAIL_FIND.finditer(clean)}
    upi_ids = []
    for m in UPI_FIND.finditer(clean):
        if m.group(0) not in emails and is_valid_upi(m.group(0)):
            upi_ids.append(m.group(0).lower())
            reserved.append(m.span())
    phones = []
    for m in PHONE_FIND.finditer(clean):
        p = clean_phone(m.group(0))
        if is_valid_phone(p):
            phones.append(p)
            reserved.append(m.span())
    for m in re.finditer(r"\b\d{11,}\b", clean):                 # UTRs, account numbers: never amounts
        reserved.append(m.span())
    urls = [u.group(0) for u in URL_FIND.finditer(clean) if "@" not in clean[max(0, u.start() - 1):u.start()]
            and not u.group(0).lower().startswith("cybercrime.gov")]
    times = find_times(clean)
    for m in TIME_RE.finditer(clean):
        reserved.append(m.span())
    for m in HOUR_RE.finditer(clean):
        reserved.append(m.span())

    amounts = find_amounts(clean, reserved)
    txn_date = find_date(low)

    transactions = sort_by_time([
        Transaction(amount=value, time=t, date=txn_date, bank=banks[0] if banks else None,
                    app=apps[0] if apps else None, to_upi=upi_ids[0] if len(upi_ids) == 1 else None)
        for value, t in pair_amounts_and_times(clean, amounts, times)
    ])

    case = Case(
        fraud_type=detect_fraud_type(low, remote),
        channel=detect_channel(low),
        victim_bank=banks[0] if banks else None,
        transactions=transactions,
        fraudster=Fraudster(
            phones=sorted(set(phones)),
            upi_ids=sorted(set(upi_ids)),
            urls=sorted(set(urls)),
            apps=remote,
            claimed_identity=detect_identity(low, banks),
        ),
        narrative=text.strip(),
        language=_language_of(text),
    )
    return merge(previous, case) if previous else case


def _dedupe_txns(txns: list[Transaction]) -> list[Transaction]:
    out: list[Transaction] = []
    for t in txns:
        dup = next((o for o in out if o.amount == t.amount and (o.time == t.time or not o.time or not t.time)), None)
        if dup:
            for field in ("time", "date", "bank", "app", "utr", "to_upi"):
                if getattr(dup, field) is None and getattr(t, field) is not None:
                    setattr(dup, field, getattr(t, field))
        else:
            out.append(t)
    return out


def merge(old: Case, new: Case) -> Case:
    """Combine what we knew with what the user just added."""
    merged = old.model_copy(deep=True)
    if merged.fraud_type in ("other", "remote_access") and new.fraud_type not in ("other",):
        merged.fraud_type = new.fraud_type
    merged.channel = merged.channel or new.channel
    merged.victim_bank = merged.victim_bank or new.victim_bank
    merged.transactions = sort_by_time(_dedupe_txns(merged.transactions + new.transactions))
    for t in merged.transactions:
        t.bank = t.bank or merged.victim_bank
    f, g = merged.fraudster, new.fraudster
    f.phones = sorted(set(f.phones + g.phones))
    f.upi_ids = sorted(set(f.upi_ids + g.upi_ids))
    f.urls = sorted(set(f.urls + g.urls))
    f.apps = sorted(set(f.apps + g.apps))
    f.claimed_identity = f.claimed_identity or g.claimed_identity
    if new.narrative and new.narrative not in merged.narrative:
        merged.narrative = (merged.narrative + " " + new.narrative).strip()
    return merged
