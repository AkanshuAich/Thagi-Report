"""Thagi Report API. Also serves the built React app, so one container runs everything."""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import channels, chat, db
from . import number_reports
from . import live, whatsapp_meta
from .dialogue import (apply_answer, apply_correction, check_sms, explain_no_change, intent, next_question, summary, t,
                       which_payment)
from .extractor import extract
from .llm import classify_fraud, llm_configured
from .models import (Case, AnalyzeRequest, AnalyzeResponse, AnswerRequest, ComplaintRequest, CorrectRequest,
                     IntentRequest, SmsRequest, TranscribeRequest)
from .normalize import detect_language, hindi_score, normalise, word_count
from .outputs import build_pack
from .portal import intake_payload, portal_steps
from .scam_check import check as scam_check
from .safety import find_secrets, scrub
from .sms_match import (Choice, SmsItem, apply_choices, describe, match_messages, match_spoken, reply_sms,
                        split_messages, utr_from_speech)
from .sms_parser import parse_sms
from .stt_wispr import transcribe, wispr_configured
from .vocab import dictionary_context

app = FastAPI(title="Thagi Report API", version="0.1.0")
number_reports.seed_demo()          # demo data: one number with two older reports (switch off with DEMO_SEED=0)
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
    if lang_detected in ("bn", "mr", "ta", "kn"):
        lang = lang_detected                                   # spoken in a regional language: answer in it
    else:
        lang = req.case.language if req.case else ("en" if lang_detected == "en" else "hi")
    warnings: list[str] = []

    if lang_detected == "other":
        case = req.case or extract("")
        return _respond(case, lang, status="other_language", reply_key="other_language")

    sensitive = find_secrets(text)
    if sensitive:
        text = scrub(text)
        warnings.append("sensitive_removed")

    low = normalise(text).lower()                             # Bengali, Tamil...: their fraud words become ours
    if word_count(text) < 5 or not any(s in low for s in FRAUD_SIGNALS) and not any(ch.isdigit() for ch in low):
        case = req.case or extract("")
        case.language = lang
        return _respond(case, lang, warnings, status="unclear", reply_key="unclear")

    case = extract(text, req.case)
    if lang_detected in ("bn", "mr", "ta", "kn"):
        case.language = lang_detected                         # they spoke Bengali, Marathi, Tamil or Kannada
    elif req.case is None and req.ui_lang in ("bn", "mr", "ta", "kn"):
        case.language = req.ui_lang                           # they picked that language on screen
    elif req.case is None and req.ui_lang:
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
    if not changed and case.pending_fix:                 # a number that fits more than one payment: ask which
        resp = _respond(case, lang, status="unclear")
        resp.reply = which_payment(case)[0]
        return resp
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
    if error == "which_payment":
        resp = _respond(case, case.language, status="unclear")
        resp.reply = which_payment(case)[0]
        return resp
    if error == "corrected":                             # they fixed a payment instead of answering: say so, carry on
        resp = _respond(case, case.language)
        resp.reply = t("fixed", case.language) + " " + summary(case) + " " + resp.reply
        return resp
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
    added = {"hi": "Jud gaya.", "bn": "যোগ হয়েছে।", "mr": "जोडले.", "ta": "சேர்க்கப்பட்டது.", "kn": "ಸೇರಿಸಲಾಗಿದೆ."}.get(case.language, "Added.")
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


class ScamCheckRequest(BaseModel):
    text: str
    language: Optional[str] = None


@app.post("/api/scam-check")
def api_scam_check(req: ScamCheckRequest):
    """'Kya yeh thagi hai?': a quick verdict, its reason and what to do now."""
    return scam_check(req.text, req.language)


class ChatRequest(BaseModel):
    chat_id: str
    text: str = ""
    forwarded: bool = False          # the text was forwarded from the phone's inbox (counts as proof)


@app.post("/api/chat")
def api_chat(req: ChatRequest):
    """One message to the Thagi Report chat number. The chat remembers its place per chat_id (phone number)."""
    if not re.fullmatch(r"[A-Za-z0-9_+\-]{3,64}", req.chat_id):
        raise HTTPException(400, "Bad chat_id")
    return chat.handle(req.chat_id, req.text[:6000], req.forwarded)


@app.post("/api/chat/reset")
def api_chat_reset(req: ChatRequest):
    chat.reset(req.chat_id)
    return {"reset": True}


@app.post("/api/chat/inbound")
async def chat_inbound(request: Request):
    """Webhook shape for a WhatsApp Business API provider: From and Body in, text replies out."""
    if request.headers.get("content-type", "").startswith("application/json"):
        data = await request.json()
    else:
        data = dict(await request.form())
    sender = re.sub(r"\D", "", str(data.get("From") or data.get("from") or ""))
    body = str(data.get("Body") or data.get("body") or data.get("text") or "")
    if len(sender) < 10:
        raise HTTPException(400, "From is required")
    reply = chat.handle("wa" + sender, body[:6000])
    return {"to": sender, "replies": [m.text for m in reply.messages]}


# ---- WhatsApp on a real phone, through Meta's Cloud API -------------------------------------------
@app.get("/api/whatsapp/meta")
def whatsapp_meta_verify(request: Request):
    """Meta calls this once when the webhook is added in the dashboard."""
    q = request.query_params
    challenge = whatsapp_meta.verify(q.get("hub.mode"), q.get("hub.verify_token"), q.get("hub.challenge"))
    if challenge is None:
        raise HTTPException(403, "Verify token does not match META_VERIFY_TOKEN")
    return PlainTextResponse(challenge)


@app.post("/api/whatsapp/meta")
async def whatsapp_meta_inbound(request: Request, background: BackgroundTasks):
    """Every WhatsApp message. Answer 200 at once (Meta retries slow answers); the chat runs in the background."""
    raw = await request.body()
    if not whatsapp_meta.signature_ok(raw, request.headers.get("x-hub-signature-256")):
        whatsapp_meta.note("bad_signature")
        raise HTTPException(401, "Bad signature")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "Not JSON")
    items = [i for i in whatsapp_meta.parse(payload) if whatsapp_meta.first_time(i.msg_id)]
    for item in items:
        whatsapp_meta.note("message_in", kind=item.kind, forwarded=item.forwarded)
        background.add_task(whatsapp_meta.handle, item)
    return {"received": len(items)}


@app.get("/api/whatsapp/status")
def whatsapp_status():
    """Setup check: which settings are present and what happened recently (no message text)."""
    return whatsapp_meta.status()


# ---- Live view: the real WhatsApp chat, mirrored on the big screen ---------------------------------------
def _local_only(request: Request) -> None:
    """The live view shows people's messages, so it answers only on this computer, never through the tunnel."""
    if os.getenv("LIVE_VIEW_PUBLIC") == "1":
        return
    if request.headers.get("cf-connecting-ip") or request.headers.get("cf-ray"):
        raise HTTPException(403, "The live view opens only on the computer running Thagi Report")


@app.get("/api/whatsapp/live")
def whatsapp_live(request: Request, since: int = 0):
    """Everything after `since`: messages in, replies out, and the complaint as it fills in."""
    _local_only(request)
    return live.since(since)


@app.get("/api/whatsapp/live/stream")
async def whatsapp_live_stream(request: Request, since: int = 0):
    """The same, pushed to the browser the moment it happens (server-sent events)."""
    _local_only(request)

    last = request.headers.get("last-event-id", "")
    start = int(last) if last.isdigit() else since           # a reconnecting browser says where it got to

    async def events():
        seen, quiet = start, 0.0
        reset = seen > live.latest_seq()                     # the server restarted: send everything afresh
        if reset:
            seen = 0
        yield "retry: 1500\n\n"
        if reset:
            yield f"id: {live.latest_seq()}\ndata: {json.dumps({**live.since(0), 'reset': True}, ensure_ascii=False)}\n\n"
            seen = live.latest_seq()
        while not await request.is_disconnected():
            if live.latest_seq() != seen:
                batch = live.since(seen)
                seen = batch["seq"]
                quiet = 0.0
                yield f"id: {seen}\ndata: {json.dumps(batch, ensure_ascii=False)}\n\n"
            else:
                await asyncio.sleep(0.2)
                quiet += 0.2
                if quiet >= 15:                         # keeps proxies from closing a quiet connection
                    quiet = 0.0
                    yield ": still here\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/whatsapp/live/clear")
def whatsapp_live_clear(request: Request):
    _local_only(request)
    live.clear()
    return {"ok": True}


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
