"""Integration-ready output of a complaint.

1. `portal_steps` - the complaint broken into the fields of the financial fraud form on
   cybercrime.gov.in, in the order the form asks for them. The app walks the person through
   them one at a time with a Copy button, so nothing is retyped and nothing is skipped.
2. `intake_payload` - the same complaint as structured data. Today it can be downloaded;
   later the same shape is what a bank partner or an approved reporting channel receives.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .dialogue import rupees
from .models import Case
from .outputs import portal_text
from .vocab import FRAUD_LABELS

SCHEMA = "thagi.intake/v1"

# (section, label) in both languages
TEXT = {
    "login": (("Start", "Shuru"), ("Log in", "Login kijiye")),
    "category": (("Incident", "Ghatna"), ("Category", "Category")),
    "sub_category": (("Incident", "Ghatna"), ("Sub-category", "Sub-category")),
    "incident_time": (("Incident", "Ghatna"), ("Date and time of incident", "Ghatna ki tareekh aur samay")),
    "bank": (("Transaction {n}", "Transaction {n}"), ("Bank / wallet name", "Bank / wallet ka naam")),
    "utr": (("Transaction {n}", "Transaction {n}"), ("Transaction ID / UTR number", "Transaction ID / UTR number")),
    "amount": (("Transaction {n}", "Transaction {n}"), ("Amount (₹)", "Rakam (₹)")),
    "txn_time": (("Transaction {n}", "Transaction {n}"), ("Date and time of transaction", "Transaction ki tareekh aur samay")),
    "paid_to": (("Transaction {n}", "Transaction {n}"), ("Paid to (UPI ID / account)", "Kisko gaya (UPI ID / account)")),
    "suspect_phone": (("Suspect", "Fraudster"), ("Suspect mobile number", "Fraudster ka mobile number")),
    "suspect_upi": (("Suspect", "Fraudster"), ("Suspect UPI ID", "Fraudster ka UPI ID")),
    "suspect_url": (("Suspect", "Fraudster"), ("Website / link", "Website / link")),
    "suspect_other": (("Suspect", "Fraudster"), ("Other details about the suspect", "Fraudster ki baaki jaankari")),
    "description": (("Description", "Vivran"), ("Describe what happened", "Kya hua, likhiye")),
    "submit": (("Finish", "Aakhri step"), ("Check and submit", "Check karke submit kijiye")),
}

NOTES = {
    "login": ("Open cybercrime.gov.in, choose to report a financial fraud and log in with your own mobile number. "
              "The OTP comes to your phone: type it yourself and never tell it to anyone.",
              "cybercrime.gov.in kholiye, financial fraud report chuniye aur apne mobile number se login kijiye. "
              "OTP aapke phone par aayega: khud type kijiye, kisi ko mat bataiye."),
    "missing": ("Not known. Leave it blank, or write \"Not known\" if the form needs something.",
                "Pata nahi. Khaali chhodiye, ya form maange to \"Not known\" likhiye."),
    "utr_missing": ("Not known yet. Find it in the bank SMS (\"UPI Ref No\", 12 digits) or leave it blank.",
                    "Abhi pata nahi. Bank SMS mein \"UPI Ref No\" (12 ank) dekhiye, ya khaali chhodiye."),
    "submit": ("Read everything once, press Submit, and write down the acknowledgement number. "
               "Upload screenshots of the SMS and payment if the form asks.",
               "Sab ek baar padhiye, Submit dabaiye aur acknowledgement number likh lijiye. "
               "Form maange to SMS aur payment ke screenshot upload kijiye."),
}


def _pick(pair, lang: str) -> str:
    return pair[0] if lang == "en" else pair[1]


def _step(key: str, lang: str, value: str = "", n: Optional[int] = None, note: Optional[str] = None) -> dict:
    section, label = TEXT[key]
    if not value and note is None and key not in ("login", "submit"):
        note = _pick(NOTES["missing"], lang)
    return {
        "key": key if n is None else f"{key}_{n}",
        "section": _pick(section, lang).format(n=n),
        "label": _pick(label, lang),
        "value": value,
        "copy": bool(value),
        "note": note or "",
    }


def portal_steps(case: Case) -> list[dict]:
    lang = case.language
    p = portal_text(case)
    steps = [
        _step("login", lang, note=_pick(NOTES["login"], lang)),
        _step("category", lang, p["category"]),
        _step("sub_category", lang, p["sub_category"]),
        _step("incident_time", lang, p["incident_date_time"] if p["incident_date_time"] != "time not known" else ""),
    ]
    for n, t in enumerate(p["transactions"], 1):
        steps += [
            _step("bank", lang, t["bank"], n),
            _step("utr", lang, t["transaction_id_utr"], n,
                  note=None if t["transaction_id_utr"] else _pick(NOTES["utr_missing"], lang)),
            _step("amount", lang, str(t["amount"]), n),
            _step("txn_time", lang, t["date_time"] if t["date_time"] != "time not known" else "", n),
        ]
        if t["paid_to"]:
            steps.append(_step("paid_to", lang, t["paid_to"], n))
    f = case.fraudster
    steps.append(_step("suspect_phone", lang, ", ".join(f.phones)))
    if f.upi_ids:
        steps.append(_step("suspect_upi", lang, ", ".join(f.upi_ids)))
    if f.urls:
        steps.append(_step("suspect_url", lang, ", ".join(f.urls)))
    other = []
    if f.claimed_identity:
        other.append(f"Pretended to be {f.claimed_identity}")
    if f.apps:
        other.append("Asked me to install " + ", ".join(f.apps))
    if other:
        steps.append(_step("suspect_other", lang, ". ".join(other) + "."))
    steps.append(_step("description", lang, p["description"]))
    steps.append(_step("submit", lang, note=_pick(NOTES["submit"], lang)))
    return steps


def intake_payload(case: Case, complaint_id: str, created_at: Optional[str] = None) -> dict:
    """One complaint as structured data, the shape a partner bank or reporting channel would take in."""
    p = portal_text(case)
    txns = [x for x in case.transactions if x.amount]
    return {
        "schema": SCHEMA,
        "complaint_ref": complaint_id,
        "created_at": created_at or datetime.now().isoformat(timespec="seconds"),
        "language": case.language,
        "incident": {
            "category": p["category"],
            "sub_category": p["sub_category"],
            "fraud_type": case.fraud_type,
            "fraud_label": FRAUD_LABELS.get(case.fraud_type, FRAUD_LABELS["other"])["en"],
            "contact_channel": case.channel,
            "date_time": p["incident_date_time"],
        },
        "victim": {
            "bank": case.victim_bank,
            # filled in by the person, never guessed by the app
            "name": None, "mobile": None, "account_last4": None,
        },
        "transactions": [
            {"sequence": i, "amount_inr": x.amount, "date": x.date, "time": x.time,
             "bank": x.bank or case.victim_bank, "app": x.app, "utr": x.utr, "paid_to": x.to_upi}
            for i, x in enumerate(txns, 1)
        ],
        "total_amount_inr": sum(x.amount for x in txns),
        "suspect": case.fraudster.model_dump(),
        "description": p["description"],
        "checks": {
            "read_back_confirmed_by_person": case.confirmed,
            "fields_person_did_not_know": case.skipped_fields,
            "all_transactions_have_utr": bool(txns) and all(x.utr for x in txns),
            "sensitive_data_removed": True,
        },
        "summary_line": f"{len(txns)} transaction(s), ₹{rupees(sum(x.amount for x in txns))} total",
    }
