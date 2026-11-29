"""Optional server-side transcription through the Wispr Flow API.

The main way to use Wispr Flow in this prototype is the Wispr Flow app's
dictation (it types straight into the story box). If an organisation API key
is set in WISPR_API_KEY, the mic button can also send recorded 16 kHz WAV here.
Without a key this returns a clear "key not set" message and nothing breaks.
"""
from __future__ import annotations

import os

import httpx

from .vocab import dictionary_context

WISPR_URL = os.getenv("WISPR_API_URL", "https://platform-api.wisprflow.ai/api/v1/dash/api")


def wispr_configured() -> bool:
    return bool(os.getenv("WISPR_API_KEY", "").strip())


async def transcribe(audio_b64: str, language: str | None = None) -> dict:
    key = os.getenv("WISPR_API_KEY", "").strip()
    if not key:
        return {"ok": False, "error": "key_not_set",
                "message": "WISPR_API_KEY is not set. Use Wispr Flow app dictation or the browser mic instead."}
    payload = {
        "audio": audio_b64,
        "language": [language] if language else ["hi", "en"],
        "context": {"app": {"type": "other"}, "dictionary_context": dictionary_context()},
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(WISPR_URL, json=payload, headers={"Authorization": f"Bearer {key}"})
        if r.status_code >= 400:
            return {"ok": False, "error": "wispr_error", "message": f"Wispr Flow returned {r.status_code}"}
        data = r.json()
        return {"ok": True, "text": data.get("text", ""), "language": data.get("detected_language")}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": "network", "message": str(exc)}
