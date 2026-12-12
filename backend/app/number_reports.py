"""Reports about a fraudster's number, with guards against fake reports.

Why this exists: when many real people independently report the same number, the next person who
gets a call from it can be warned. Why it is careful: anyone can invent a story to get an innocent
person's number flagged. So:

  1. Proof counts. A number from a forwarded message or a finished complaint counts; a number only
     typed into a question does not count towards a warning.
  2. One person, one vote, and a daily limit. A reporter counts once per number and at most
     DAILY_LIMIT new numbers a day; more than that is kept but never counted.
  3. Independent reports only. A warning needs MIN_REPORTERS different people over at least
     MIN_DAYS different days. A burst of reports from brand-new reporters within an hour is held.
  4. Never tagged: 1930, 100, 112, toll-free and short numbers, bank sender IDs.
  5. The owner can reply. A message from the reported number itself pauses the warning for review.
  6. No public list. Numbers and reporters are stored only as salted hashes, deleted after
     RETENTION_DAYS, and a warning is shown only to someone who already has that number in front of them.
  7. Warnings are worded as "others reported this, not verified, could be spoofed", never "fraud number".

The real reports go to the government (Chakshu / 1930) in the person's own name; this is only a hint.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from pydantic import BaseModel

from . import db

SALT = os.getenv("NUMBER_SALT", "thagi-report-local-salt")
MIN_REPORTERS = 3
MIN_DAYS = 2
DAILY_LIMIT = 3
WINDOW_DAYS = 30
RETENTION_DAYS = 90
BURST_SIZE = 4                     # this many counted reports within an hour ...
BURST_NEW_SHARE = 0.5              # ... mostly from reporters seen for the first time today = held

NEVER_TAG = {"1930", "100", "112", "101", "102", "108", "181", "1091", "1098", "14422", "155260"}
COUNTED_PROOF = {"message", "complaint"}

# A number used in the live demo already has two older reports from other people, so one live
# report shows the warning loop end to end. Only seeded when DEMO_SEED is not "0".
DEMO_NUMBER = "9812345670"


class Signal(BaseModel):
    warn: bool = False
    counted: int = 0
    days: int = 0
    status: str = "none"           # none | few | warn | held | paused | never


def _hash(value: str) -> str:
    return hashlib.sha256(f"{SALT}:{value}".encode()).hexdigest()


def clean_number(value: str) -> Optional[str]:
    """10-digit Indian mobile or a UPI ID; None for anything that must never be tagged."""
    v = (value or "").strip().lower()
    if "@" in v:
        return v if re.fullmatch(r"[a-z0-9.\-_]{2,64}@[a-z][a-z0-9]{1,30}", v) else None
    digits = re.sub(r"\D", "", v)
    if digits in NEVER_TAG or digits.startswith(("1800", "1860")) or len(digits) < 10:
        return None
    digits = digits[-10:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


def _conn() -> sqlite3.Connection:
    con = db._conn()
    con.execute(
        """CREATE TABLE IF NOT EXISTS number_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, number_hash TEXT, reporter_hash TEXT, proof TEXT,
            pattern TEXT, held INTEGER DEFAULT 0, created_at TEXT,
            UNIQUE(number_hash, reporter_hash))"""
    )
    con.execute("CREATE TABLE IF NOT EXISTS number_paused (number_hash TEXT PRIMARY KEY, paused_at TEXT)")
    return con


def _now() -> datetime:
    return datetime.now()


def seed_demo() -> None:
    if os.getenv("DEMO_SEED", "1") == "0":
        return
    with _conn() as con:
        h = _hash(DEMO_NUMBER)
        for i, days in enumerate((9, 3), 1):
            con.execute("INSERT OR IGNORE INTO number_reports (number_hash, reporter_hash, proof, pattern, created_at) "
                        "VALUES (?, ?, 'message', 'electricity', ?)",
                        (h, _hash(f"demo-seed-{i}"), (_now() - timedelta(days=days)).isoformat()))


def record(number: str, reporter: str, proof: str, pattern: str = "") -> str:
    """Store one report. Returns 'counted', 'weak', 'held', 'duplicate' or 'never' (never tell the reporter which)."""
    n = clean_number(number)
    if not n:
        return "never"
    nh, rh, now = _hash(n), _hash(reporter), _now()
    with _conn() as con:
        con.execute("DELETE FROM number_reports WHERE created_at < ?", ((now - timedelta(days=RETENTION_DAYS)).isoformat(),))
        if con.execute("SELECT 1 FROM number_reports WHERE number_hash=? AND reporter_hash=?", (nh, rh)).fetchone():
            return "duplicate"
        today = con.execute("SELECT COUNT(*) FROM number_reports WHERE reporter_hash=? AND created_at >= ?",
                            (rh, (now - timedelta(days=1)).isoformat())).fetchone()[0]
        held = 1 if today >= DAILY_LIMIT else 0
        con.execute("INSERT INTO number_reports (number_hash, reporter_hash, proof, pattern, held, created_at) VALUES (?,?,?,?,?,?)",
                    (nh, rh, proof, pattern, held, now.isoformat()))
    if held:
        return "held"
    return "counted" if proof in COUNTED_PROOF else "weak"


def signal(number: str) -> Signal:
    n = clean_number(number)
    if not n:
        return Signal(status="never")
    nh, now = _hash(n), _now()
    with _conn() as con:
        if con.execute("SELECT 1 FROM number_paused WHERE number_hash=?", (nh,)).fetchone():
            return Signal(status="paused")
        rows = con.execute(
            "SELECT reporter_hash, proof, held, created_at FROM number_reports WHERE number_hash=? AND created_at >= ?",
            (nh, (now - timedelta(days=WINDOW_DAYS)).isoformat())).fetchall()
        counted = [r for r in rows if r["proof"] in COUNTED_PROOF and not r["held"]]
        recent = [r for r in counted if datetime.fromisoformat(r["created_at"]) >= now - timedelta(hours=1)]
        if len(recent) >= BURST_SIZE:
            new = 0
            for r in recent:
                first = con.execute("SELECT MIN(created_at) FROM number_reports WHERE reporter_hash=?",
                                    (r["reporter_hash"],)).fetchone()[0]
                new += datetime.fromisoformat(first) >= now - timedelta(days=1)
            if new / len(recent) >= BURST_NEW_SHARE:
                return Signal(counted=len(counted), status="held")
    reporters = {r["reporter_hash"] for r in counted}
    days = {r["created_at"][:10] for r in counted}
    warn = len(reporters) >= MIN_REPORTERS and len(days) >= MIN_DAYS
    return Signal(warn=warn, counted=len(reporters), days=len(days), status="warn" if warn else ("few" if counted else "none"))


def owner_appeal(number: str, from_number: str) -> bool:
    """The person messaging FROM the reported number says it is theirs: pause the warning for review.

    On WhatsApp the sender's number is verified by WhatsApp itself, so this cannot be done for
    someone else's number. Returns True if paused."""
    n, f = clean_number(number), clean_number(from_number)
    if not n or n != f:
        return False
    with _conn() as con:
        con.execute("INSERT OR REPLACE INTO number_paused (number_hash, paused_at) VALUES (?, ?)", (_hash(n), _now().isoformat()))
    return True
