"""Speech to text for WhatsApp voice notes (and, later, phone calls).

Wispr Flow is the person's own dictation tool; it cannot hear a voice note that arrives on our server.
So a voice note is transcribed here:
  1. The Wispr Flow API, if WISPR_API_KEY is set and ffmpeg is installed (it takes 16 kHz WAV, so the note is converted).
  2. Sarvam AI, if SARVAM_API_KEY is set (handles Hindi, English and Hinglish; accepts OGG/Opus as WhatsApp sends it).
     Used alone when there is no Wispr key, or as the backup when the Wispr call fails.
  3. Otherwise nothing: the chat politely asks the person to type or use the keyboard mic.
The audio is never stored: it lives in memory only while it is transcribed.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess

import httpx

from . import stt_wispr

SARVAM_URL = os.getenv("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text")


def configured() -> dict:
    return {"sarvam": bool(os.getenv("SARVAM_API_KEY", "").strip()),
            "wispr": stt_wispr.wispr_configured() and bool(shutil.which("ffmpeg"))}


async def _sarvam(audio: bytes, mime: str) -> str | None:
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if not key:
        return None
    ext = "ogg" if "ogg" in mime else ("mp3" if "mpeg" in mime else ("m4a" if "mp4" in mime else "audio"))
    try:
        async with httpx.AsyncClient(timeout=40) as client:
            r = await client.post(SARVAM_URL, headers={"api-subscription-key": key},
                                  files={"file": (f"note.{ext}", audio, mime or "application/octet-stream")},
                                  data={"model": os.getenv("SARVAM_STT_MODEL", "saaras:v4"), "language_code": "unknown",
                                        "mode": "codemix"})
        if r.status_code >= 400:
            return None
        return (r.json().get("transcript") or "").strip() or None
    except (httpx.HTTPError, ValueError):
        return None


def _to_wav16k(audio: bytes) -> bytes | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        done = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                               "-f", "wav", "pipe:1"], input=audio, capture_output=True, timeout=30, check=True)
        return done.stdout or None
    except (subprocess.SubprocessError, OSError):
        return None


async def _wispr(audio: bytes, lang: str | None = None) -> str | None:
    if not stt_wispr.wispr_configured():
        return None
    wav = _to_wav16k(audio)
    if not wav:
        return None
    # Bengali and Tamil cannot be told apart from speech alone: name the chat's language when it is a regional one
    result = await stt_wispr.transcribe(base64.b64encode(wav).decode(), lang if lang in ("bn", "mr", "ta", "kn") else None)
    return (result.get("text") or "").strip() or None if result.get("ok") else None


async def transcribe(audio: bytes, mime: str = "audio/ogg", lang: str | None = None) -> str | None:
    """Text of a voice note, or None when no speech service is set up or it failed."""
    if not audio:
        return None
    # Wispr Flow first when its API key is set (it is the product's voice layer); Sarvam is the backup.
    if stt_wispr.wispr_configured():
        return await _wispr(audio, lang) or await _sarvam(audio, mime)
    return await _sarvam(audio, mime)
