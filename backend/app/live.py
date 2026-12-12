"""Live view of the WhatsApp bot, for showing a real phone chat on a big screen.

Every message that reaches the bot, every reply it sends, and the complaint as it fills in are kept here
in memory (the last few hundred, gone on restart), so the web app's Live tab can show them as they happen.

Privacy: the sender's number is shown only as its last 4 digits, and OTPs, PINs and passwords are removed
from what the person wrote before it is kept.
"""
from __future__ import annotations

import time
from collections import deque
from typing import List, Optional

from .safety import scrub
from .vocab import FRAUD_LABELS

MAX_ITEMS = 300
_ITEMS: deque = deque(maxlen=MAX_ITEMS)
_seq = 0


def _mask(wa_id: str) -> str:
    return "•••• " + wa_id[-4:] if wa_id else "••••"


def _add(kind: str, wa_id: str, **kw) -> dict:
    global _seq
    _seq += 1
    item = {"seq": _seq, "at": time.strftime("%H:%M:%S"), "kind": kind, "chat": _mask(wa_id), **kw}
    _ITEMS.append(item)
    return item


def user_message(wa_id: str, text: str, via: str = "text") -> None:
    """What the person sent. via: text | voice | button | other."""
    _add("in", wa_id, text=scrub(text or ""), via=via)


def bot_message(wa_id: str, text: str, buttons: Optional[List[str]] = None, delivered: bool = True) -> None:
    _add("out", wa_id, text=text, buttons=list(buttons or []), delivered=delivered)


def case_update(wa_id: str, reply) -> None:
    """Where the complaint stands after this turn: stage, the details found so far, and the pack once ready."""
    case = reply.case
    details = None
    if case is not None:
        details = {
            "fraud_type": case.fraud_type,
            "fraud_label": None if case.fraud_type == "other" else FRAUD_LABELS.get(case.fraud_type, {}).get("en"),
            "bank": case.victim_bank or next((t.bank for t in case.transactions if t.bank), None),
            "payments": [{"amount": t.amount, "time": t.time, "date": t.date, "utr": t.utr, "to_upi": t.to_upi}
                         for t in case.transactions],
            "fraudster_phones": list(case.fraudster.phones),
            "fraudster_upi": list(case.fraudster.upi_ids),
            "pretended_to_be": case.fraudster.claimed_identity,
            "confirmed": case.confirmed,
        }
    _add("case", wa_id, stage=reply.stage, lang=reply.lang, complaint_id=reply.complaint_id, case=details)


def since(seq: int = 0) -> dict:
    """Items after `seq`. A number from before a restart is ahead of ours: then everything, marked as a reset."""
    if seq > _seq:
        return {"seq": _seq, "items": list(_ITEMS), "reset": True}
    return {"seq": _seq, "items": [i for i in _ITEMS if i["seq"] > seq]}


def latest_seq() -> int:
    return _seq


def clear() -> None:
    """Empty the screen before a fresh demo. Numbering carries on, so open pages simply see nothing new."""
    _ITEMS.clear()
    _add("cleared", "")
