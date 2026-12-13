"""Optional LLM helper. Off unless LLM_API_KEY is set.

It only improves the fraud type label; amounts, times, UTRs and IDs always come
from the rules and the user's confirmation, so the LLM can never invent a number.
Works with any OpenAI-compatible chat endpoint (OpenAI, Groq, Gemini's OpenAI mode).
"""
from __future__ import annotations

import json
import os

import httpx

from .vocab import FRAUD_TYPES


def llm_configured() -> bool:
    return bool(os.getenv("LLM_API_KEY", "").strip())


async def classify_fraud(text: str) -> str | None:
    if not llm_configured():
        return None
    url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    options = list(FRAUD_TYPES) + ["remote_access", "other"]
    prompt = (
        "Classify this Indian cyber-fraud victim's story into exactly one label from "
        f"{options}. Reply as JSON: {{\"fraud_type\": \"...\"}}.\n\nStory: {text[:3000]}"
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}],
                      "response_format": {"type": "json_object"}, "temperature": 0},
            )
        label = json.loads(r.json()["choices"][0]["message"]["content"]).get("fraud_type")
        return label if label in options else None
    except Exception:   # the rules result stands if the LLM fails for any reason
        return None


def understand_fix(payments: list[dict], said: str) -> list[dict] | None:
    """Turn a free-form correction ("arre woh second wala bees nahi baais tha") into edits to the payment list.

    Only proposes edits. The caller checks each one against what the person actually said (no invented numbers),
    and the person still hears the new read-back and says 'haan'. Any failure returns None: the rules' answer stands.
    """
    if not llm_configured():
        return None
    url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    prompt = (
        "A fraud victim in India is correcting the list of payments taken from their bank account. They may speak "
        "Hinglish, Hindi (Devanagari) or English, casually.\n"
        f"Current payments, numbered from 1: {json.dumps(payments)}\n"
        f"What they said: {said[:600]!r}\n\n"
        "Reply with JSON only: {\"edits\": [...]}. Allowed edits:\n"
        '{"op": "set_amount", "payment": N, "amount": RUPEES}\n'
        '{"op": "set_time", "payment": N, "time": "HH:MM"}   (24-hour; a bare 1 to 6 o\'clock means afternoon)\n'
        '{"op": "remove", "payment": N}\n'
        '{"op": "add", "amount": RUPEES, "time": "HH:MM" or null}   (only if they clearly say it was one more payment)\n'
        "Use only numbers they actually said (bees hazaar = 20000, baais hazaar = 22000). "
        "If it is not clear which payment they mean, reply {\"edits\": []}."
    )
    try:
        with httpx.Client(timeout=8) as client:
            r = client.post(url, headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
                            json={"model": model, "messages": [{"role": "user", "content": prompt}],
                                  "response_format": {"type": "json_object"}, "temperature": 0})
        edits = json.loads(r.json()["choices"][0]["message"]["content"]).get("edits")
        return edits if isinstance(edits, list) else None
    except Exception:
        return None
