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
