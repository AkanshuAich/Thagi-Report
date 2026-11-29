"""Where a finished complaint can be sent.

Today the person files it themselves (the `manual` channel: 1930 call helper and the
"fill the portal with me" steps). The other channels are switched on only by settings,
for a pilot with a bank or a police reporting desk. Every send needs the person's
consent and is written to an audit log, because a wrong complaint can freeze an
innocent person's account.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Optional

import httpx

MAX_SENDS_PER_CHANNEL = 3


class Channel:
    name = ""
    label = {"en": "", "hi": ""}
    needs = ""

    def available(self) -> bool:
        return True

    def send(self, payload: dict, pack: dict) -> dict:  # pragma: no cover - interface
        raise NotImplementedError

    def describe(self, lang: str = "en") -> dict:
        return {"name": self.name, "label": self.label["en" if lang == "en" else "hi"],
                "available": self.available(), "needs": "" if self.available() else self.needs}


class ManualChannel(Channel):
    name = "manual"
    label = {"en": "I will file it myself (1930 call and portal)",
             "hi": "Main khud file karunga (1930 call aur portal)"}

    def send(self, payload: dict, pack: dict) -> dict:
        return {"status": "ready_for_person", "detail": "Use the 1930 call helper and the portal steps."}


class BankEmailChannel(Channel):
    """Sends the bank freeze email straight to a partner bank's fraud desk."""
    name = "bank_email"
    label = {"en": "Send to my bank's fraud desk", "hi": "Seedha bank ke fraud desk ko bhejiye"}
    needs = "A partner bank's fraud desk email and a mail server (SMTP_HOST, BANK_FRAUD_EMAIL)."

    def available(self) -> bool:
        return bool(os.getenv("SMTP_HOST") and os.getenv("BANK_FRAUD_EMAIL"))

    def send(self, payload: dict, pack: dict) -> dict:
        msg = EmailMessage()
        msg["Subject"] = f"[{payload['complaint_ref']}] {pack['bank_email']['subject']}"
        msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or "thagi-report@localhost"
        msg["To"] = os.getenv("BANK_FRAUD_EMAIL")
        msg.set_content(pack["bank_email"]["body"])
        import json
        msg.add_attachment(json.dumps(payload, ensure_ascii=False, indent=2).encode(), maintype="application",
                           subtype="json", filename=f"{payload['complaint_ref']}.json")
        with smtplib.SMTP(os.getenv("SMTP_HOST"), int(os.getenv("SMTP_PORT") or 587), timeout=15) as s:
            if os.getenv("SMTP_USER"):
                s.starttls()
                s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
            s.send_message(msg)
        return {"status": "sent", "detail": f"Emailed to {msg['To']}"}


class PartnerApiChannel(Channel):
    """Posts the structured complaint to a partner's intake API (a bank, or a state 1930 desk)."""
    name = "partner_api"
    label = {"en": "Send to the reporting partner", "hi": "Reporting partner ko seedha bhejiye"}
    needs = "An approved partner intake API (PARTNER_API_URL, PARTNER_API_KEY)."

    def available(self) -> bool:
        return bool(os.getenv("PARTNER_API_URL"))

    def send(self, payload: dict, pack: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if os.getenv("PARTNER_API_KEY"):
            headers["Authorization"] = f"Bearer {os.getenv('PARTNER_API_KEY')}"
        r = httpx.post(os.getenv("PARTNER_API_URL"), json=payload, headers=headers, timeout=20)
        r.raise_for_status()
        try:
            ref = r.json().get("reference") or r.json().get("ack")
        except ValueError:
            ref = None
        return {"status": "sent", "detail": "Accepted by partner", "partner_reference": ref}


CHANNELS: dict[str, Channel] = {c.name: c for c in (ManualChannel(), BankEmailChannel(), PartnerApiChannel())}


def get(name: str) -> Optional[Channel]:
    return CHANNELS.get(name)


def listing(lang: str = "en") -> list[dict]:
    return [c.describe(lang) for c in CHANNELS.values()]
