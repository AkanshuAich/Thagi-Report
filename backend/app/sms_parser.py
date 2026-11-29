"""Read a pasted bank SMS and pull out the exact UTR, amount, bank and receiver.

Long numbers (UTR, account digits) come from here, never from speech, because
speech-to-text can drop or swap a digit.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

from .normalize import find_banks

AMOUNT = re.compile(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
# SBI style: "A/C X4521 debited by 49999.00", HDFC style: "Sent Rs.500", others: "debited for INR 1,000"
VERB_AMOUNT = re.compile(r"(?:debited|credited|deducted|paid|sent|transferred|withdrawn)\s+(?:by|for|of|with)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d{1,2})?)", re.I)
NOT_THE_AMOUNT = re.compile(r"(bal|balance|limit|above|off|upto|up to|min)\W*$", re.I)


def _amount(text: str) -> Optional[int]:
    m = VERB_AMOUNT.search(text)
    if m and re.search(r"\d", m.group(1)):
        return int(float(m.group(1).replace(",", "")))
    for m in AMOUNT.finditer(text):
        if not NOT_THE_AMOUNT.search(text[max(0, m.start() - 14):m.start()]):
            return int(float(m.group(1).replace(",", "")))
    return None
UTR = re.compile(r"(?:utr|upi\s*ref(?:erence)?(?:\s*no)?|ref(?:\.|erence)?\s*(?:no\.?|number)?|rrn|txn\s*(?:id|no)?|imps\s*ref)[\s.:#-]*(\d{12})", re.I)
ANY12 = re.compile(r"(?<!\d)(\d{12})(?!\d)")
ACCOUNT = re.compile(r"(?:a/?c|acct|account)(?:\s*no\.?)?\s*(?:x+|\*+|ending\s*)?\s*[x*]*(\d{3,6})", re.I)
VPA = re.compile(r"(?:to|vpa|trf to|paid to)\s*:?\s*([a-zA-Z0-9.\-_]{2,64}@[a-zA-Z][a-zA-Z0-9]{1,30})", re.I)
DATE = re.compile(r"\b(\d{1,2})[-/ ](\d{1,2}|[A-Za-z]{3})[-/ ](\d{2,4})\b|\b(\d{1,2})([A-Za-z]{3})(\d{2,4})\b")
TIME = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::\d{2})?\b")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


class SmsFacts(BaseModel):
    amount: Optional[int] = None
    utr: Optional[str] = None
    bank: Optional[str] = None
    account_last_digits: Optional[str] = None
    to_upi: Optional[str] = None
    date: Optional[str] = None
    time: Optional[str] = None
    is_debit: bool = True
    is_credit: bool = False
    looks_like_bank_sms: bool = False


def parse_sms(sms: str) -> SmsFacts:
    facts = SmsFacts()
    text = sms.strip()
    low = text.lower()
    debit = re.search(r"\b(debited|debit|deducted|paid|sent|transferred|withdrawn|spent|trf to|dr\b)", low)
    credit = re.search(r"\b(credited|credit|received|reached|deposited|salary|refund(ed)?|cashback|cr\b)", low)
    facts.is_credit = bool(credit and not debit)
    facts.is_debit = bool(debit) or not credit

    facts.amount = _amount(text)
    m = UTR.search(text) or ANY12.search(text)
    if m:
        facts.utr = m.group(1)
    banks = find_banks(text)
    facts.bank = banks[0] if banks else None
    m = ACCOUNT.search(text)
    if m:
        facts.account_last_digits = m.group(1)[-4:]
    m = VPA.search(text)
    if m:
        facts.to_upi = m.group(1).lower()
    m = DATE.search(text)
    if m:
        d, mo, y = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
        mo_num = MONTHS.get(mo.lower()[:3]) if mo.isalpha() else int(mo)
        y_num = int(y) + 2000 if len(y) == 2 else int(y)
        if mo_num and 1 <= mo_num <= 12 and 1 <= int(d) <= 31:
            facts.date = f"{y_num:04d}-{mo_num:02d}-{int(d):02d}"
    m = TIME.search(text)
    if m:
        facts.time = f"{int(m.group(1)):02d}:{m.group(2)}"
    facts.looks_like_bank_sms = bool(facts.amount and (facts.utr or facts.account_last_digits))
    return facts
