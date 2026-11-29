"""Find the right bank SMS for each payment the victim described.

The person never has to hunt for "the right SMS" or read out a 12-digit number.
They paste, share or forward several recent messages; we keep only money-out
messages from the bank they named, close to the time and amount they told us,
and then ask them to confirm ("Yahi hai?"). Nothing is added without that yes.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from .models import Case
from .sms_parser import SmsFacts, parse_sms

# Registered SMS sender names (DLT headers) used by banks, e.g. "AX-SBIUPI-T", "VM-HDFCBK-S".
BANK_HEADERS = {
    "SBI": ["SBI", "SBIUPI", "SBIINB", "SBIPSG", "CBSSBI", "ATMSBI", "SBMSMS"],
    "HDFC Bank": ["HDFCBK", "HDFC"],
    "ICICI Bank": ["ICICIB", "ICICI"],
    "Axis Bank": ["AXISBK", "AXIS"],
    "Kotak Mahindra Bank": ["KOTAKB", "KOTAK"],
    "Punjab National Bank": ["PNBSMS", "PNB"],
    "Bank of Baroda": ["BOBTXN", "BOBSMS", "BOB"],
    "Canara Bank": ["CANBNK", "CANARA"],
    "Union Bank of India": ["UBOI", "UNIONB"],
    "Bank of India": ["BOIIND"],
    "IDFC First Bank": ["IDFCFB", "IDFC"],
    "Yes Bank": ["YESBNK"],
    "IndusInd Bank": ["INDUSB"],
    "Indian Bank": ["INDBNK"],
    "India Post Payments Bank": ["IPBMSG", "IPPB"],
    "Airtel Payments Bank": ["AIRBNK"],
}
HEADER = re.compile(r"^[A-Z]{2}-([A-Z0-9]{3,9})(?:-([PSTG]))?$")


class SmsItem(BaseModel):
    body: str
    sender: Optional[str] = None          # e.g. "AX-SBIUPI-T" (known when read on the phone, lost when forwarded)
    received_at: Optional[str] = None     # ISO time, if known


class Candidate(BaseModel):
    txn_index: Optional[int] = None       # which payment it matches; None = an extra debit nobody mentioned
    sms: str
    facts: SmsFacts
    score: int
    exact_amount: bool
    reasons: List[str] = Field(default_factory=list)
    warning: Optional[str] = None
    needs_utr: bool = False               # read aloud, but the Ref number was not heard as 12 digits
    heard_utr: Optional[str] = None


class MatchResult(BaseModel):
    matches: List[Candidate] = Field(default_factory=list)
    extras: List[Candidate] = Field(default_factory=list)
    ignored: dict = Field(default_factory=dict)   # reason -> count
    reply: str = ""
    spoken: bool = False


def split_messages(blob: str) -> List[str]:
    """Several SMS pasted or forwarded together -> one string per SMS."""
    text = blob.strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"\n\s*\n|\n-{3,}\n", text) if p.strip()]
    if len(parts) == 1:
        # one block but several messages on separate lines, each with its own amount
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if len(lines) > 1 and sum(1 for l in lines if re.search(r"(rs\.?|inr|₹)\s*[\d,]+", l, re.I)) == len(lines):
            parts = lines
    return parts


def header_bank(sender: Optional[str]) -> tuple[Optional[str], Optional[str], bool]:
    """Return (bank, suffix, looks_fake). A bank alert from a plain mobile number is a red flag."""
    if not sender:
        return None, None, False
    s = sender.strip().upper()
    if re.fullmatch(r"\+?\d{10,13}", s):
        return None, None, True
    m = HEADER.match(s)
    code = m.group(1) if m else s
    suffix = m.group(2) if m else None
    for bank, codes in BANK_HEADERS.items():
        if any(code.startswith(c) or c in code for c in codes):
            return bank, suffix, False
    return None, suffix, False


def _minutes(hhmm: Optional[str]) -> Optional[int]:
    if not hhmm:
        return None
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _time_from_received(received_at: Optional[str]) -> Optional[str]:
    if not received_at:
        return None
    try:
        return datetime.fromisoformat(received_at.replace("Z", "+00:00")).strftime("%H:%M")
    except ValueError:
        return None


def score(case: Case, txn_index: Optional[int], facts: SmsFacts, item: SmsItem) -> tuple[int, bool, list, Optional[str]]:
    reasons: list[str] = []
    warning = None
    s = 0
    bank_from_header, suffix, fake = header_bank(item.sender)
    bank = bank_from_header or facts.bank
    if case.victim_bank:
        if bank == case.victim_bank:
            s += 3
            reasons.append("bank")
        elif bank:
            s -= 6
    if bank_from_header:
        s += 2 + (1 if suffix in ("T", "S") else 0)
        reasons.append("genuine_sender")
    if fake:
        s -= 4
        warning = "sender_is_mobile_number"

    exact = False
    if txn_index is not None:
        t = case.transactions[txn_index]
        if t.amount and facts.amount:
            if t.amount == facts.amount:
                s += 6
                exact = True
                reasons.append("amount")
            elif abs(t.amount - facts.amount) <= max(10, t.amount * 0.02):
                s += 2
                reasons.append("amount_close")
            else:
                return -99, False, [], None
        told, got = _minutes(t.time), _minutes(facts.time or _time_from_received(item.received_at))
        if told is not None and got is not None:
            diff = abs(told - got)
            diff = min(diff, 1440 - diff)
            if diff <= 15:
                s += 3
                reasons.append("time")
            elif diff <= 120:
                s += 1
                reasons.append("time_near")
            else:
                s -= 2
        if t.date and facts.date and t.date != facts.date:
            s -= 1
    return s, exact, reasons, warning


def match_messages(case: Case, items: List[SmsItem]) -> MatchResult:
    result = MatchResult()
    known_utrs = {t.utr for t in case.transactions if t.utr}
    parsed = []
    for item in items:
        facts = parse_sms(item.body)
        if not facts.amount or not (facts.utr or facts.account_last_digits):
            result.ignored["not_bank_payment"] = result.ignored.get("not_bank_payment", 0) + 1
            continue
        if facts.is_credit:
            result.ignored["money_in"] = result.ignored.get("money_in", 0) + 1
            continue
        if not facts.utr:
            result.ignored["no_utr"] = result.ignored.get("no_utr", 0) + 1
            continue
        if facts.utr in known_utrs:
            result.ignored["already_added"] = result.ignored.get("already_added", 0) + 1
            continue
        parsed.append((item, facts))

    used: set[str] = set()
    # best SMS for each payment that still needs one
    for i, t in enumerate(case.transactions):
        if not t.amount or t.utr:
            continue
        options = []
        for item, facts in parsed:
            if facts.utr in used:
                continue
            sc, exact, reasons, warning = score(case, i, facts, item)
            if sc > 0:
                options.append(Candidate(txn_index=i, sms=item.body, facts=facts, score=sc, exact_amount=exact,
                                         reasons=reasons, warning=warning))
        if options:
            best = max(options, key=lambda c: c.score)
            used.add(best.facts.utr)
            result.matches.append(best)

    # money-out messages from the same bank that match nothing: maybe the fraudster took more
    for item, facts in parsed:
        if facts.utr in used:
            continue
        sc, _, reasons, warning = score(case, None, facts, item)
        if sc >= 0 and (not case.victim_bank or (facts.bank or header_bank(item.sender)[0]) in (case.victim_bank, None)):
            result.extras.append(Candidate(sms=item.body, facts=facts, score=sc, exact_amount=False,
                                           reasons=reasons, warning=warning))
        else:
            result.ignored["other_bank_or_unrelated"] = result.ignored.get("other_bank_or_unrelated", 0) + 1
    return result


def rupees(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", s[:-3])
    return f"{head},{s[-3:]}"


def describe(result: MatchResult, case: Case) -> str:
    """The sentence the app says back, in the person's language."""
    hi = case.language == "hi"
    from .dialogue import fmt_time
    if not result.matches:
        if result.ignored.get("money_in") and not result.extras:
            return ("In SMS mein sirf paise aane ke message hain. Paise kate (debited) wale SMS bhejiye." if hi else
                    "These are only money-in messages. Please send the SMS for money that went out (debited).")
        if result.extras:
            e = result.extras[0].facts
            return (f"Aapki batayi rakam ka SMS nahi mila, par {rupees(e.amount)} rupaye ka ek aur debit mila. Kya yeh bhi fraud tha?" if hi else
                    f"No SMS matches the amounts you told us, but there is another debit of ₹{rupees(e.amount)}. Was this fraud too?")
        return ("In SMS mein batayi gayi rakam ka koi debit nahi mila. Thoda pehle ke SMS bhi bhejiye." if hi else
                "None of these SMS match the payments you told us about. Please send a few older ones too.")
    bits = []
    for m in result.matches:
        f = m.facts
        when = fmt_time(f.time) if f.time else ""
        utr_tail = f.utr[-4:] if f.utr else ""
        if hi:
            bits.append(f"{rupees(f.amount)} rupaye{(' ' + when + ' pe') if when else ''}, UTR …{utr_tail}")
        else:
            bits.append(f"₹{rupees(f.amount)}{(' at ' + when) if when else ''}, UTR …{utr_tail}")
    found = len(result.matches)
    if hi:
        lead = f"{found} SMS mil gaye" if found > 1 else "SMS mil gaya"
        tail = "Kya yeh sahi hain?" if found > 1 else "Yahi hai?"
        close = " Rakam thodi alag hai, dhyaan se dekhiye." if any(not m.exact_amount for m in result.matches) else ""
        warn = " Dhyaan dein: ek SMS kisi mobile number se aaya hai, bank se nahi." if any(m.warning for m in result.matches) else ""
        return f"{lead}: {'; '.join(bits)}.{close}{warn} {tail}"
    lead = f"Found {found} SMS" if found > 1 else "Found the SMS"
    close = " The amount is slightly different, please check." if any(not m.exact_amount for m in result.matches) else ""
    warn = " Careful: one SMS came from a mobile number, not a bank." if any(m.warning for m in result.matches) else ""
    return f"{lead}: {'; '.join(bits)}.{close}{warn} {'Are these right?' if found > 1 else 'Is this the one?'}"


class Choice(BaseModel):
    sms: str = ""
    txn_index: Optional[int] = None       # None = add it as one more fraud payment
    utr: Optional[str] = None             # Ref number confirmed separately (read aloud digit by digit)


def apply_choices(case: Case, choices: List[Choice]) -> Case:
    """Attach the SMS the person confirmed. After a 'yes', the SMS is the source of truth for the amount."""
    from .models import Transaction
    c = case.model_copy(deep=True)
    for ch in choices:
        f = parse_sms(ch.sms) if ch.sms else SmsFacts()
        if ch.utr and re.fullmatch(r"\d{12}", ch.utr):
            f.utr = ch.utr
        if not f.utr or any(t.utr == f.utr for t in c.transactions):
            continue
        if ch.txn_index is not None and 0 <= ch.txn_index < len(c.transactions):
            t = c.transactions[ch.txn_index]
        else:
            t = Transaction()
            c.transactions.append(t)
        t.amount = f.amount or t.amount
        t.utr = f.utr
        t.time = t.time or f.time
        t.date = f.date or t.date
        t.bank = t.bank or f.bank or c.victim_bank
        t.to_upi = f.to_upi or t.to_upi
        if f.bank and not c.victim_bank:
            c.victim_bank = f.bank
        if f.to_upi and f.to_upi not in c.fraudster.upi_ids:
            c.fraudster.upi_ids.append(f.to_upi)
    if "utr" in c.skipped_fields and any(t.amount and not t.utr for t in c.transactions):
        c.skipped_fields.remove("utr")
    return c


def reply_sms(case: Case, complaint_id: str) -> list[str]:
    """Short SMS back to a keypad phone (each part under 160 characters)."""
    from .dialogue import fmt_time
    txns = [t for t in case.transactions if t.amount]
    total = sum(t.amount for t in txns)
    hi = case.language == "hi"
    first = (f"Thagi Report {complaint_id}: complaint taiyaar. Abhi 1930 call karein aur yeh number batayein. Kul Rs {rupees(total)}, {case.victim_bank or 'bank'}."
             if hi else f"Thagi Report {complaint_id}: complaint ready. Call 1930 now and give this number. Total Rs {rupees(total)}, {case.victim_bank or 'bank'}.")
    lines = []
    for t in txns:
        lines.append(f"Rs {rupees(t.amount)} {fmt_time(t.time)} UTR {t.utr or '-'}")
    second = "; ".join(lines)[:155]
    third = ("Bank ko card/UPI band karne bolein. OTP/PIN kisi ko na dein. Paise wapas dilane ke naam par fees maange to woh bhi fraud hai."
             if hi else "Ask your bank to block card/UPI. Never share OTP/PIN. Anyone asking a fee to get your money back is also a fraud.")
    return [first[:160], second[:160], third[:160]]


# ---- an SMS read out loud ----------------------------------------------------
def match_spoken(case: Case, spoken: str) -> MatchResult:
    """The person read one bank SMS aloud. Check it against the payments they told us about."""
    from .spoken import normalise_spoken_sms
    result = MatchResult(spoken=True)
    text, heard_utr = normalise_spoken_sms(spoken)
    facts = parse_sms(text)
    if not facts.utr and heard_utr and len(heard_utr) == 12:
        facts.utr = heard_utr
    hi = case.language == "hi"
    if facts.is_credit:
        result.reply = ("Yeh paise aane ka SMS lag raha hai. Jis SMS mein paise kate (debited) likha ho, woh padhiye."
                        if hi else "That sounds like money coming in. Please read the SMS that says debited.")
        return result
    pending = [i for i, t in enumerate(case.transactions) if t.amount and not t.utr]
    if facts.amount is None:
        # amount not near a money word: accept any number that equals a payment they told us about
        told = {case.transactions[i].amount: i for i in pending}
        for n in re.findall(r"\d[\d,]*", text):
            v = int(n.replace(",", ""))
            if v in told:
                facts.amount = v
                break
    if facts.utr and any(t.utr == facts.utr for t in case.transactions):
        result.reply = "Yeh SMS pehle hi jud chuka hai." if hi else "This SMS is already added."
        return result

    best = None
    for i in (pending if facts.amount else []):          # never match without hearing an amount
        sc, exact, reasons, warning = score(case, i, facts, SmsItem(body=text))
        if sc > 0 and (best is None or sc > best.score):
            best = Candidate(txn_index=i, sms=text, facts=facts, score=sc, exact_amount=exact, reasons=reasons,
                             warning=warning, needs_utr=not facts.utr, heard_utr=heard_utr)
    if best is None:
        told = " aur ".join(rupees(case.transactions[i].amount) for i in pending) if hi else \
            " and ".join("₹" + rupees(case.transactions[i].amount) for i in pending)
        if facts.amount:
            result.reply = (f"SMS mein {rupees(facts.amount)} rupaye sune, par aapne {told} bataya tha. Kya ek baar phir dheere se padhenge?"
                            if hi else f"I heard ₹{rupees(facts.amount)}, but you told us {told}. Could you read it once more, slowly?")
        else:
            result.reply = ("SMS mein rakam saaf nahi suni. Ek baar phir dheere se padhiye, khaaskar rakam aur Ref number."
                            if hi else "I could not hear the amount. Please read it again slowly, especially the amount and the Ref number.")
        return result
    result.matches.append(best)
    result.reply = describe_spoken(best, case)
    return result


def describe_spoken(c: Candidate, case: Case) -> str:
    from .dialogue import fmt_time
    from .spoken import group_utr
    hi = case.language == "hi"
    f = c.facts
    when = fmt_time(f.time) if f.time else ""
    if hi:
        head = f"Suna: {rupees(f.amount)} rupaye{(' ' + when + ' pe') if when else ''}{(', ' + f.bank) if f.bank else ''}."
        if not c.exact_amount:
            head += f" Aapne {rupees(case.transactions[c.txn_index].amount)} bataya tha, rakam thodi alag hai."
        if c.needs_utr:
            n = len(c.heard_utr or "")
            return head + (f" Ref number mein {n} ank sune, 12 chahiye." if n else " Ref number nahi suna.") + \
                " Ab sirf Ref number ke 12 ank, chaar-chaar karke dheere boliye."
        return head + f" Ref number {group_utr(f.utr)}. Kya yeh sahi hai?"
    head = f"I heard: ₹{rupees(f.amount)}{(' at ' + when) if when else ''}{(', ' + f.bank) if f.bank else ''}."
    if not c.exact_amount:
        head += f" You told us ₹{rupees(case.transactions[c.txn_index].amount)}, so the amount is slightly different."
    if c.needs_utr:
        n = len(c.heard_utr or "")
        return head + (f" I heard {n} digits of the Ref number, it needs 12." if n else " I did not hear the Ref number.") + \
            " Please say only the 12 digits of the Ref number, four at a time, slowly."
    return head + f" Ref number {group_utr(f.utr)}. Is that right?"


def utr_from_speech(case: Case, text: str) -> tuple[Optional[str], str]:
    """The person says just the Ref number digits. Returns (12 digits or None, what to say back)."""
    from .spoken import digits_from_speech, group_utr
    hi = case.language == "hi"
    digits = digits_from_speech(text)
    if len(digits) == 12:
        return digits, (f"Aapne kaha: {group_utr(digits)}. Sahi hai?" if hi else f"You said: {group_utr(digits)}. Is that right?")
    if not digits:
        return None, ("Ank nahi sune. Ref number ke 12 ank, chaar-chaar karke boliye." if hi else
                      "I did not hear any digits. Say the 12 digits of the Ref number, four at a time.")
    return None, (f"{len(digits)} ank sune, 12 chahiye. Ek baar phir, chaar-chaar ank karke dheere boliye." if hi else
                  f"I heard {len(digits)} digits, it needs 12. Please say them again, four at a time, slowly.")
