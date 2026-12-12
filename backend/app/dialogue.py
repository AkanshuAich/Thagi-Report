"""What the app says back: read-back summaries, the next missing question,
corrections ("2,000 nahi, 20,000 tha") and yes / no understanding."""
from __future__ import annotations

import re
from typing import Optional

from . import normalize as nz
from .extractor import extract, find_amounts, find_times
from .models import Case, Question, Transaction
from .sms_parser import SmsFacts
from .validators import clean_phone, is_valid_phone, is_valid_upi, is_valid_utr
from .vocab import FRAUD_LABELS, NO_WORDS, YES_WORDS

T = {
    "unclear": {
        "hi": "Awaaz saaf nahi aayi. Shaant jagah par phone munh ke paas rakhkar dobara boliye.",
        "en": "I could not hear that clearly. Please move to a quiet place, hold the phone close and say it again.",
    },
    "unclear_type": {
        "hi": "Abhi bhi saaf nahi aaya. Phone munh ke paas rakhkar boliye, ya box mein likh dijiye.",
        "en": "Still not clear. Hold the phone close and speak, or type it in the box.",
    },
    "other_language": {
        "hi": "Abhi Hindi ya English mein boliye, jaldi aur bhashayein aa rahi hain.",
        "en": "Please speak in Hindi or English for now. More languages are coming soon.",
    },
    "sensitive": {
        "hi": "Ruko! OTP, PIN, CVV ya password kisi ko mat bataiye, humein bhi nahi. Humne woh hata diya hai.",
        "en": "Stop! Never share an OTP, PIN, CVV or password with anyone, not even us. We have removed it.",
    },
    "confirm": {"hi": "Kya yeh sahi hai?", "en": "Is this correct?"},
    "fixed": {"hi": "Theek hai, badal diya.", "en": "Okay, I have changed it."},
    "not_understood_fix": {
        "hi": "Kya galat hai? Jaise boliye: '2,000 nahi, 20,000 tha' ya 'SBI nahi, HDFC'.",
        "en": "What is wrong? Say it like: 'not 2,000, it was 20,000' or 'not SBI, HDFC'.",
    },
    "same_as_before": {"hi": "Yeh pehle se aise hi likha hai.", "en": "That is already what we have."},
    "remove_missing": {"hi": "{amount} rupaye ka koi payment list mein nahi hai.", "en": "There is no payment of ₹{amount} in the list."},
    "ready": {
        "hi": "Aapki complaint taiyaar hai. Abhi 1930 par call karke yeh padhiye.",
        "en": "Your complaint is ready. Call 1930 now and read this out.",
    },
    "bad_upi": {"hi": "UPI ID mein @ hona chahiye, jaise naam@ybl. Ek baar phir boliye ya SMS paste kijiye.",
                "en": "A UPI ID has an @, like name@ybl. Please say it again or paste the SMS."},
    "bad_phone": {"hi": "Phone number 10 ank ka hota hai, 6 se 9 se shuru. Dobara boliye.",
                  "en": "A phone number has 10 digits starting with 6 to 9. Please say it again."},
    "bad_utr": {"hi": "Transaction ID (UTR) 12 ank ka hota hai. Bank ka SMS paste kijiye.",
                "en": "The transaction ID (UTR) has 12 digits. Please paste the bank SMS."},
    "fraudster_unclear": {"hi": "Samajh nahi aaya. Fraudster ka number ya UPI ID boliye, ya 'nahi pata' boliye.",
                          "en": "I didn't get that. Say the fraudster's number or UPI ID, or say 'don't know'."},
    "sms_how": {"hi": "Theek hai. Bank ka SMS copy karke SMS wale box mein paste kijiye. Paste hote hi hum padh lenge.",
                "en": "Okay. Copy the bank SMS and paste it into the SMS box. We read it as soon as it lands."},
    "sms_credit": {"hi": "Yeh paise aane ka SMS hai. Paise kate (debited) wala SMS paste kijiye.",
                   "en": "This SMS is for money coming in. Please paste the SMS for money that went out (debited)."},
    "sms_no_utr": {"hi": "Is SMS mein 12 ank ka transaction ID (Ref No / UTR) nahi mila. Doosra SMS paste kijiye ya 'nahi hai' boliye.",
                   "en": "This SMS has no 12-digit transaction ID (Ref No / UTR). Paste another one or say 'I don't have it'."},
    "sms_duplicate": {"hi": "Yeh SMS pehle hi jud chuka hai.", "en": "This SMS is already added."},
    "sms_mismatch": {"hi": "Is SMS mein {sms_amount} rupaye hain, par aapne {told} bataya tha. Agar yeh bhi fraud ka payment hai to 'haan, yeh bhi' boliye. Nahi to sahi SMS paste kijiye.",
                     "en": "This SMS is for ₹{sms_amount}, but you told us {told}. If this was also taken by the fraudster, say 'yes, this too'. Otherwise paste the right SMS."},
    "sms_not_bank": {"hi": "Yeh bank ka SMS nahi lag raha. Jis SMS mein 'debited' aur 'Ref No' ho, woh paste kijiye.",
                     "en": "This does not look like a bank SMS. Paste the one that says 'debited' and has a 'Ref No'."},
    "sms_ok": {"hi": "SMS se transaction ID mil gaya: {utr}.", "en": "Got the transaction ID from the SMS: {utr}."},
    "skipped": {"hi": "Koi baat nahi, aage badhte hain.", "en": "No problem, let's move on."},
}

QUESTIONS = {
    "amount": {"hi": "Kitne rupaye gaye? Har payment ki rakam boliye.", "en": "How much money went? Say the amount of each payment."},
    "time": {"hi": "Paise kitne baje kate? Lagbhag time boliye.", "en": "Around what time was the money taken?"},
    "bank": {"hi": "Paise kis bank account se gaye?", "en": "Which bank account did the money go from?"},
    "fraudster": {"hi": "Fraudster ka phone number ya UPI ID yaad hai? Nahi pata to 'nahi pata' boliye.",
                  "en": "Do you remember the fraudster's phone number or UPI ID? If not, say 'don't know'."},
    "utr": {"hi": "Bank ka SMS paste kijiye ya screenshot se copy kijiye. Usme transaction ID (UTR) hota hai.",
            "en": "Paste the bank SMS. It has the transaction ID (UTR)."},
}
QUESTION_INPUT = {"amount": "voice", "time": "voice", "bank": "voice", "fraudster": "voice", "utr": "sms"}
DONT_KNOW = re.compile(
    r"\b(nahi pata|pata nahi|nahi yaad|yaad nahi|maloom nahi|malum nahi|nahi maloom|nahi malum|"
    r"don'?t know|do not know|not sure|don'?t remember|can'?t remember|no idea|skip|chhodo|aage|"
    r"nahi bata|nahi bolunga|nahi bolungi|nahi bataunga|nahi bataungi|nahi hai)\b", re.I)
NEGATIVE = re.compile(r"\b(nahi|nahin|nai|na|no|nope|not)\b", re.I)
PASTE_TALK = re.compile(r"\b(paste|copy|sms|message|bhej|kar diya|karta|karti|ruko|wait|ek minute)\b", re.I)


def is_decline(text: str) -> bool:
    """'nahi yaar', 'yaad nahi hai', 'nahi bolunga': the person has no answer (and nothing useful was said)."""
    if re.search(r"\d|@", text):
        return False
    return bool(DONT_KNOW.search(text) or NEGATIVE.search(text))


def t(key: str, lang: str, **kw) -> str:
    return T[key][lang].format(**kw)


def rupees(n: int) -> str:
    """Indian grouping: 149999 -> 1,49,999"""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
    return f"{head},{tail}"


def fmt_time(hhmm: str | None) -> str:
    """'13:05' -> '1:05 pm' (easier to hear and read)."""
    if not hhmm:
        return ""
    h, m = int(hhmm[:2]), hhmm[3:]
    suffix = "am" if h < 12 else "pm"
    return f"{(h % 12) or 12}:{m} {suffix}"


def summary(case: Case) -> str:
    lang = case.language
    label = FRAUD_LABELS.get(case.fraud_type, FRAUD_LABELS["other"])[lang]
    txns = [x for x in case.transactions if x.amount]
    parts = []
    for x in txns:
        bit = f"{rupees(x.amount)} rupaye" if lang == "hi" else f"₹{rupees(x.amount)}"
        if x.time:
            bit += f" {fmt_time(x.time)} pe" if lang == "hi" else f" at {fmt_time(x.time)}"
        parts.append(bit)
    total = sum(x.amount for x in txns)
    bank = case.victim_bank
    if lang == "hi":
        s = f"Aapke saath {label} hua."
        if parts:
            count = {1: "Ek", 2: "Do", 3: "Teen", 4: "Chaar", 5: "Paanch"}.get(len(parts), str(len(parts)))
            s += f" {count} payment {'gaya' if len(parts) == 1 else 'gaye'}: {', '.join(parts)}."
            if len(parts) > 1:
                s += f" Kul {rupees(total)} rupaye."
        if bank:
            s += f" {bank} account se."
        if case.fraudster.upi_ids:
            s += f" Fraudster ka UPI ID {case.fraudster.upi_ids[0]}."
        if case.fraudster.phones:
            s += f" Fraudster ka number {case.fraudster.phones[0]}."
    else:
        s = f"You faced {'an' if label[:1].lower() in 'aeiou' else 'a'} {label}."
        if parts:
            s += f" {len(parts)} payment{'s' if len(parts) > 1 else ''} went: {', '.join(parts)}."
            if len(parts) > 1:
                s += f" Total ₹{rupees(total)}."
        if bank:
            s += f" From your {bank} account."
        if case.fraudster.upi_ids:
            s += f" Fraudster UPI ID: {case.fraudster.upi_ids[0]}."
        if case.fraudster.phones:
            s += f" Fraudster number: {case.fraudster.phones[0]}."
    return s


def missing_fields(case: Case) -> list[str]:
    txns = [x for x in case.transactions if x.amount]
    need = []
    if not txns:
        need.append("amount")
    elif any(not x.time for x in txns):
        need.append("time")
    if not case.victim_bank:
        need.append("bank")
    f = case.fraudster
    if not (f.phones or f.upi_ids or f.urls):
        need.append("fraudster")
    if txns and any(not x.utr for x in txns):
        need.append("utr")
    return [n for n in need if n not in case.skipped_fields]


def next_question(case: Case) -> Optional[Question]:
    need = missing_fields(case)
    if not need:
        return None
    field = need[0]
    text = QUESTIONS[field][case.language]
    if field == "utr":
        pending = next(x for x in case.transactions if x.amount and not x.utr)
        if case.language == "hi":
            text = f"Bank ke haal ke SMS bhejiye, ya SMS padh kar sunaiye. {rupees(pending.amount)} rupaye wala SMS hum khud dhoondh lenge."
        else:
            text = f"Send your recent bank SMS, or read one out loud. We will find the one for ₹{rupees(pending.amount)} ourselves."
    return Question(field=field, text=text, input=QUESTION_INPUT[field])


def intent(text: str) -> str:
    low = f" {nz.normalise(text).lower()} "
    no = any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) for w in NO_WORDS)
    yes = any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) for w in YES_WORDS)
    if no and not re.search(r"sahi hai|correct hai", low):
        return "no"
    if yes:
        return "yes"
    return "unknown"


REMOVE_WORDS = re.compile(
    r"\b(hata|hatao|hataiye|hatayein|hata do|hata dijiye|hata dijie|nikal do|nikaal do|nikaliye|remove|delete|cancel|"
    r"nahi gaye|nahi gaya|nahi kate|nahi kata|nahi kati|did not go|didn'?t go|not deducted|wasn'?t taken|was not taken)\b", re.I)
NEGATION = re.compile(r"\b(nahi|nahin|nai|not|galat|wrong|instead|balki)\b", re.I)


def _key(c: Case) -> tuple:
    """What a correction can change (the narrative text does not count as a change)."""
    return (tuple((t.amount, t.time) for t in c.transactions), c.victim_bank,
            tuple(c.fraudster.phones), tuple(c.fraudster.upi_ids), c.fraud_type)


def _mentioned(clean: str) -> tuple[list[tuple[int, int]], list[tuple[int, str]]]:
    """Amounts (not totals, not times) and times in a correction, with positions."""
    times = find_times(clean)
    reserved = [(p, p + 5) for p, _ in times]
    amounts = find_amounts(clean, reserved)
    if not amounts:   # "70,000 nahi tha": no money word, still an amount
        for m in re.finditer(r"(?<![\d:])(\d{3,9})(?![\d:])", clean):
            if not any(a <= m.start() < b for a, b in reserved):
                if not re.search(r"\b(kul|total)\b[^\d]{0,14}$", clean[max(0, m.start() - 20):m.start()], re.I):
                    amounts.append((m.start(), int(m.group(1))))
    return amounts, times


def apply_correction(case: Case, text: str) -> tuple[Case, bool]:
    """Understand a spoken correction to the read-back.

    - remove:      "70,000 nahi gaye, hata dijiye" / "remove 70,000"
    - replace:     "20,000 nahi, 25,000 tha" / "not 12:40, 12:45" / "SBI nahi, HDFC"
    - restate:     "50,000 12:40 baje gaye aur 20,000 1:05 baje" -> the payments become exactly these
    - add a detail: a phone number, UPI ID or bank mentioned for the first time
    The person always hears the new read-back and confirms again.
    """
    from .extractor import pair_amounts_and_times, sort_by_time
    c = case.model_copy(deep=True)
    before = _key(c)
    clean = nz.normalise(text)
    low = clean.lower()
    amounts, times = _mentioned(clean)
    values = [v for _, v in amounts]
    neg = NEGATION.search(low)

    # 1. remove a payment
    if REMOVE_WORDS.search(low) and values:
        targets = set(values)
        kept = [t for t in c.transactions if t.amount not in targets]
        if len(kept) < len(c.transactions):
            c.transactions = kept
            return c, True

    # 2. "X nahi, Y" -> replace X with Y (exactly two amounts, a 'nahi' between them, the first one exists)
    if len(values) == 2 and NEGATION.search(low[amounts[0][0]:amounts[1][0]]) \
            and any(t.amount == values[0] for t in c.transactions) and len(times) == 0:
        for t in c.transactions:
            if t.amount == values[0]:
                t.amount = values[1]
                break
        return c, True
    if len(times) == 2 and not values and neg:
        for t in c.transactions:
            if t.time == times[0][1]:
                t.time = times[1][1]
                return c, True

    # 3. restating the payments with their times
    if values:
        pairs = pair_amounts_and_times(clean, amounts, times)
        old = [t for t in c.transactions if t.amount]
        if len(pairs) >= len(old) or all(tm for _, tm in pairs):
            by_amount = {t.amount: t for t in old}
            new_list = []
            for value, tm in pairs:
                t = by_amount.get(value) or next((o for o in old if tm and o.time == tm), None)
                t = t.model_copy() if t else Transaction(bank=c.victim_bank)
                t.amount, t.time = value, tm or t.time
                new_list.append(t)
            if len(pairs) < len(old):     # only some payments restated: keep the others as they were
                restated = {v for v, _ in pairs}
                new_list += [o for o in old if o.amount not in restated and not any(o.time == tm for _, tm in pairs if tm)]
            c.transactions = sort_by_time(new_list)
        elif len(values) == 1 and len(old) == 1:
            c.transactions[0].amount = values[0]
    elif len(times) == 1 and len(c.transactions) == 1:
        c.transactions[0].time = times[0][1]

    # 4. bank
    banks = nz.find_banks(clean)
    if banks:
        target = banks[-1]
        if target != c.victim_bank:
            c.victim_bank = target
            for t in c.transactions:
                t.bank = target

    # 5. new details (fraudster number / UPI ID / link)
    more = extract(text)
    f = c.fraudster
    f.phones = sorted(set(f.phones + more.fraudster.phones))
    f.upi_ids = sorted(set(f.upi_ids + more.fraudster.upi_ids))
    f.urls = sorted(set(f.urls + more.fraudster.urls))
    return c, _key(c) != before


def explain_no_change(case: Case, text: str) -> tuple[str, dict]:
    """Nothing changed: was it already right, or a payment that is not in the list, or not understood?"""
    clean = nz.normalise(text)
    amounts, _ = _mentioned(clean)
    have = {t.amount for t in case.transactions}
    values = [v for _, v in amounts]
    if REMOVE_WORDS.search(clean.lower()) and values and not (set(values) & have):
        return "remove_missing", {"amount": rupees(values[0])}
    if values and set(values) <= have:
        return "same_as_before", {}
    return "not_understood_fix", {}


def apply_answer(case: Case, field: str, text: str) -> tuple[Case, Optional[str]]:
    """Fill one missing field. Returns (case, error_key_or_None)."""
    c = case.model_copy(deep=True)
    clean = nz.normalise(text)

    if field == "utr":
        digits = re.sub(r"\D", "", text)
        if is_valid_utr(digits):
            for x in c.transactions:
                if x.amount and not x.utr:
                    x.utr = digits
                    break
            return c, None
        if digits:
            return c, "bad_utr"
        if is_decline(text) and not PASTE_TALK.search(text):
            c.skipped_fields.append(field)
            return c, None
        return c, "sms_how"          # "theek hai, paste karta hoon": not an error, just explain how

    if field != "fraudster" and is_decline(text) and not nz.find_banks(text):
        c.skipped_fields.append(field)
        return c, None

    if field == "fraudster":
        upi = re.findall(r"[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z][a-zA-Z0-9]{1,30}", clean)
        phones = [clean_phone(p) for p in re.findall(r"(?:\+?91)?[\s-]?[6-9][\d\s-]{9,12}", clean)]
        phones = [p for p in phones if is_valid_phone(p)]
        if upi and all(is_valid_upi(u) for u in upi):
            c.fraudster.upi_ids = sorted(set(c.fraudster.upi_ids + [u.lower() for u in upi]))
        if phones:
            c.fraudster.phones = sorted(set(c.fraudster.phones + phones))
        if upi or phones:
            return c, None
        if "@" in clean:
            return c, "bad_upi"
        if re.search(r"\d{4,}", clean):
            return c, "bad_phone"
        if is_decline(text):
            c.skipped_fields.append(field)
            return c, None
        merged = extract(text, c)
        if len(merged.fraudster.urls) > len(c.fraudster.urls) or len(merged.fraudster.apps) > len(c.fraudster.apps):
            return merged, None      # a new link or app name was said (an app from the story is not an answer)
        if is_decline(text):
            c.skipped_fields.append(field)
            return c, None
        return c, "fraudster_unclear"

    merged = extract(text, c)
    if field == "time" and len(c.transactions) >= 1:
        times = [v for _, v in find_times(clean)]
        empty = [x for x in merged.transactions if x.amount and not x.time]
        for x, tm in zip(empty, times):
            x.time = tm
    if field == "amount" and not any(x.amount for x in merged.transactions):
        nums = [int(n) for n in re.findall(r"(?<![\d:])\d{2,9}(?![\d:])", clean)]
        merged.transactions = [Transaction(amount=n, bank=c.victim_bank) for n in nums] or merged.transactions
    if field == "bank" and not merged.victim_bank:
        return c, None if c.victim_bank else "unclear"
    return merged, None


def check_sms(case: Case, facts: SmsFacts, force: bool = False) -> tuple[Case, str | None, dict]:
    """Attach a pasted bank SMS to the right payment. Returns (case, problem_key or None, text values).

    The SMS never silently changes what the person said: if its amount does not match any payment,
    we ask first instead of overwriting.
    """
    if not facts.looks_like_bank_sms and not (facts.amount and facts.utr):
        return case, "sms_not_bank", {}
    if facts.is_credit:
        return case, "sms_credit", {}
    if not facts.utr:
        return case, "sms_no_utr", {}
    c = case.model_copy(deep=True)
    if any(x.utr == facts.utr for x in c.transactions):
        return case, "sms_duplicate", {}

    target = next((x for x in c.transactions if x.amount == facts.amount and not x.utr), None)
    if target is None and not force:
        told = [x.amount for x in c.transactions if x.amount]
        joined = " aur ".join(rupees(a) for a in told) if case.language == "hi" else " and ".join("₹" + rupees(a) for a in told)
        return case, "sms_mismatch", {"sms_amount": rupees(facts.amount or 0), "told": joined or "-"}
    if target is None:                               # the person confirmed: one more fraud payment
        target = Transaction(amount=facts.amount)
        c.transactions.append(target)

    target.utr = facts.utr
    target.bank = target.bank or facts.bank or c.victim_bank
    target.time = target.time or facts.time
    target.date = facts.date or target.date
    target.to_upi = facts.to_upi or target.to_upi
    if facts.bank and not c.victim_bank:
        c.victim_bank = facts.bank
    if facts.to_upi and facts.to_upi not in c.fraudster.upi_ids:
        c.fraudster.upi_ids.append(facts.to_upi)
    if "utr" in c.skipped_fields:
        c.skipped_fields.remove("utr")
    return c, None, {"utr": facts.utr}
