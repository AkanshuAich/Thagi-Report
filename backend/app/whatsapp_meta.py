"""WhatsApp through Meta's Cloud API: a real phone talks to the same chat engine as /chat.

Flow: a WhatsApp user writes or sends a voice note -> Meta calls our webhook -> we answer 200 at once
-> in the background: voice note to text, chat.handle(), each reply sent back through the Graph API.

Settings (environment variables; nothing here is needed for the rest of the app to run):
  META_TOKEN         access token (the temporary one from API Setup lasts 24 hours; a System User token does not expire)
  META_PHONE_ID      the business phone number ID (optional: taken from each webhook if not set)
  META_VERIFY_TOKEN  any secret word; type the same word in the Meta dashboard when adding the webhook
  META_APP_SECRET    the app secret; when set, every webhook's X-Hub-Signature-256 is checked
  META_API_VERSION   Graph API version, default v23.0
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
from collections import OrderedDict, deque
from typing import Awaitable, Callable, List, Optional

import httpx
from pydantic import BaseModel

from . import chat, live, stt
from .i18n import STRINGS, pick

log = logging.getLogger("thagi.whatsapp")

GRAPH = "https://graph.facebook.com"
MAX_TEXT = 4000                 # WhatsApp allows 4,096 characters in a text message
MAX_BUTTON_BODY = 1024          # body of a message with reply buttons
MAX_BUTTONS = 3
MAX_TITLE = 20                  # a reply button's title


class Inbound(BaseModel):
    wa_id: str                  # sender, digits only, e.g. 919876543210
    msg_id: str
    kind: str                   # text | audio | button | other
    text: str = ""
    media_id: str = ""
    mime: str = ""
    forwarded: bool = False
    phone_id: str = ""          # our business number's ID, from the webhook


def settings() -> dict:
    return {
        "token": os.getenv("META_TOKEN", "").strip(),
        "phone_id": os.getenv("META_PHONE_ID", "").strip(),
        "verify_token": os.getenv("META_VERIFY_TOKEN", "").strip(),
        "app_secret": os.getenv("META_APP_SECRET", "").strip(),
        "version": os.getenv("META_API_VERSION", "v23.0").strip() or "v23.0",
    }


# ---- what happened recently, for the setup check page (no message text is kept) -------------------
EVENTS: deque = deque(maxlen=20)


def note(event: str, **kw) -> None:
    EVENTS.append({"at": time.strftime("%H:%M:%S"), "event": event, **kw})


def status() -> dict:
    s = settings()
    return {"token_set": bool(s["token"]), "phone_id_set": bool(s["phone_id"]), "verify_token_set": bool(s["verify_token"]),
            "signature_check": bool(s["app_secret"]), "api_version": s["version"], "speech": stt.configured(),
            "recent": list(EVENTS)}


# ---- webhook checks ---------------------------------------------------------------------------------
def verify(mode: Optional[str], token: Optional[str], challenge: Optional[str]) -> Optional[str]:
    """Meta's one-time GET when the webhook is added: echo the challenge only if the verify token matches."""
    expected = settings()["verify_token"]
    if mode == "subscribe" and expected and token and hmac.compare_digest(token, expected):
        note("webhook_verified")
        return challenge or ""
    note("webhook_verify_refused")
    return None


def signature_ok(raw: bytes, header: Optional[str]) -> bool:
    secret = settings()["app_secret"]
    if not secret:
        return True                                   # not configured: accept (fine for a local demo)
    if not header or not header.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, header.split("=", 1)[1])


# ---- reading Meta's payload -----------------------------------------------------------------------
def parse(payload: dict) -> List[Inbound]:
    out: List[Inbound] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            phone_id = (value.get("metadata") or {}).get("phone_number_id", "")
            for m in value.get("messages") or []:
                kind = m.get("type", "")
                ctx = m.get("context") or {}
                item = Inbound(wa_id="".join(ch for ch in str(m.get("from", "")) if ch.isdigit()), msg_id=m.get("id", ""),
                               kind="other", phone_id=phone_id,
                               forwarded=bool(ctx.get("forwarded") or ctx.get("frequently_forwarded")))
                if kind == "text":
                    item.kind, item.text = "text", (m.get("text") or {}).get("body", "")
                elif kind == "audio":
                    a = m.get("audio") or {}
                    item.kind, item.media_id, item.mime = "audio", a.get("id", ""), a.get("mime_type", "audio/ogg")
                elif kind == "interactive":
                    r = (m.get("interactive") or {}).get("button_reply") or (m.get("interactive") or {}).get("list_reply") or {}
                    item.kind, item.text = "button", r.get("id") or r.get("title", "")
                elif kind == "button":                # a quick-reply button on a template
                    b = m.get("button") or {}
                    item.kind, item.text = "button", b.get("payload") or b.get("text", "")
                if item.wa_id and item.msg_id:
                    out.append(item)
    return out


# Meta resends a webhook when it thinks we did not answer in time: handle each message once.
_SEEN: "OrderedDict[str, float]" = OrderedDict()


def first_time(msg_id: str) -> bool:
    if msg_id in _SEEN:
        return False
    _SEEN[msg_id] = time.time()
    while len(_SEEN) > 2000:
        _SEEN.popitem(last=False)
    return True


# ---- sending ------------------------------------------------------------------------------------------
def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_payloads(to: str, text: str, buttons: List[str], lang: str = "hi") -> List[dict]:
    """One chat message -> the WhatsApp messages that carry it (text, and reply buttons when there are any)."""
    base = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to}
    if not buttons:
        return [{**base, "type": "text", "text": {"body": _clip(text, MAX_TEXT), "preview_url": True}}]
    out = []
    body = text
    if len(text) > MAX_BUTTON_BODY:                   # long text first, then a short line that carries the buttons
        out.append({**base, "type": "text", "text": {"body": _clip(text, MAX_TEXT), "preview_url": True}})
        body = pick(TEXT["choose"], lang)
    action = {"buttons": [{"type": "reply", "reply": {"id": _clip(b, 256), "title": _clip(b, MAX_TITLE)}}
                          for b in buttons[:MAX_BUTTONS]]}
    out.append({**base, "type": "interactive",
                "interactive": {"type": "button", "body": {"text": body}, "action": action}})
    return out


async def _graph_post(path: str, body: dict) -> int:
    s = settings()
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(f"{GRAPH}/{s['version']}/{path}", json=body,
                              headers={"Authorization": f"Bearer {s['token']}"})
    if r.status_code >= 400:
        note("send_failed", status=r.status_code, detail=r.text[:200])
    return r.status_code


# tests replace these two with fakes
send: Callable[[str, dict], Awaitable[int]] = _graph_post


async def _download_media(media_id: str) -> bytes:
    """Two steps: ask Meta for the media URL (it expires after 5 minutes), then fetch it with the token."""
    s = settings()
    headers = {"Authorization": f"Bearer {s['token']}"}
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        info = await client.get(f"{GRAPH}/{s['version']}/{media_id}", headers=headers)
        info.raise_for_status()
        url = info.json().get("url", "")
        if not url:
            return b""
        r = await client.get(url, headers=headers)
        r.raise_for_status()
        return r.content


download: Callable[[str], Awaitable[bytes]] = _download_media

TEXT = {
    "no_voice": {"hi": "Voice note abhi samajh nahi paaye. Kripya likh kar bhejiye, ya keyboard ke mic se bolkar likhiye.",
                 "en": "We could not understand the voice note just now. Please type it, or use your keyboard's mic to dictate."},
    "only_text": {"hi": "Abhi hum likha hua message ya voice note samajh sakte hain. Photo ki jagah, jo hua woh likh ya bol dijiye.",
                  "en": "For now we understand text and voice notes. Instead of a photo, please type or say what happened."},
    "heard": {"hi": "🎙 Humne suna: “{text}”", "en": "🎙 We heard: “{text}”"},
    "choose": {"hi": "Chuniye 👇", "en": "Choose 👇"},
}
for _lang, _table in STRINGS.items():                       # Bengali, Marathi, Tamil, Kannada (app/i18n.py)
    for _key, _text in _table.items():
        if _key.startswith("W.") and _key[2:] in TEXT:
            TEXT[_key[2:]][_lang] = _text


async def handle(item: Inbound) -> None:
    """Everything after the webhook has answered 200: understand, run the chat, send the replies."""
    s = settings()
    phone_id = s["phone_id"] or item.phone_id
    if not s["token"] or not phone_id:
        note("not_configured", missing="META_TOKEN" if not s["token"] else "META_PHONE_ID")
        return
    path = f"{phone_id}/messages"
    try:
        await send(path, {"messaging_product": "whatsapp", "status": "read", "message_id": item.msg_id})
    except httpx.HTTPError:
        pass                                          # the blue ticks are a nicety; never block the reply
    chat_id = "wa" + item.wa_id
    lang = chat.Chat(chat_id).lang
    text = item.text

    async def deliver(body: str, buttons: List[str], lang_: str) -> bool:
        """Send one chat message (one or two WhatsApp messages) and show it on the live screen, marked if it failed."""
        ok = True
        try:
            for payload in build_payloads(item.wa_id, body, buttons, lang_):
                ok = (await send(path, payload) or 200) < 400 and ok
        except httpx.HTTPError as exc:
            note("send_error", detail=str(exc)[:200])
            ok = False
        live.bot_message(item.wa_id, body, buttons, delivered=ok)
        return ok

    async def reply_line(body: str) -> None:              # a one-line answer outside the chat flow
        await deliver(body, [], lang)

    if item.kind == "audio":
        try:
            audio = await download(item.media_id)
        except httpx.HTTPError:
            audio = b""
        text = await stt.transcribe(audio, item.mime, lang) if audio else None
        note("voice_note", transcribed=bool(text), seconds_of_audio=None)
        live.user_message(item.wa_id, text or "🎤 Voice note", via="voice")
        if not text:
            await reply_line(pick(TEXT["no_voice"], lang))
            return
        await reply_line(pick(TEXT["heard"], lang).format(text=_clip(text, 300)))
    elif item.kind == "other":
        live.user_message(item.wa_id, "📎 Photo or file", via="other")
        await reply_line(pick(TEXT["only_text"], lang))
        return
    else:
        live.user_message(item.wa_id, text, via="forwarded" if item.forwarded else item.kind)
    reply = chat.handle(chat_id, text, forwarded=item.forwarded)
    note("chat_reply", stage=reply.stage, messages=len(reply.messages))
    live.case_update(item.wa_id, reply)
    for m in reply.messages:
        if not await deliver(m.text, m.buttons, reply.lang):
            return
