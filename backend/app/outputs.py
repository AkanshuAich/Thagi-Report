"""The complaint pack: 1930 call script, cybercrime.gov.in draft, bank freeze
email and a safety checklist."""
from __future__ import annotations

from datetime import date

from .bank_directory import lookup
from .i18n import CALL_SCRIPT, local_time
from .dialogue import fmt_time, rupees
from .models import Case
from .vocab import FRAUD_LABELS, NCRP_SUBCATEGORY


def _when(x, spoken: bool = False) -> str:
    bits = []
    if x.date:
        bits.append(x.date)
    if x.time:
        bits.append(fmt_time(x.time) if spoken else x.time)
    return " ".join(bits) or "time not known"


HI_LABELS = {"Mobile number(s)": "Fraudster ka number", "UPI ID(s)": "Fraudster ka UPI ID",
             "Website / link": "Website / link", "App used by fraudster": "Fraudster ne yeh app dalwaya",
             "Pretended to be": "Woh ban kar aaya tha", "Not known": "Fraudster ki jaankari nahi hai"}


def _suspect_lines(case: Case) -> list[str]:
    f = case.fraudster
    lines = []
    if f.phones:
        lines.append("Mobile number(s): " + ", ".join(f.phones))
    if f.upi_ids:
        lines.append("UPI ID(s): " + ", ".join(f.upi_ids))
    if f.urls:
        lines.append("Website / link: " + ", ".join(f.urls))
    if f.apps:
        lines.append("App used by fraudster: " + ", ".join(f.apps))
    if f.claimed_identity:
        lines.append(f"Pretended to be: {f.claimed_identity}")
    return lines or ["Not known"]


def call_script(case: Case) -> str:
    txns = [x for x in case.transactions if x.amount]
    total = sum(x.amount for x in txns)
    label = FRAUD_LABELS.get(case.fraud_type, FRAUD_LABELS["other"])
    if case.language in CALL_SCRIPT:                        # Bengali, Marathi, Tamil, Kannada: read aloud on the call
        c = CALL_SCRIPT[case.language]
        lines = [c["hello"], c["faced"].format(label=label.get(case.language) or label["en"]),
                 c["total"].format(bank=case.victim_bank or "____", n=len(txns), a=rupees(total))]
        for i, x in enumerate(txns, 1):
            when = local_time(x.time, case.language) if x.time else _when(x, spoken=True)
            line = c["txn"].format(i=i, a=rupees(x.amount), when=when)
            if x.utr:
                line += f", UTR {' '.join(x.utr[k:k+4] for k in range(0, 12, 4))}"
            lines.append(line + ".")
        lines += [s + "." for s in _suspect_lines(case)]
        lines.append(c["end"])
        return "\n".join(lines)
    if case.language == "hi":
        lines = [
            "Namaste. Mujhe financial cyber fraud report karna hai.",
            f"Mere saath {label['hi']} hua hai.",
            f"Mere {case.victim_bank or '____'} account se {len(txns)} transaction mein kul {rupees(total)} rupaye gaye.",
        ]
        for i, x in enumerate(txns, 1):
            line = f"Transaction {i}: {rupees(x.amount)} rupaye, {_when(x, spoken=True)}"
            if x.utr:
                line += f", UTR {' '.join(x.utr[i:i+4] for i in range(0, 12, 4))}"
            lines.append(line + ".")
        for s in _suspect_lines(case):
            for en, hi in HI_LABELS.items():
                s = s.replace(en, hi)
            lines.append(s + ".")
        lines.append("Kripya yeh paise turant freeze karwaiye. Mera complaint / acknowledgement number kya hai?")
    else:
        lines = [
            "Hello. I want to report a financial cyber fraud.",
            f"I was a victim of {label['en']}.",
            f"₹{rupees(total)} went from my {case.victim_bank or '____'} account in {len(txns)} transaction(s).",
        ]
        for i, x in enumerate(txns, 1):
            line = f"Transaction {i}: ₹{rupees(x.amount)}, {_when(x, spoken=True)}"
            if x.utr:
                line += f", UTR {' '.join(x.utr[i:i+4] for i in range(0, 12, 4))}"
            lines.append(line + ".")
        for s in _suspect_lines(case):
            lines.append(s + ".")
        lines.append("Please freeze this money now. What is my acknowledgement number?")
    return "\n".join(lines)


def portal_text(case: Case) -> dict:
    """Matches the sections of the 'Report financial fraud' form on cybercrime.gov.in."""
    txns = [x for x in case.transactions if x.amount]
    first = txns[0] if txns else None
    label = FRAUD_LABELS.get(case.fraud_type, FRAUD_LABELS["other"])["en"]
    channel = case.channel or "unknown channel"
    description = (
        f"I am reporting a {label}. The fraudster contacted me through {channel}"
        + (f", pretending to be {case.fraudster.claimed_identity}" if case.fraudster.claimed_identity else "")
        + f". Because of this, ₹{rupees(sum(x.amount for x in txns))} was taken from my "
        + f"{case.victim_bank or 'bank'} account in {len(txns)} transaction(s). "
        + "In my own words: " + case.narrative.strip()
        + " I request that the money be frozen in the receiving accounts and returned to me."
    )
    return {
        "category": "Online Financial Fraud",
        "sub_category": NCRP_SUBCATEGORY.get(case.fraud_type, NCRP_SUBCATEGORY["other"]),
        "incident_date_time": _when(first) if first else "",
        "transactions": [
            {"bank": x.bank or case.victim_bank or "", "transaction_id_utr": x.utr or "", "amount": x.amount,
             "date_time": _when(x), "paid_to": x.to_upi or ""} for x in txns
        ],
        "suspect_details": _suspect_lines(case),
        "description": description,
    }


def bank_email(case: Case) -> dict:
    txns = [x for x in case.transactions if x.amount]
    bank = case.victim_bank or "my bank"
    rows = "\n".join(
        f"  {i}. Amount ₹{rupees(x.amount)} | {_when(x)} | UTR: {x.utr or 'to be added'} | Paid to: {x.to_upi or 'not known'}"
        for i, x in enumerate(txns, 1)
    ) or "  (details to be added)"
    body = (
        f"Dear {bank} Customer Care / Branch Manager,\n\n"
        f"I am your account holder. On {txns[0].date if txns and txns[0].date else date.today().isoformat()}, "
        f"I was a victim of online fraud and the following unauthorised debits happened from my account:\n\n{rows}\n\n"
        "I did not authorise these payments knowingly. I request you to:\n"
        "  1. Block my debit card, UPI and net banking immediately.\n"
        "  2. Raise a dispute and request the beneficiary banks to freeze the amount.\n"
        "  3. Share the complaint reference number with me.\n\n"
        "I am also reporting this on the 1930 helpline and cybercrime.gov.in. As per RBI rules on customer "
        "protection in unauthorised electronic transactions, I am reporting this without delay.\n\n"
        "Account holder name: ____\nAccount number (last 4 digits): ____\nRegistered mobile: ____\n\nThank you."
    )
    desk = lookup(case.victim_bank) or {}
    return {"subject": f"URGENT: Unauthorised transactions - please block and freeze - {bank}", "body": body,
            "to": desk.get("email") or "", "phone": desk.get("phone") or "", "source": desk.get("source") or ""}


def _bank_call_line(case: Case, lang: str = "en") -> str:
    desk = lookup(case.victim_bank)
    if lang == "hi":
        if desk:
            return f"{case.victim_bank} ki fraud helpline {desk['phone']} par call karke debit card, UPI aur net banking band karwaiye."
        return "Debit card ke peeche likhe bank ke number par call karke debit card, UPI aur net banking band karwaiye."
    if desk:
        return f"Call {case.victim_bank}'s fraud line {desk['phone']} and block your debit card, UPI and net banking."
    return "Call the bank number on the back of your debit card and block your debit card, UPI and net banking."


def checklist(case: Case) -> list[str]:
    items = [
        "Call 1930 now and read the script. Write down the acknowledgement number.",
        _bank_call_line(case),
        "Change your UPI PIN and net banking password from a safe phone.",
        "Take screenshots of the SMS, call log, chat and payment screens. Do not delete anything.",
        "File the complaint on cybercrime.gov.in within 24 hours using the draft below.",
    ]
    if case.fraudster.apps:
        items.insert(2, f"Uninstall {', '.join(case.fraudster.apps)} now and switch off mobile data while you do it.")
    if case.fraud_type == "digital_arrest":
        items.append("No real police or CBI officer arrests anyone on a video call. Cut the call and do not pay more.")
    if case.fraud_type == "sextortion":
        items.append("Do not pay more money. Block the number and report the account on the platform.")
    items.append("Never pay anyone who promises to 'recover' your money for a fee. That is another fraud.")
    return items


def build_pack(case: Case) -> dict:
    return {
        "call_script": call_script(case),
        "portal": portal_text(case),
        "bank_email": bank_email(case),
        "checklist": checklist(case),
    }
