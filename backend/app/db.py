"""Tiny SQLite store for prepared complaints (the prototype's local list)."""
from __future__ import annotations

import json
import os
import random
import sqlite3
import string
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[1] / "data")) / "thagi.db"


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS complaints (
            id TEXT PRIMARY KEY, created_at TEXT, fraud_type TEXT, total INTEGER,
            bank TEXT, case_json TEXT, pack_json TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS inbound_sms (
            id INTEGER PRIMARY KEY AUTOINCREMENT, from_number TEXT, body TEXT, received_at TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id TEXT, channel TEXT, status TEXT,
            detail TEXT, consent_at TEXT, at TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS chats (
            chat_id TEXT PRIMARY KEY, state_json TEXT, updated_at TEXT)"""
    )
    return con


def save_inbound(from_number: str, body: str) -> None:
    """A message forwarded to our number (from a keypad phone, through the SMS provider's webhook)."""
    with _conn() as con:
        con.execute("INSERT INTO inbound_sms (from_number, body, received_at) VALUES (?,?,?)",
                    (from_number, body, datetime.now().isoformat(timespec="seconds")))


def recent_inbound(from_number: str, minutes: int = 60) -> list[dict]:
    since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with _conn() as con:
        rows = con.execute(
            "SELECT body, received_at FROM inbound_sms WHERE from_number = ? AND received_at >= ? ORDER BY id",
            (from_number, since),
        ).fetchall()
    return [dict(r) for r in rows]


def new_id() -> str:
    return "TR-" + datetime.now().strftime("%Y%m%d") + "-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))


def save(case: dict, pack: dict) -> str:
    cid = new_id()
    total = sum(t.get("amount") or 0 for t in case.get("transactions", []))
    with _conn() as con:
        con.execute(
            "INSERT INTO complaints VALUES (?,?,?,?,?,?,?)",
            (cid, datetime.now().isoformat(timespec="seconds"), case.get("fraud_type"), total,
             case.get("victim_bank"), json.dumps(case), json.dumps(pack)),
        )
    return cid


def list_all(limit: int = 50) -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT id, created_at, fraud_type, total, bank FROM complaints ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get(cid: str) -> dict | None:
    with _conn() as con:
        r = con.execute("SELECT * FROM complaints WHERE id = ?", (cid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["case"] = json.loads(d.pop("case_json"))
    d["pack"] = json.loads(d.pop("pack_json"))
    return d


def delete(cid: str) -> bool:
    with _conn() as con:
        return con.execute("DELETE FROM complaints WHERE id = ?", (cid,)).rowcount > 0


def log_delivery(complaint_id: str, channel: str, status: str, detail: str, consent_at: str) -> None:
    """Audit trail: every attempt to send a complaint anywhere, with when the person agreed."""
    with _conn() as con:
        con.execute(
            "INSERT INTO deliveries (complaint_id, channel, status, detail, consent_at, at) VALUES (?,?,?,?,?,?)",
            (complaint_id, channel, status, detail, consent_at, datetime.now().isoformat(timespec="seconds")),
        )


def deliveries(complaint_id: str) -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT channel, status, detail, consent_at, at FROM deliveries WHERE complaint_id = ? ORDER BY id",
            (complaint_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def load_chat(chat_id: str) -> dict | None:
    """Where a chat conversation stands (the WhatsApp number keeps one per phone number)."""
    with _conn() as con:
        row = con.execute("SELECT state_json FROM chats WHERE chat_id = ?", (chat_id,)).fetchone()
    return json.loads(row["state_json"]) if row else None


def save_chat(chat_id: str, state: dict) -> None:
    with _conn() as con:
        con.execute(
            "INSERT INTO chats (chat_id, state_json, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET state_json = excluded.state_json, updated_at = excluded.updated_at",
            (chat_id, json.dumps(state), datetime.now().isoformat(timespec="seconds")),
        )


def delete_chat(chat_id: str) -> None:
    with _conn() as con:
        con.execute("DELETE FROM chats WHERE chat_id = ?", (chat_id,))
