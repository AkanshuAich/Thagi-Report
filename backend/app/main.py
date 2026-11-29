"""Thagi Report API. Also serves the built React app, so one container runs everything."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import channels, db
from .dialogue import apply_answer, apply_correction, check_sms, explain_no_change, intent, next_question, summary, t
from .extractor import extract
from .llm import classify_fraud, llm_configured
from .models import (Case, AnalyzeRequest, AnalyzeResponse, AnswerRequest, ComplaintRequest, CorrectRequest,
                     IntentRequest, SmsRequest, TranscribeRequest)
from .normalize import detect_language, hindi_score, word_count
from .outputs import build_pack
from .portal import intake_payload, portal_steps
from .safety import find_secrets, scrub
from .sms_match import (Choice, SmsItem, apply_choices, describe, match_messages, match_spoken, reply_sms,
                        split_messages, utr_from_speech)
from .sms_parser import parse_sms
from .stt_wispr import transcribe, wispr_configured
from .vocab import dictionary_context

app = FastAPI(title="Thagi Report API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

FRAUD_SIGNALS = ("kat", "gaye", "rupaye", "rs", "paise", "upi", "otp", "fraud", "scam", "link", "call", "debit",
                 "bank", "money", "paid", "transfer", "account", "kyc", "police", "loan", "job", "thagi", "dhokha")


def _respond(case, lang, warnings=None, engine="rules", status="ok", reply_key=None) -> AnalyzeResponse:
    q = next_question(case)
    s = summary(case)
    if reply_key:
        reply = t(reply_key, lang)
    else:
        reply = s + " " + t("confirm", lang) if not case.confirmed else (q.text if q else t("ready", lang))
    return AnalyzeResponse(status=status, case=case, reply=reply, summary=s, next_question=q,
                           warnings=warnings or [], engine=engine)


@app.get("/api/health")
def health():
    return {"status": "ok", "wispr_api": wispr_configured(), "llm": llm_configured(),
            "engines": {"speech": "wispr_flow_api" if wispr_configured() else "wispr_flow_app",
                        "extraction": "llm+rules" if llm_configured() else "rules"}}


@app.get("/api/vocabulary")
def vocabulary():
    """The word list to add to Wispr Flow's personal dictionary."""
    return {"words": dictionary_context()}


@app.post("/api/transcribe")
async def api_transcribe(req: TranscribeRequest):
    result = await transcribe(req.audio_b64, req.language)
    if not result["ok"]:
        code = 503 if result["error"] == "key_not_set" else 502
        return JSONResponse(result, status_code=code)
    return result


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest):
    text = req.text.strip()
    lang_detected = detect_language(text)
    lang = req.case.language if req.case else ("en" if lang_detected == "en" else "hi")
    warnings: list[str] = []

    if lang_detected == "other":
        case = req.case or extract("")
        return _respond(case, lang, status="other_language", reply_key="other_language")

    sensitive = find_secrets(text)
    if sensitive:
        text = scrub(text)
        warnings.append("sensitive_removed")

    low = text.lower()
    if word_count(text) < 5 or not any(s in low for s in FRAUD_SIGNALS) and not any(ch.isdigit() for ch in text):
        case = req.case or extract("")
        case.language = lang
        return _respond(case, lang, warnings, status="unclear", reply_key="unclear")

    case = extract(text, req.case)
    if req.case is None and req.ui_lang:
        # follow the button they chose unless the story is clearly in the other language
        score = hindi_score(text)
        case.language = "hi" if score >= 0.2 else ("en" if score < 0.06 else req.ui_lang)
    engine = "rules"
    better = await classify_fraud(text)
    if better and case.fraud_type in ("other", "remote_access"):
        case.fraud_type, engine = better, "llm+rules"
    case.narrative = scrub(case.narrative)
    resp = _respond(case, case.language, warnings, engine=engine)
    if sensitive:
        resp.status = "sensitive"
        resp.reply = t("sensitive", case.language) + " " + resp.reply
    return resp


@app.post("/api/intent")
def api_intent(req: IntentRequest):
    return {"intent": intent(req.text)}


@app.post("/api/confirm", response_model=AnalyzeResponse)
def confirm(req: ComplaintRequest):
    case = req.case.model_copy(deep=True)
    case.confirmed = True
    return _respond(case, case.language)


@app.post("/api/correct", response_model=AnalyzeResponse)
def correct(req: CorrectRequest):
    if find_secrets(req.text):
        return _respond(req.case, req.case.language, ["sensitive_removed"], status="sensitive", reply_key="sensitive")
    case, changed = apply_correction(req.case, req.text)
    lang = case.language
    if not changed:
        reason, values = explain_no_change(req.case, req.text)
        if reason == "not_understood_fix":
            return _respond(case, lang, status="unclear", reply_key=reason)
        resp = _respond(req.case, lang)          # read it back again so they can say "haan"
        resp.reply = t(reason, lang, **values) + " " + resp.reply
        return resp
    case.confirmed = False
    resp = _respond(case, lang)
    resp.reply = t("fixed", lang) + " " + resp.reply
    return resp


@app.post("/api/answer", response_model=AnalyzeResponse)
def answer(req: AnswerRequest):
    if find_secrets(req.text):
        return _respond(req.case, req.case.language, ["sensitive_removed"], status="sensitive", reply_key="sensitive")
    case, error = apply_answer(req.case, req.field, req.text)
    case.confirmed = True
    if error:
        # "theek hai, paste karta hoon" is not a mistake, so it is not counted as one
        return _respond(case, case.language, status="ok" if error == "sms_how" else "unclear", reply_key=error)
    resp = _respond(case, case.language)
    if req.field in case.skipped_fields:
        resp.reply = t("skipped", case.language) + " " + resp.reply
    return resp


@app.post("/api/sms", response_model=AnalyzeResponse)
def sms(req: SmsRequest):
    facts = parse_sms(req.sms)
    lang = req.case.language
    case, problem, values = check_sms(req.case, facts, force=req.force)
    if problem:
        status = "sms_mismatch" if problem == "sms_mismatch" else "unclear"
        resp = _respond(req.case, lang, status=status)
        resp.reply = t(problem, lang, **values)
        return resp
    case.confirmed = True
    resp = _respond(case, lang)
    resp.reply = t("sms_ok", lang, utr=values["utr"]) + " " + resp.reply
    return resp


class MatchRequest(BaseModel):
    case: Case
    text: Optional[str] = None            # one or many SMS pasted or shared together
    items: Optional[List[SmsItem]] = None  # SMS read on the phone, with sender names
    from_number: Optional[str] = None      # keypad phone: use the SMS it forwarded to us
    spoken: bool = False                   # the person read the SMS out loud instead of pasting it


class UtrRequest(BaseModel):
    case: Case
    text: str                              # just the Ref number digits, spoken


class ConfirmSmsRequest(BaseModel):
    case: Case
    choices: List[Choice]


class PhoneReplyRequest(BaseModel):
    case: Case
    complaint_id: str


@app.post("/api/sms/match")
def sms_match(req: MatchRequest):
    if req.spoken and req.text:
        return match_spoken(req.case, req.text)
    items: list[SmsItem] = list(req.items or [])
    if req.text:
        items += [SmsItem(body=b) for b in split_messages(req.text)]
    if req.from_number:
        items += [SmsItem(body=r["body"], received_at=r["received_at"]) for r in db.recent_inbound(req.from_number)]
    result = match_messages(req.case, items)
    result.reply = describe(result, req.case)
    return result


@app.post("/api/sms/utr")
def sms_utr(req: UtrRequest):
    """Ref number read aloud digit by digit, after the full SMS was not clear enough."""
    utr, reply = utr_from_speech(req.case, req.text)
    return {"ok": bool(utr), "utr": utr, "reply": reply}


@app.post("/api/sms/confirm", response_model=AnalyzeResponse)
def sms_confirm(req: ConfirmSmsRequest):
    case = apply_choices(req.case, req.choices)
    case.confirmed = True
    resp = _respond(case, case.language)
    added = "Jud gaya." if case.language == "hi" else "Added."
    resp.reply = f"{added} {resp.reply}"
    return resp


@app.post("/api/sms/inbound")
async def sms_inbound(request: Request):
    """Webhook for an SMS provider (e.g. Exotel): a keypad phone forwards its bank SMS to our number."""
    if request.headers.get("content-type", "").startswith("application/json"):
        data = await request.json()
    else:
        data = dict(await request.form())
    sender = str(data.get("From") or data.get("from") or "").strip()
    body = str(data.get("Body") or data.get("body") or "").strip()
    if not sender or not body:
        raise HTTPException(400, "From and Body are required")
    for part in split_messages(body):
        db.save_inbound(sender, part)
    return {"stored": True}


@app.post("/api/phone/reply")
def phone_reply(req: PhoneReplyRequest):
    """The SMS we send back to a keypad phone once the complaint is ready."""
    return {"messages": reply_sms(req.case, req.complaint_id)}


@app.post("/api/complaint")
def complaint(req: ComplaintRequest):
    pack = build_pack(req.case)
    cid = db.save(req.case.model_dump(), pack)
    return {"id": cid, "pack": pack, "reply": t("ready", req.case.language)}


@app.get("/api/complaints")
def complaints():
    return {"items": db.list_all()}


@app.get("/api/complaints/{cid}")
def complaint_detail(cid: str):
    item = db.get(cid)
    if not item:
        raise HTTPException(404, "Complaint not found")
    return item


def _saved(cid: str) -> tuple[dict, Case]:
    item = db.get(cid)
    if not item:
        raise HTTPException(404, "Complaint not found")
    return item, Case(**item["case"])


@app.get("/api/complaints/{cid}/portal")
def complaint_portal(cid: str):
    """The complaint as the portal form's fields, in order, for the "fill the portal with me" steps."""
    item, case = _saved(cid)
    return {"id": cid, "steps": portal_steps(case)}


@app.get("/api/complaints/{cid}/intake.json")
def complaint_intake(cid: str):
    """Structured complaint data, the shape a partner bank or reporting channel would take in."""
    item, case = _saved(cid)
    payload = intake_payload(case, cid, item["created_at"])
    return JSONResponse(payload, headers={"Content-Disposition": f'attachment; filename="{cid}.json"'})


@app.get("/api/channels")
def list_channels(lang: str = "en"):
    return {"channels": channels.listing(lang)}


class SendRequest(BaseModel):
    channel: str
    consent: bool = False                  # the person ticked "yes, send my complaint"


@app.post("/api/complaints/{cid}/send")
def complaint_send(cid: str, req: SendRequest):
    item, case = _saved(cid)
    ch = channels.get(req.channel)
    if not ch:
        raise HTTPException(404, "Unknown channel")
    if not req.consent:
        raise HTTPException(400, "The person's consent is needed before sending")
    if not ch.available():
        raise HTTPException(409, f"Not switched on yet. Needs: {ch.needs}")
    sent_before = [d for d in db.deliveries(cid) if d["channel"] == ch.name and d["status"] == "sent"]
    if len(sent_before) >= channels.MAX_SENDS_PER_CHANNEL:
        raise HTTPException(429, "Already sent to this channel")
    consent_at = datetime.now().isoformat(timespec="seconds")
    try:
        result = ch.send(intake_payload(case, cid, item["created_at"]), item["pack"])
    except Exception as e:  # network or mail server trouble: log it, tell the person to file manually
        db.log_delivery(cid, ch.name, "failed", str(e)[:300], consent_at)
        raise HTTPException(502, "Could not send right now. Please file it yourself on 1930 and the portal.")
    db.log_delivery(cid, ch.name, result["status"], result.get("detail", ""), consent_at)
    return result


@app.get("/api/complaints/{cid}/deliveries")
def complaint_deliveries(cid: str):
    _saved(cid)
    return {"items": db.deliveries(cid)}


@app.delete("/api/complaints/{cid}")
def complaint_delete(cid: str):
    if not db.delete(cid):
        raise HTTPException(404, "Complaint not found")
    return {"deleted": cid}


# ---- serve the React build -------------------------------------------------
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        file = STATIC_DIR / path
        if path and file.is_file():
            return FileResponse(file)
        return FileResponse(STATIC_DIR / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def no_frontend():
        return {"message": "Thagi Report API is running. Build the frontend (npm run build) to see the app."}
