"""Data models shared by the API and the extraction pipeline."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Lang = Literal["hi", "en", "bn", "mr", "ta", "kn"]


class Transaction(BaseModel):
    amount: Optional[int] = None          # rupees, whole number
    time: Optional[str] = None            # "12:40"
    date: Optional[str] = None            # "2026-11-28" or "today"
    bank: Optional[str] = None
    app: Optional[str] = None
    utr: Optional[str] = None             # 12-digit UPI reference, only from SMS / typed
    to_upi: Optional[str] = None


class Fraudster(BaseModel):
    phones: List[str] = Field(default_factory=list)
    upi_ids: List[str] = Field(default_factory=list)
    urls: List[str] = Field(default_factory=list)
    apps: List[str] = Field(default_factory=list)   # AnyDesk, APK names, fake apps
    claimed_identity: Optional[str] = None          # "SBI", "police", "BESCOM"


class Case(BaseModel):
    fraud_type: str = "other"
    channel: Optional[str] = None                    # call, sms, whatsapp, link, ...
    victim_bank: Optional[str] = None
    transactions: List[Transaction] = Field(default_factory=list)
    fraudster: Fraudster = Field(default_factory=Fraudster)
    narrative: str = ""                              # cleaned story (sensitive data removed)
    language: Lang = "hi"
    confirmed: bool = False
    skipped_fields: List[str] = Field(default_factory=list)
    # a number or time the person said that could belong to more than one payment: we ask which, never guess
    pending_fix: Optional[dict] = None


class Question(BaseModel):
    field: str
    text: str
    input: Literal["voice", "sms", "voice_or_sms"] = "voice"


class AnalyzeRequest(BaseModel):
    text: str
    case: Optional[Case] = None
    source: Literal["wispr_app", "browser_speech", "wispr_api", "typed", "demo"] = "typed"
    ui_lang: Optional[Lang] = None          # the language button the person picked


class AnalyzeResponse(BaseModel):
    status: Literal["ok", "unclear", "other_language", "sensitive", "sms_mismatch"]
    case: Case
    reply: str
    summary: Optional[str] = None
    next_question: Optional[Question] = None
    warnings: List[str] = Field(default_factory=list)
    engine: str = "rules"


class AnswerRequest(BaseModel):
    case: Case
    field: str
    text: str


class CorrectRequest(BaseModel):
    case: Case
    text: str


class SmsRequest(BaseModel):
    case: Case
    sms: str
    force: bool = False          # the person confirmed an SMS whose amount they had not mentioned


class IntentRequest(BaseModel):
    text: str


class TranscribeRequest(BaseModel):
    audio_b64: str
    language: Optional[str] = None


class ComplaintRequest(BaseModel):
    case: Case
