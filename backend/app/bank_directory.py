"""Where to report an unauthorised transaction, bank by bank.

Every number and address below was copied from the bank's own website (the `source` page),
checked on 12 December 2026. Banks change these: re-check the source pages before relying on them.
A bank that is not listed gets the safe advice: the number on the back of your debit card.
"""
from __future__ import annotations

from typing import Optional

BANKS = {
    "SBI": {"phone": "1800 11 1109", "email": "customercare@sbi.co.in",
            "note": "for unauthorised electronic transactions",
            "source": "https://sbi.bank.in/web/customer-care/contact-us/"},
    "HDFC Bank": {"phone": "1800 258 6161", "email": None,
                  "note": "for card, NetBanking and UPI transactions not done by you",
                  "source": "https://www.hdfc.bank.in/need-help/report-unauthorized-transactions"},
    "ICICI Bank": {"phone": "1800 2662", "email": None,
                   "note": "ICICI Bank's fraud helpline",
                   "source": "https://icicibank.com/online-safe-banking/report-unauthorized-transaction"},
    "Axis Bank": {"phone": "1800 103 5577", "email": None,
                  "note": "toll-free phone banking; also 'Report a Fraud' on axisbank.com",
                  "source": "https://www.axis.bank.in/fraud-awareness/fraudulent-transaction"},
    "Kotak Mahindra Bank": {"phone": "1800 209 0000", "email": None,
                            "note": "for fraud or any unauthorised transaction, 24x7",
                            "source": "https://kotak.com/en/customer-service/contact-us/phone-banking.html"},
    "Punjab National Bank": {"phone": "1800 1800", "email": "care@pnb.co.in",
                             "note": "24x7 contact centre (also 1800 2021)",
                             "source": "https://pnb.bank.in/contact-centre.html"},
    "Bank of Baroda": {"phone": "1800 5700", "email": "channelblock@bankofbaroda.bank.in",
                       "note": "choose option 1 to report a fraud or an unauthorised transaction",
                       "source": "https://bankofbaroda.bank.in/customer-care.htm"},
    "Canara Bank": {"phone": "1800 1030", "email": "hocss1@canarabank.com",
                    "note": "24x7 call centre",
                    "source": "https://canarabank.bank.in/pages/contactus"},
    "India Post Payments Bank": {"phone": "1800 8899 860", "email": None,
                                 "note": "for unauthorised electronic banking transactions",
                                 "source": "https://ippbonline.bank.in/web/ippb/report-unauthorized-transactions"},
}


def lookup(bank: Optional[str]) -> Optional[dict]:
    return BANKS.get(bank or "")
