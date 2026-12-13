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
from .i18n import PHRASE, STRINGS, local_time, pick
from .llm import llm_configured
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
        "hi": "Yeh bhasha abhi nahi aati. Hindi, English, বাংলা, मराठी, தமிழ் ya ಕನ್ನಡ mein boliye. Aur bhashayein jaldi aa rahi hain.",
        "en": "We don't support this language yet. Please speak in Hindi, English, বাংলা, मराठी, தமிழ் or ಕನ್ನಡ. More are coming soon.",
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
    return pick(T[key], lang).format(**kw)


for _lang, _table in STRINGS.items():                       # Bengali, Marathi, Tamil, Kannada (app/i18n.py)
    for _key, _text in _table.items():
        if _key.startswith("T.") and _key[2:] in T:
            T[_key[2:]][_lang] = _text
        elif _key.startswith("Q.") and _key[2:] in QUESTIONS:
            QUESTIONS[_key[2:]][_lang] = _text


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
    label = pick(FRAUD_LABELS.get(case.fraud_type, FRAUD_LABELS["other"]), lang)
    if lang in PHRASE:                                        # Bengali, Marathi, Tamil, Kannada
        return _summary_regional(case, label, PHRASE[lang])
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


def _summary_regional(case: Case, label: str, p: dict) -> str:
    txns = [x for x in case.transactions if x.amount]
    parts = []
    for x in txns:
        amt = p["amt"].format(a=rupees(x.amount))
        parts.append(p["at"].format(amt=amt, t=local_time(x.time, case.language)) if x.time else amt)
    s = p["faced"].format(label=label)
    if parts:
        s += " " + p["went"].format(n=len(parts), parts=", ".join(parts))
        if len(parts) > 1:
            s += " " + p["total"].format(a=rupees(sum(x.amount for x in txns)))
    if case.victim_bank:
        s += " " + p["from_bank"].format(bank=case.victim_bank)
    if case.fraudster.upi_ids:
        s += " " + p["f_upi"].format(x=case.fraudster.upi_ids[0])
    if case.fraudster.phones:
        s += " " + p["f_phone"].format(x=case.fraudster.phones[0])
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
    text = pick(QUESTIONS[field], case.language)
    p = PHRASE.get(case.language)
    if field == "time":
        paid = [x for x in case.transactions if x.amount]
        pending = next(x for x in paid if not x.time)
        if len(paid) > 1 and p:
            text = p["q_time_of"].format(amt=p["amt"].format(a=rupees(pending.amount)))
        elif len(paid) > 1:
            text = (f"{rupees(pending.amount)} rupaye wala payment kitne baje kata? Lagbhag time boliye, jaise '2 baje'."
                    if case.language == "hi" else
                    f"Around what time was the ₹{rupees(pending.amount)} payment taken? For example, '2 pm'.")
    if field == "utr":
        pending = next(x for x in case.transactions if x.amount and not x.utr)
        if p:
            text = p["q_sms_for"].format(amt=p["amt"].format(a=rupees(pending.amount)))
        elif case.language == "hi":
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
    r"nahi gaye|nahi gaya|nahi kate|nahi kata|nahi kati|nahi hua|nahi hui|nahi hue|hua hi nahi|hue hi nahi|"
    r"did not go|didn'?t go|not deducted|wasn'?t taken|was not taken|never happened|didn'?t happen)\b", re.I)
NEGATION = re.compile(r"\b(nahi|nahin|nai|not|galat|wrong|instead|balki)\b", re.I)
ORDINALS = [
    (0, r"pehl[aei]|pahl[aei]|first|1st|pehle wal[aei]|pehle payment|ek number wal[aei]"),
    (1, r"dusr[aei]|doosr[aei]|second|2nd|do number wal[aei]"),
    (2, r"teesr[aei]|tisr[aei]|third|3rd"),
    (3, r"chauth[aei]|fourth|4th"),
    (-1, r"aakhr[iy]|akhr[iy]|aakhiri|aakhri|last|antim|baad wal[aei]"),
]
ADD_WORDS = re.compile(r"\b(ek aur|aur ek|aur bhi|bhi gaye|bhi kate|bhi kata|naya|nayi|naye|alag payment|new payment|another|"
                       r"one more|extra|add|jod do|jodo|jod dijiye|teesra payment)\b", re.I)
ONLY_ONE = re.compile(r"\b(ek hi|sirf ek|bas ek|only one|just one|single)\b", re.I)


def _ordinals_all(low: str) -> list[int]:
    """Every payment named by place, in the order said: 'pehla 2 baje, dusra 2:10' -> [0, 1]."""
    found = []
    for idx, pat in ORDINALS:
        found += [(m.start(), idx) for m in re.finditer(rf"\b({pat})\b", low)]
    return [idx for _, idx in sorted(found)]


def _ordinal(low: str) -> Optional[int]:
    """'dusra wala', 'the second one', 'last payment' -> which payment (0-based, -1 = the last)."""
    for idx, pat in ORDINALS:
        if re.search(rf"\b({pat})\b", low):
            return idx
    return None


LIST_JOIN = re.compile(r"\b(aur|and|phir|fir|then|plus|tatha|also|uske baad|baad mein)\b|&|\+", re.I)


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
    """Understand a correction: the rules first; if they change nothing (or would have to ask 'which payment?'),
    the AI model gets one try (only when LLM_API_KEY is set), and every edit it proposes is checked."""
    c, changed = _apply_rules(case, text)
    if not changed and llm_configured() and not case.pending_fix:
        clean = nz.normalise(text)
        smart = _ai_fix(case.model_copy(deep=True), text, clean, clean.lower())
        if smart is not None and _key(smart) != _key(case):
            smart.pending_fix = None
            return smart, True
    return c, changed


def _apply_rules(case: Case, text: str) -> tuple[Case, bool]:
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

    # 0. the answer to our own question "22,000 kis payment ki jagah hai?"
    if _resolve_pending(c, clean, low):
        return c, True
    c.pending_fix = None
    paid = [t for t in c.transactions if t.amount]
    idx = _ordinal(low)
    if idx is not None and not -len(paid) <= idx < len(paid):
        idx = None

    # 1. remove a payment: by its amount, or by its place ("dusra wala nahi hua tha")
    if REMOVE_WORDS.search(low) and values:
        targets = set(values)
        kept = [t for t in c.transactions if t.amount not in targets]
        if len(kept) < len(c.transactions):
            c.transactions = kept
            return c, True
        return c, False                     # asked to remove a payment that is not in the list: say so, ask nothing
    if REMOVE_WORDS.search(low) and not values and idx is not None:
        c.transactions.remove(paid[idx])
        return c, True

    # 1b. "ek hi payment tha, 25,000": keep that one payment only
    if ONLY_ONE.search(low) and len(values) == 1 and len(paid) > 1:
        keep = next((t for t in paid if t.amount == values[0]), None) or paid[0]
        keep.amount = values[0]
        if times:
            keep.time = times[0][1]
        c.transactions = [keep]
        return c, True

    # 1c. payments named by their place: "pehla 2 baje, dusra 2:10" / "dusra 22,000 tha" / "the second one was 22000"
    places = [i for i in _ordinals_all(low) if -len(paid) <= i < len(paid)]
    if len(places) >= 2 and (len(times) == len(places) or len(values) == len(places)):
        for n, place in enumerate(places):
            if len(times) == len(places):
                paid[place].time = times[n][1]
            if len(values) == len(places):
                paid[place].amount = values[n]
        return c, True
    if idx is not None and (values or times):
        target = paid[idx]
        if values:
            fresh = [v for v in values if v != target.amount]
            target.amount = fresh[-1] if fresh else values[-1]
        if times:
            target.time = times[-1][1]
        return c, True

    # 2a. one payment swapped for another, said any way: "20,000 mein bhi 22,000 the", "20,000 ki jagah 22,000",
    #     "20,000 wala 22,000 tha", "22,000 tha, 20,000 nahi". Exactly two amounts, one already in the list and one
    #     new, no times, and no 'aur'/'and' between them (that would be a restated list): change only that payment.
    if len(values) == 2 and not times and values[0] != values[1]:
        have = {t.amount for t in c.transactions}
        between = low[amounts[0][0]:amounts[1][0]]
        between = re.sub(r"^[\d,.\s]+", "", between)                 # drop the first amount's own digits
        if not LIST_JOIN.search(between):
            old_value = new_value = None
            if values[0] in have and values[1] not in have:
                old_value, new_value = values
            elif values[1] in have and values[0] not in have and NEGATION.search(low[amounts[1][0]:]):
                new_value, old_value = values                           # "22,000 tha, 20,000 nahi"
            if old_value is not None:
                for t in c.transactions:
                    if t.amount == old_value:
                        t.amount = new_value
                        break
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
        restated = len(pairs) >= 2 and len(pairs) >= len(old) and (LIST_JOIN.search(low) or all(tm for _, tm in pairs))
        if len(old) <= 1 and len(pairs) == 1:                  # one payment, one number: that is the fix
            value, tm = pairs[0]
            if old:
                old[0].amount, old[0].time = value, tm or old[0].time
            else:
                c.transactions = [Transaction(amount=value, time=tm, bank=c.victim_bank)]
        elif not restated:
            # some payments named: a known amount gets its time; a new amount is never added silently
            for value, tm in pairs:
                hit = next((o for o in old if o.amount == value), None)
                if hit:
                    hit.time = tm or hit.time
                elif ADD_WORDS.search(low):
                    c.transactions.append(Transaction(amount=value, time=tm, bank=c.victim_bank))
                else:
                    c.pending_fix = {"amount": value, "time": tm}    # ask: "kis payment ki jagah?"
                    return c, False
            c.transactions = sort_by_time(c.transactions)
        else:
            by_amount = {t.amount: t for t in old}
            new_list = []
            for value, tm in pairs:
                t = by_amount.get(value) or next((o for o in old if tm and o.time == tm), None)
                t = t.model_copy() if t else Transaction(bank=c.victim_bank)
                t.amount, t.time = value, tm or t.time
                new_list.append(t)
            c.transactions = sort_by_time(new_list)
    elif len(times) == 1 and len(paid) == 1:
        paid[0].time = times[0][1]
    elif len(times) == 1 and len(paid) > 1 and not any(t.time == times[0][1] for t in paid):
        c.pending_fix = {"amount": None, "time": times[0][1]}       # ask: "yeh kis payment ka time hai?"
        return c, False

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


def _resolve_pending(c: Case, clean: str, low: str) -> bool:
    """Apply our pending question's answer: 'dusra', '25,000 ki jagah', '20,000 wala', 'naya payment'."""
    p = c.pending_fix
    if not p:
        return False
    paid = [t for t in c.transactions if t.amount]
    target = None
    if p.get("amount") and (ADD_WORDS.search(low) or re.search(r"\b(alag|new|separate|different)\b", low)):
        target = "new"
    else:
        idx = _ordinal(low)
        if idx is not None and -len(paid) <= idx < len(paid):
            target = paid[idx]
        else:
            said = {v for _, v in _mentioned(clean)[0]}
            hits = [t for t in paid if t.amount in said and t.amount != p.get("amount")]
            if len(hits) == 1:
                target = hits[0]
    if target is None:
        return False
    if target == "new":
        c.transactions.append(Transaction(amount=p["amount"], time=p.get("time"), bank=c.victim_bank))
    else:
        if p.get("amount"):
            target.amount = p["amount"]
        if p.get("time"):
            target.time = p["time"]
    c.pending_fix = None
    from .extractor import sort_by_time
    c.transactions = sort_by_time(c.transactions)
    return True


def which_payment(case: Case) -> tuple[str, list[str]]:
    """Our question when a number or time could belong to more than one payment, with tap buttons."""
    p = case.pending_fix or {}
    paid = [t for t in case.transactions if t.amount]
    hi = case.language == "hi"
    r = PHRASE.get(case.language)
    if r:                                                     # Bengali, Marathi, Tamil, Kannada
        options = ", ".join(f"'{r['places'][i] if i < 4 else i + 1}' ({rupees(t.amount)})" for i, t in enumerate(paid))
        if p.get("amount"):
            text = r["which_amt"].format(what=r["amt"].format(a=rupees(p["amount"])), options=options)
            buttons = [r["btn_replace"].format(a=rupees(t.amount)) for t in paid] + [r["btn_separate"]]
        else:
            text = r["which_time"].format(when=local_time(p["time"], case.language), options=options)
            buttons = [r["btn_that"].format(a=rupees(t.amount)) for t in paid]
        return text, buttons if len(buttons) <= 3 else []
    places = ["pehla", "dusra", "teesra", "chautha"] if hi else ["first", "second", "third", "fourth"]
    options = ", ".join(f"'{places[i] if i < 4 else i + 1}' ({rupees(t.amount)})" for i, t in enumerate(paid))
    if p.get("amount"):
        what = f"{rupees(p['amount'])} rupaye" if hi else f"₹{rupees(p['amount'])}"
        text = (f"{what} kis payment ki jagah hai? Boliye {options}. Agar yeh alag payment tha to 'alag payment' boliye."
                if hi else f"Which payment should {what} replace? Say {options}, or 'separate payment' if it was a different one.")
        buttons = [f"{rupees(t.amount)} ki jagah" if hi else f"Replace {rupees(t.amount)}" for t in paid]
        buttons.append("Alag payment hai" if hi else "A separate payment")
    else:
        when = fmt_time(p.get("time"))
        text = (f"{when} kis payment ka time hai? Boliye {options}." if hi
                else f"Which payment was at {when}? Say {options}.")
        buttons = [f"{rupees(t.amount)} wala" if hi else f"The {rupees(t.amount)} one" for t in paid]
    return text, buttons if len(buttons) <= 3 else []


def _ai_fix(c: Case, text: str, clean: str, low: str) -> Optional[Case]:
    """Let the AI model read a correction the rules missed, then check every edit before using it.

    The model may only use numbers and times the person actually said, may add a payment only when the person
    said to add one, and the person still hears the new read-back and confirms it.
    """
    from .extractor import sort_by_time
    from .llm import understand_fix
    paid = [t for t in c.transactions if t.amount]
    edits = understand_fix([{"payment": i + 1, "amount": t.amount, "time": t.time} for i, t in enumerate(paid)], text)
    if not edits:
        return None
    said_numbers = {int(n) for n in re.findall(r"\d+", clean)}
    said_times = {v for _, v in find_times(clean)} | ({bare_hour(clean)} - {None})
    new = c.model_copy(deep=True)
    new_paid = [t for t in new.transactions if t.amount]
    gone = []
    for e in edits[:4]:
        op, n = e.get("op"), e.get("payment")
        t = new_paid[n - 1] if isinstance(n, int) and 1 <= n <= len(new_paid) else None
        if op == "set_amount" and t is not None and e.get("amount") in said_numbers:
            t.amount = int(e["amount"])
        elif op == "set_time" and t is not None and e.get("time") in said_times:
            t.time = e["time"]
        elif op == "remove" and t is not None:
            gone.append(t)
        elif op == "add" and e.get("amount") in said_numbers and ADD_WORDS.search(low):
            new.transactions.append(Transaction(amount=int(e["amount"]),
                                                time=e.get("time") if e.get("time") in said_times else None,
                                                bank=new.victim_bank))
        else:
            return None                                       # one edit we cannot check: use none of them
    new.transactions = sort_by_time([t for t in new.transactions if t not in gone])
    return new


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


HOUR_WORDS = {"ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
              "che": 6, "chhah": 6, "chah": 6, "saat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10, "dus": 10,
              "gyarah": 11, "gyara": 11, "barah": 12, "bara": 12, "one": 1, "two": 2, "three": 3, "four": 4,
              "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
HOUR_FILLER = {"baje", "baj", "bje", "bajay", "bajey", "bajke", "ke", "aas", "paas", "aaspaas", "around", "about",
               "lagbhag", "takriban", "kareeb", "karib", "approx", "at", "pe", "par", "tha", "the", "thi", "hoga",
               "shayad", "maybe", "o'clock", "oclock", "hi", "ji"}
PERIOD_WORDS = {"subah", "dopahar", "shaam", "sham", "raat", "rat", "morning", "afternoon", "evening", "night"}


def bare_hour(clean: str) -> Optional[str]:
    """An answer to 'kitne baje?' that is only an hour: "do", "2", "2 baj", "dhai", "saadhe teen", "shaam 5".

    Only used for that question, where a lone "do" can only mean 2 o'clock. Same afternoon rule as find_times.
    """
    words = [w for w in re.sub(r"[^\w ]", " ", clean.lower()).split() if w not in HOUR_FILLER]
    period = words.pop(0) if words and words[0] in PERIOD_WORDS else ""
    minutes = 0
    if words and words[0] in ("saadhe", "sade", "sadhe", "saade"):
        minutes = 30
        words.pop(0)
    if len(words) != 1:
        return None
    w = words[0]
    if w in ("dhai", "dhaai"):
        hour, minutes = 2, 30
    elif w in ("dedh", "der"):
        hour, minutes = 1, 30
    elif w.isdigit() and 1 <= int(w) <= 12:
        hour = int(w)
    elif w in HOUR_WORDS:
        hour = HOUR_WORDS[w]
    else:
        return None
    found = find_times(f"{period} {hour}:{minutes:02d} baje".strip())
    return found[0][1] if found else None


FIX_WORDS = re.compile(r"\b(galat|wrong|badal|badlo|change|correct karo|sahi karo|actually|asal mein|darasal|"
                       r"nahi tha|nahi the|ki jagah|instead)\b", re.I)


def _sounds_like_fix(clean: str, low: str, field: str) -> bool:
    """While we wait for one answer, did the person fix something else? ('2 baje, aur amount 22,000 tha')"""
    times = find_times(clean)
    bare_numbers = _mentioned(clean)[0] if field != "fraudster" else []   # '12345' there is a wrong phone number
    if find_amounts(clean, [(p, p + 5) for p, _ in times]) or bare_numbers:
        return True                     # a money amount ("22,000 wala 2 baje", "dusra 22,000 tha") is never a time answer
    return bool((_ordinals_all(low) and times) or (FIX_WORDS.search(low) and times))


def apply_answer(case: Case, field: str, text: str) -> tuple[Case, Optional[str]]:
    """Fill one missing field. Returns (case, error_key_or_None).

    Two keys are not errors: 'corrected' (the person fixed a payment instead, or answered our 'which payment?'
    question) and 'which_payment' (they said a number we must place: ask which payment it belongs to).
    """
    c = case.model_copy(deep=True)
    clean = nz.normalise(text)
    low = clean.lower()
    if c.pending_fix:
        if _resolve_pending(c, clean, low):
            return c, "corrected"
        c.pending_fix = None
    if field not in ("amount", "utr") and _sounds_like_fix(clean, low, field):
        fixed, changed = apply_correction(c, text)
        if fixed.pending_fix:
            return fixed, "which_payment"
        if changed:
            return fixed, "corrected"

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
        times = [v for _, v in find_times(clean)] or [t for t in [bare_hour(clean)] if t]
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
