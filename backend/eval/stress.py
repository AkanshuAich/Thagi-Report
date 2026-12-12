"""Stress test: run every off-script story through the real engine and the real chat.

Run from backend/:   python -m eval.stress            (prints a table, writes eval/report.md)
Two things are measured:
  1. Field accuracy of the first read of the story (amount, time, bank, fraud type, fraudster).
  2. Whether the chat finishes: a complaint ends with a pack, a warning gets an alert, other
     inputs get a sensible reply. The simulated person answers like someone who knows little:
     "haan" to read-backs, "nahi pata" to questions, "SMS nahi hai" to the SMS step.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from app import chat  # noqa: E402
from app.extractor import extract  # noqa: E402

from .stories import HELD_OUT, STORIES  # noqa: E402

HERE = Path(__file__).resolve().parent
AUTO = {"confirm": "haan", "readback": "haan", "answer": "nahi pata", "sms": "SMS nahi hai",
        "sms_confirm": "haan", "utr_digits": "nahi pata"}
FIELDS = ("amounts", "time", "bank", "type", "fraudster")


def score_fields(story: dict) -> dict:
    exp = story["expect"]
    c = extract(story["text"])
    amounts = [x.amount for x in c.transactions if x.amount]
    times = [x.time for x in c.transactions if x.time]
    out = {}
    want = exp.get("amounts_any") or [exp.get("amounts", [])]
    out["amounts"] = sorted(amounts) in [sorted(w) for w in want]
    out["time"] = (times[0] if times else None) == exp.get("time")
    out["bank"] = c.victim_bank == exp.get("bank")
    if "type" in exp:
        out["type"] = c.fraud_type in exp["type"]
    if "phone" in exp or "upi" in exp:
        out["fraudster"] = (exp.get("phone") in [p[-10:] for p in c.fraudster.phones] if "phone" in exp else True) and \
                           (exp.get("upi") in c.fraudster.upi_ids if "upi" in exp else True)
    out["_got"] = {"amounts": amounts, "time": times[0] if times else None, "bank": c.victim_bank, "type": c.fraud_type}
    return out


def run_chat(story: dict) -> dict:
    cid = f"stress-{story['id']}"
    chat.reset(cid)
    sent, last, msgs = 0, None, []
    r = chat.handle(cid, story["text"])
    sent += 1
    msgs += [m.text for m in r.messages]
    kind = story["kind"]
    if kind == "empty":
        return {"ok": r.stage == "menu", "turns": sent, "stage": r.stage, "last": msgs[-1][:90]}
    if kind == "other_language":
        ok = any("Hindi" in m or "English" in m for m in msgs) and r.stage != "done"
        return {"ok": ok, "turns": sent, "stage": r.stage, "last": msgs[-1][:90]}
    if kind == "check":
        alerts = [m for m in r.messages if m.kind == "alert"]
        ok = bool(alerts) and alerts[0].level in story["expect"]["level"]
        return {"ok": ok, "turns": sent, "stage": r.stage, "level": alerts[0].level if alerts else None,
                "last": msgs[-1][:90]}
    told_story = 1
    for _ in range(16):
        if r.stage == "done" and r.complaint_id:
            return {"ok": True, "turns": sent, "stage": r.stage, "last": msgs[-1][:90]}
        if r.stage in ("menu", "after_check", "check"):
            reply = "2"
        elif r.stage == "story":
            reply = story["text"] if told_story < 2 else "nahi pata"
            told_story += 1
        else:
            reply = AUTO.get(r.stage, "haan")
        if (r.stage, reply) == last and r.stage not in ("answer",):
            pass
        last = (r.stage, reply)
        r = chat.handle(cid, reply)
        sent += 1
        msgs += [m.text for m in r.messages]
    return {"ok": False, "turns": sent, "stage": r.stage, "last": msgs[-1][:90] if msgs else ""}


def run_set(stories: list) -> dict:
    rows, totals = [], {f: [0, 0] for f in FIELDS}
    for s in stories:
        row = {"id": s["id"], "kind": s["kind"]}
        if s["kind"] == "complaint":
            f = score_fields(s)
            for k in FIELDS:
                if k in f:
                    totals[k][0] += int(f[k])
                    totals[k][1] += 1
            row["fields"] = {k: v for k, v in f.items() if not k.startswith("_")}
            row["got"] = f["_got"]
        row["chat"] = run_chat(s)
        rows.append(row)
    complaints = [r for r in rows if r["kind"] == "complaint"]
    comp_ok = sum(r["chat"]["ok"] for r in complaints)
    return {"rows": rows, "finished": sum(r["chat"]["ok"] for r in rows), "complaints": len(complaints), "comp_ok": comp_ok,
            "avg_turns": sum(r["chat"]["turns"] for r in complaints if r["chat"]["ok"]) / max(1, comp_ok),
            "acc": {k: (v[0], v[1], round(100 * v[0] / v[1]) if v[1] else None) for k, v in totals.items()}}


NAMES = {"amounts": "Amount(s)", "time": "Time", "bank": "Bank", "type": "Fraud type", "fraudster": "Fraudster number / UPI"}


def section(title: str, res: dict) -> list[str]:
    rows = res["rows"]
    lines = [f"## {title}", "",
             f"- Chat finished correctly: **{res['finished']} of {len(rows)}**",
             f"- Complaints that ended with a pack: **{res['comp_ok']} of {res['complaints']}** "
             f"(average {res['avg_turns']:.1f} messages from the person)", "",
             "| Field (first read of the story) | Correct | Accuracy |", "| --- | --- | --- |"]
    for k in FIELDS:
        c, n, p = res["acc"][k]
        if n:
            lines.append(f"| {NAMES[k]} | {c} of {n} | {p}% |")
    lines += ["", "| Story | Kind | Chat | Turns | Fields missed on first read |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        missed = ", ".join(k for k, v in r.get("fields", {}).items() if not v) or "-"
        if r.get("fields") and missed != "-":
            missed += f" (got {r['got']})"
        lines.append(f"| {r['id']} | {r['kind']} | {'ok' if r['chat']['ok'] else 'FAIL at ' + r['chat']['stage']} | "
                     f"{r['chat']['turns']} | {missed} |")
    return lines + [""]


def main() -> int:
    t0 = time.time()
    tuned, held = run_set(STORIES), run_set(HELD_OUT)
    secs = time.time() - t0
    lines = ["# Stress test report", "",
             f"{len(STORIES) + len(HELD_OUT)} off-script stories, run in {secs:.1f} s. The person in each chat knows little: "
             "they say 'haan' to read-backs, 'nahi pata' to questions and 'SMS nahi hai' to the SMS step.", "",
             "The first set was used to find and fix bugs. The held-out set was written after the fixes and never tuned on, "
             "so its numbers are the honest ones to quote. Fields the first read misses are asked as follow-up questions, "
             "so the pack still gets made.", ""]
    lines += section(f"Held-out set ({len(HELD_OUT)} stories, never tuned on)", held)
    lines += section(f"Development set ({len(STORIES)} stories, used to fix bugs)", tuned)
    report = "\n".join(lines)
    (HERE / "report.md").write_text(report, encoding="utf-8")
    (HERE / "report.json").write_text(json.dumps({"held_out": held, "development": tuned}, indent=1, ensure_ascii=False),
                                      encoding="utf-8")
    print(report)
    return 0 if tuned["finished"] == len(STORIES) and held["finished"] == len(HELD_OUT) else 1


if __name__ == "__main__":
    sys.exit(main())
