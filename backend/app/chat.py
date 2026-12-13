"""The Thagi Report chat number (WhatsApp in production).

One number, two jobs:
  1. "Kya yeh thagi hai?" - a quick check while a suspicious call or message is still going on.
  2. "Mere saath thagi ho gayi" - the full complaint, in the chat: story, read-back, corrections,
     missing details, forwarded bank SMS, and the complaint pack sent back as messages.

The chat keeps its place per phone number, so a person can come back later ("ab kya karun?").
Every step reuses the same engine as the app, so the complaint is identical whichever way it starts.
"""
from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel, Field

from datetime import datetime
from zoneinfo import ZoneInfo

from . import db
from . import normalize as nz
from . import number_reports as nr
from .dialogue import (apply_answer, apply_correction, explain_no_change, which_payment, fmt_time, intent, is_decline, missing_fields,
                       next_question, rupees, summary, t)
from .extractor import extract
from .i18n import LANGUAGE_LINE, LANGS, NAMES, PHRASE, STEPS, STRINGS, local_time, pick, switch_to
from .models import Case
from .outputs import _bank_call_line, build_pack
from .safety import find_secrets, scrub
from .scam_check import check, money_gone
from .sms_match import Choice, SmsItem, apply_choices, describe, match_messages, match_spoken, split_messages, utr_from_speech


class Msg(BaseModel):
    text: str
    kind: str = "text"                      # text | alert | pack | done | speak (read aloud automatically)
    level: Optional[str] = None             # for alerts: scam | suspicious | unknown
    buttons: List[str] = Field(default_factory=list)


class ChatReply(BaseModel):
    messages: List[Msg]
    stage: str
    lang: str = "hi"
    trace: List[str] = Field(default_factory=list)   # what the engine did this turn, in plain words (for the "how it understood" panel)
    case: Optional[Case] = None
    complaint_id: Optional[str] = None


def _w(*words: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + "|".join(words) + r")(?![a-z])", re.I)


GREET = _w(r"hi", r"hii+", r"hello", r"helo", r"namaste", r"namaskar", r"start", r"menu", r"hey")
NEW_CASE = _w(r"nayi complaint", r"naya complaint", r"new complaint", r"^\W*(?:nayi|naya|new)\W*$", r"restart", r"shuru se")  # a bare "naya" only when it is the whole message: "ek naya payment tha" is a correction
WANT_CHECK = _w(r"1", r"pehla", r"pehla wala", r"pehle wala", r"first", r"first one", r"option 1", r"check", r"jaanch", r"jaanchna", r"kya yeh thagi", r"kya ye thagi", r"thagi hai kya", r"scam hai kya",
                r"is this a scam", r"is it a scam", r"abhi call", r"call chal")
WANT_REPORT = _w(r"2", r"doosra", r"dusra", r"doosra wala", r"dusra wala", r"second", r"option 2", r"complaint", r"report", r"shikayat", r"paise chale gaye", r"paise gaye", r"thagi ho gayi",
                 r"fraud ho gaya", r"fraud ho gayi", r"lost money", r"i was cheated")
COPILOT = _w(r"call shuru", r"call start", r"call mein madad", r"call me madad", r"call karna hai", r"1930 call", r"start call",
              r"help me call", r"call help", r"madad karo", r"script padho", r"read the script")
GO_ON = _w(r"agla", r"agli", r"aage", r"next", r"haan", r"ha", r"ho gaya", r"bol diya", r"done", r"ok", r"okay", r"theek")
REPEAT = _w(r"dobara", r"phir se", r"fir se", r"repeat", r"again", r"kya bola", r"samjha nahi")
STOP = _w(r"ruko", r"band karo", r"stop", r"bas", r"chhodo", r"cancel", r"call kat gaya", r"call cut")
CHAKSHU = _w(r"chakshu", r"sarkar ko report", r"sarkar ko bata", r"number report", r"report karein", r"report kar do",
              r"report this number", r"report the number", r"report it", r"haan report")
APPEAL = _w(r"mera number hai", r"mera hi number", r"galat report", r"galti se report", r"my number", r"wrongly reported",
            r"not a fraud", r"fraud nahi hoon", r"main fraud nahi")
NEXT_STEPS = _w(r"ab kya", r"aage kya", r"aage", r"next", r"kya karun", r"kya karu", r"what now", r"what next", r"status")
FRAUD_SIGNALS = ("kat", "gaye", "rupaye", "rs", "paise", "upi", "otp", "fraud", "scam", "link", "call", "debit",
                 "bank", "money", "paid", "transfer", "account", "kyc", "police", "loan", "job", "thagi", "dhokha")

TEXT = {
    "hello": {"hi": "Namaste 🙏 Main Thagi Report hoon. Boliye ya likhiye:\n1️⃣ Abhi koi call ya message aaya hai, check karna hai\n2️⃣ Paise chale gaye, complaint karni hai\nYa seedha boliye kya hua.",
              "en": "Hello 🙏 This is Thagi Report. Speak or type:\n1️⃣ A call or message just came, I want to check it\n2️⃣ Money has gone, I want to complain\nOr just tell me what happened."},
    "safety": {"hi": "🔒 Hum kabhi paise, OTP ya PIN nahi maangte. Jo 'paise wapas dilane' ke liye fees maange, woh bhi thag hai.",
               "en": "🔒 We never ask for money, an OTP or a PIN. Anyone who charges a fee to 'recover' your money is also a fraudster."},
    "no_detail": {"hi": "Samajh gaya, aap pareshan hain. Ghabraiye mat, main ek-ek karke poochhta hoon. Jo yaad nahi, uske liye 'nahi pata' boliye.",
                  "en": "I understand, this is upsetting. Don't worry, I will ask one thing at a time. If you don't remember something, say 'don't know'."},
    "readback": {"hi": "Ek baar sun lijiye: {line}\nSahi hai? 'Haan' boliye, ya jo galat hai woh boliye.",
                 "en": "Please listen once: {line}\nIs this right? Say 'yes', or tell me what is wrong."},
    "copilot_hint": {"hi": "📞 1930 par call karte waqt 'call shuru' boliye. Main ek-ek line bataunga, aap padhte jaiye.",
                     "en": "📞 When you call 1930, say 'start call'. I will give you one line at a time to read out."},
    "btn_copilot": {"hi": "📞 Call shuru", "en": "📞 Start call"},
    "btn_next_steps": {"hi": "Ab kya", "en": "What now"},
    "btn_new": {"hi": "🆕 Nayi complaint", "en": "🆕 New complaint"},
    "copilot_start": {"hi": "Theek hai. 1930 milaiye. Jab woh baat karne ko kahein, yeh line padhiye. Har line ke baad 'agla' boliye.",
                      "en": "Okay. Dial 1930. When they ask you to speak, read this line. After each line, say 'next'."},
    "copilot_line": {"hi": "➡️ ({i}/{n}) {line}", "en": "➡️ ({i}/{n}) {line}"},
    "btn_next": {"hi": "Agla", "en": "Next"},
    "btn_repeat": {"hi": "Dobara", "en": "Repeat"},
    "btn_stop": {"hi": "Ruko", "en": "Stop"},
    "copilot_end": {"hi": "Bas, itna hi. Ab woh aapko acknowledgement number denge. Woh number bol dijiye, hum save kar lenge.",
                    "en": "That's all. They will now give you an acknowledgement number. Say it here and we will save it."},
    "copilot_stopped": {"hi": "Theek hai, ruk gaye. Dobara shuru karne ke liye 'call shuru' boliye.",
                        "en": "Okay, stopped. Say 'start call' to begin again."},
    "ack_saved": {"hi": "✅ Acknowledgement number {ack} save kar liya. Ise sambhal kar rakhiye, bank aur police yahi maangenge.",
                  "en": "✅ Saved acknowledgement number {ack}. Keep it safe; the bank and police will ask for it."},
    "ack_unclear": {"hi": "Number samajh nahi aaya. Ank ek-ek karke boliye, ya 'nahi mila' boliye.",
                    "en": "I didn't get the number. Say the digits one by one, or say 'didn't get it'."},
    "number_warn": {"hi": "⚠️ Dhyan dijiye: pichhle 30 din mein kuch aur logon ne bhi is number ({masked}) ki shikayat ki hai. Yeh pakka nahi hai, aur thag kabhi-kabhi kisi aur ka number nakli (spoof) bhi dikhate hain. Isliye woh kya maang raha hai, us par dhyan dijiye.",
                    "en": "⚠️ Please note: in the last 30 days a few other people have also reported this number ({masked}). This is not verified, and fraudsters sometimes fake (spoof) someone else's number. So go by what they are asking for."},
    "offer_chakshu": {"hi": "Is number ko sarkar ke Chakshu portal par report karna chahenge? Hum saara text taiyaar kar denge. 'Report karein' boliye.",
                      "en": "Would you like to report this number on the government's Chakshu portal? We will prepare all the text. Say 'report it'."},
    "btn_chakshu": {"hi": "📣 Number report karein", "en": "📣 Report the number"},
    "chakshu": {"hi": "📣 Chakshu (Sanchar Saathi) par yeh bhariye. Report aap apne naam se karenge: wahan apna mobile number OTP se verify hota hai aur ek declaration tick karna hota hai.\n\nMedium: {medium}\nCategory: {category} (sabse milta-julta chuniye)\nNumber: {number}\nKab aaya: {when}\nKya hua: {desc}\n\n🔗 https://sancharsaathi.gov.in/sfc/\nChakshu un call/message ke liye hai jinme paise nahi gaye (30 din ke andar). Paise gaye hain to 1930 par call kijiye.",
                "en": "📣 Fill this in on Chakshu (Sanchar Saathi). You report it in your own name: the site verifies your mobile number with an OTP and asks you to tick a declaration.\n\nMedium: {medium}\nCategory: {category} (pick the closest)\nNumber: {number}\nWhen: {when}\nWhat happened: {desc}\n\n🔗 https://sancharsaathi.gov.in/sfc/\nChakshu is for calls or messages where no money was lost (within 30 days). If money has gone, call 1930."},
    "chakshu_thanks": {"hi": "Shukriya 🙏 Jab kai log alag-alag report karte hain, tab agle insaan ko chetavani mil sakti hai. Hum khud kisi number ko 'fraud' nahi kehte; jaanch sarkar karti hai.",
                       "en": "Thank you 🙏 When several people report independently, the next person can be warned. We never call a number 'fraud' ourselves; the government checks it."},
    "appeal_paused": {"hi": "Samajh gaye. Aap isi number se likh rahe hain, isliye is number par hamari chetavani jaanch tak rok di gayi hai. Sarkari list ke liye apne telecom operator ya Sanchar Saathi se sampark kijiye.",
                      "en": "Understood. You are writing from this same number, so our warning on it is paused until it is reviewed. For government lists, contact your telecom operator or Sanchar Saathi."},
    "appeal_need_own": {"hi": "Number ke maalik ki pehchaan ke liye, kripya usi number se is chat par likhiye jiske baare mein shikayat hai. Tab hum us par chetavani rok denge.",
                        "en": "To confirm you own the number, please message this chat from that same number. Then we will pause the warning on it."},
    "btn_check": {"hi": "1️⃣ Check karna hai", "en": "1️⃣ Check a call"},
    "btn_report": {"hi": "2️⃣ Complaint karni hai", "en": "2️⃣ Make a complaint"},
    "ask_check": {"hi": "Boliye kya ho raha hai: kaun call kar raha hai, woh kya keh raha hai aur kya maang raha hai?",
                  "en": "Tell me what is happening: who is calling, what they are saying and what they are asking for?"},
    "ask_story": {"hi": "Shuru se boliye kya hua: kab, kitne paise, kis bank se, aur fraudster ne kya kaha. Ghabraiye mat, hum saath hain.",
                  "en": "Tell me what happened from the start: when, how much, from which bank, and what the fraudster said. Don't worry, we are with you."},
    "after_check": {"hi": "Paise chale gaye hain? '2' ya 'complaint' boliye, hum abhi complaint bana denge. Kuch aur check karna ho to woh boliye.",
                    "en": "Has money already gone? Say '2' or 'complaint' and we will make it now. To check something else, just tell me."},
    "handoff": {"hi": "Paise chale gaye hain, to chaliye abhi complaint banate hain. Aapki baat se shuru kar rahe hain.",
                "en": "Money has gone, so let's make the complaint now. Starting from what you told me."},
    "confirm": {"hi": "Kya yeh sahi hai? 'Haan' boliye, ya jo galat hai woh boliye.", "en": "Is this right? Say 'yes', or tell me what is wrong."},
    "btn_yes": {"hi": "Haan, sahi hai", "en": "Yes, correct"},
    "btn_dont_know": {"hi": "Nahi pata", "en": "Don't know"},
    "btn_no_sms": {"hi": "SMS nahi hai", "en": "No SMS"},
    "ask_sms": {"hi": "Ab bank ke haal ke SMS is chat mein forward kijiye (ek saath kai bhi chalenge), ya ek SMS padh kar boliye. {amt} wala SMS hum khud dhoondh lenge.",
                "en": "Now forward your recent bank SMS to this chat (several at once is fine), or read one out. We will find the one for {amt} ourselves."},
    "sms_added": {"hi": "Jud gaya ✅", "en": "Added ✅"},
    "sms_rejected": {"hi": "Theek hai, nahi joda. Sahi SMS bhejiye, ya 'SMS nahi hai' boliye.",
                     "en": "Okay, not added. Send the right SMS, or say 'no SMS'."},
    "sms_skip": {"hi": "Koi baat nahi, UTR baad mein bhi jod sakte hain.", "en": "No problem, the UTR can be added later."},
    "ready": {"hi": "✅ Complaint taiyaar hai: {cid}\nKul {total} rupaye, {n} payment.",
              "en": "✅ Your complaint is ready: {cid}\nTotal ₹{total}, {n} payment(s)."},
    "call_now": {"hi": "📞 Abhi 1930 par call kijiye aur yeh padhiye:\n\n{script}",
                 "en": "📞 Call 1930 now and read this out:\n\n{script}"},
    "portal": {"hi": "🌐 cybercrime.gov.in par complaint ke liye yeh text copy kijiye:\n\n{desc}",
               "en": "🌐 For the complaint on cybercrime.gov.in, copy this text:\n\n{desc}"},
    "email": {"hi": "🏦 Bank ko yeh email bhejiye ({to}):\nSubject: {subject}\n\n{body}",
              "en": "🏦 Send this email to your bank ({to}):\nSubject: {subject}\n\n{body}"},
    "steps": {"hi": "Ab yeh kijiye:\n{items}\n\nBaad mein 'ab kya' likhiye, hum yaad dila denge. Nayi complaint ke liye 'nayi' likhiye.",
              "en": "Now do this:\n{items}\n\nLater, type 'what now' and we will remind you. For a new complaint, type 'new'."},
    "return": {"hi": "Aapki complaint {cid} ke liye agla kadam:\n{items}{ack}",
               "en": "Next steps for your complaint {cid}:\n{items}{ack}"},
    "done_help": {"hi": "Aapki complaint {cid} taiyaar hai. 'Ab kya' likhiye agle kadam ke liye, '1' kuch check karne ke liye, ya 'nayi' nayi complaint ke liye.",
                  "en": "Your complaint {cid} is ready. Type 'what now' for next steps, '1' to check something, or 'new' for a new complaint."},
    "welcome_back": {"hi": "Namaste, phir se 🙏 Aapki pichhli complaint {cid} save hai.\n\nKya karna hai?",
                     "en": "Welcome back 🙏 Your last complaint {cid} is saved.\n\nWhat would you like to do?"},
}


def _t(key: str, lang: str, **kw) -> str:
    return pick(TEXT[key], lang).format(**kw)


for _lang, _table in STRINGS.items():                       # Bengali, Marathi, Tamil, Kannada (app/i18n.py)
    for _key, _text in _table.items():
        if _key.startswith("C.") and _key[2:] in TEXT:
            TEXT[_key[2:]][_lang] = _text


def _lang_of(text: str, fallback: str = "hi") -> str:
    if not text.strip():
        return fallback
    score = nz.hindi_score(text)
    return "hi" if score >= 0.06 else ("en" if re.search(r"[a-zA-Z]{3,}", text) else fallback)


def _amount_label(case: Case) -> str:
    pending = next((x for x in case.transactions if x.amount and not x.utr), None)
    if not pending:
        return ""
    if case.language in PHRASE:
        return PHRASE[case.language]["amt"].format(a=rupees(pending.amount))
    return f"{rupees(pending.amount)} rupaye" if case.language == "hi" else f"₹{rupees(pending.amount)}"


def _has_detail(text: str) -> bool:
    """More than a plain yes/no: a number (also 'bees hazaar', 'बाईस'), a payment named by place, a removal, a bank."""
    clean = nz.normalise(text)
    return (bool(re.search(r"\d|@", clean)) or bool(nz.find_banks(text))
            or bool(re.search(r"\b(pehl[aei]|pahl[aei]|dusr[aei]|doosr[aei]|teesr[aei]|first|second|third|last|aakhr[iy]|"
                              r"hua hi nahi|nahi hua|nahi hui|nahi hue|ek hi|sirf ek|alag|ek aur|aur ek)\b", clean.lower())))


STEPS_HI = [
    "Abhi 1930 par call kijiye aur upar wala script padhiye. Acknowledgement number likh lijiye.",
    "Bank customer care ko call karke debit card, UPI aur net banking band karwaiye.",
    "Kisi surakshit phone se UPI PIN aur net banking password badaliye.",
    "SMS, call log, chat aur payment ke screenshot le lijiye. Kuch bhi delete mat kijiye.",
    "24 ghante ke andar cybercrime.gov.in par upar wale text se complaint kijiye.",
    "3 kaam ke din ke andar bank ko likhit mein (upar wala email) zaroor bhejiye.",
    "Jo paise wapas dilane ke naam par fees maange, woh bhi thag hai.",
]


def _steps(pack: dict, lang: str, case: Optional[Case] = None) -> list[str]:
    if lang in STEPS:
        return list(STEPS[lang])
    if lang != "hi":
        return pack.get("checklist", [])
    steps = list(STEPS_HI)
    if case:
        steps[1] = _bank_call_line(case, "hi")
    return steps


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. {x}" for i, x in enumerate(items, 1))


CHAKSHU_CATEGORY = {
    "digital_arrest": "Impersonation of police / government officer", "otp_pin": "KYC / bank impersonation",
    "kyc_block": "KYC / bank impersonation", "remote_app": "Fake customer care / screen-sharing app",
    "receive_money": "Refund / QR code fraud", "courier": "Courier / parcel fraud", "job_task": "Job / task offer",
    "investment": "Investment / trading fraud", "electricity": "Electricity bill / KYC update", "lottery": "Lottery / prize",
    "loan_extortion": "Loan app harassment", "relative_emergency": "Impersonation of a relative",
}


def _mask(number: str) -> str:
    return number if "@" in number else "XXXXXX" + re.sub(r"\D", "", number)[-4:]


def readback_line(case: Case) -> str:
    """The numbers that go into the complaint, said back in a way that is easy to hear."""
    if case.language in PHRASE:
        return _readback_regional(case, PHRASE[case.language])
    hi = case.language == "hi"
    bits = []
    for x in [x for x in case.transactions if x.amount]:
        b = f"{rupees(x.amount)} rupaye" if hi else f"₹{rupees(x.amount)}"
        if x.time:
            b += f", {fmt_time(x.time)}"
        if x.utr:
            b += (f", UTR ke aakhri 4 ank {' '.join(x.utr[-4:])}" if hi else f", UTR ending {' '.join(x.utr[-4:])}")
        bits.append(b)
    if not bits:
        bits.append("rakam nahi pata" if hi else "amount not known")
    if case.victim_bank:
        bits.append(f"{case.victim_bank} account" if hi else f"{case.victim_bank} account")
    f = case.fraudster
    if f.phones:
        bits.append((f"fraudster ka number {f.phones[0]}" if hi else f"fraudster number {f.phones[0]}"))
    if f.upi_ids:
        bits.append((f"fraudster ka UPI {f.upi_ids[0]}" if hi else f"fraudster UPI {f.upi_ids[0]}"))
    return "; ".join(bits) + "."


def _readback_regional(case: Case, p: dict) -> str:
    bits = []
    for x in [x for x in case.transactions if x.amount]:
        b = p["amt"].format(a=rupees(x.amount))
        if x.time:
            b += f", {local_time(x.time, case.language)}"
        if x.utr:
            b += ", " + p["utr_end"].format(d=" ".join(x.utr[-4:]))
        bits.append(b)
    if not bits:
        bits.append(p["no_amount"])
    if case.victim_bank:
        bits.append(p["account"].format(bank=case.victim_bank))
    f = case.fraudster
    if f.phones:
        bits.append(p["f_phone"].format(x=f.phones[0]).rstrip("।."))
    if f.upi_ids:
        bits.append(p["f_upi"].format(x=f.upi_ids[0]).rstrip("।."))
    return "; ".join(bits) + p.get("end", ".")


class Chat:
    def __init__(self, chat_id: str, forwarded: bool = False):
        self.chat_id = chat_id
        self.forwarded = forwarded
        st = db.load_chat(chat_id) or {}
        self.stage: str = st.get("stage", "new")
        self.lang: str = st.get("lang", "hi")
        self.case: Optional[Case] = Case(**st["case"]) if st.get("case") else None
        self.field: Optional[str] = st.get("field")
        self.misses: int = st.get("misses", 0)
        self.pending: list[dict] = st.get("pending", [])
        self.complaint_id: Optional[str] = st.get("complaint_id")
        self.last_read: str = st.get("last_read", "")          # what the person last said 'haan' to
        self.line: int = st.get("line", 0)                     # 1930 co-pilot: which script line is next
        self.ack: Optional[str] = st.get("ack")                # 1930 acknowledgement number, once they have it
        self.out: List[Msg] = []
        self.trace: List[str] = []

    # ---- plumbing ------------------------------------------------------------
    def say(self, text: str, **kw) -> None:
        self.out.append(Msg(text=text, **kw))

    def note(self, line: str) -> None:
        self.trace.append(line)

    def note_case(self, prefix: str) -> None:
        c = self.case
        txns = [x for x in c.transactions if x.amount]
        amounts = ", ".join(f"₹{rupees(x.amount)}" + (f" at {fmt_time(x.time)}" if x.time else "") for x in txns) or "no amount yet"
        who = ", ".join(c.fraudster.phones + c.fraudster.upi_ids) or "not known"
        self.note(f"{prefix}: {amounts}; bank {c.victim_bank or 'not said'}; fraud type {c.fraud_type.replace('_', ' ')}; "
                  f"fraudster {who}.")

    def save(self) -> ChatReply:
        db.save_chat(self.chat_id, {
            "stage": self.stage, "lang": self.lang, "case": self.case.model_dump() if self.case else None,
            "field": self.field, "misses": self.misses, "pending": self.pending, "complaint_id": self.complaint_id,
            "last_read": self.last_read, "line": self.line, "ack": self.ack,
        })
        return ChatReply(messages=self.out, stage=self.stage, lang=self.lang, trace=self.trace, case=self.case,
                         complaint_id=self.complaint_id)

    def menu(self) -> None:
        self.stage = "menu"
        self.say(_t("hello", self.lang) + "\n\n" + _t("safety", self.lang) + "\n\n" + LANGUAGE_LINE,
                 buttons=[_t("btn_check", self.lang), _t("btn_report", self.lang)])

    def switch_language(self, code: str) -> None:
        """'বাংলা', 'tamil', 'मराठी'...: carry on in that language, from where they were."""
        self.lang = code
        self.note(f"Language switched to {code}.")
        if self.case:
            self.case.language = code
        self.say(f"✅ {NAMES[code]}")
        if self.case and self.stage in ("confirm", "readback"):
            self.say(summary(self.case))
            self.say(_t("confirm", self.lang), buttons=[_t("btn_yes", self.lang)])
        elif self.case and self.stage in ("answer", "sms"):
            self.proceed()
        elif self.stage == "story":
            self.say(_t("ask_story", self.lang))
        else:
            self.menu()

    # ---- entry ---------------------------------------------------------------
    def handle(self, text: str) -> ChatReply:
        text = (text or "").strip()
        self.raw = text                          # their own words, kept as written for the complaint
        code = switch_to(text)
        if code:
            self.switch_language(code)
            return self.save()
        spoken = nz.detect_language(text) if text else None
        if spoken == "hi" and self.lang == "mr":
            spoken = "mr"                        # short Devanagari ('होय', '25,000') reads like Hindi: a Marathi chat stays Marathi
        if spoken in ("bn", "mr", "ta", "kn") or (spoken == "hi" and nz.DEVANAGARI.search(text)):
            self.lang = spoken                   # they wrote in Bengali, Marathi, Tamil, Kannada or Hindi script
            if self.case:
                self.case.language = spoken
        if nz.DEVANAGARI.search(text) or spoken in ("bn", "ta", "kn"):   # read every script the same way
            text = re.sub(r"\s+", " ", nz.romanise_devanagari(nz.romanise_regional(text))).strip()
        low = nz.normalise(text).lower()
        if spoken not in ("bn", "mr", "ta", "kn") and self.lang in ("hi", "en") \
                and self.stage in ("new", "menu", "after_check", "done") and len(re.findall(r"[a-zA-Z]{2,}", text)) >= 5:
            self.lang = _lang_of(text, self.lang)   # a regional-language chat stays in its language

        if text and nz.detect_language(text) == "other":              # Tamil, Bengali...: say so kindly, keep their place
            self.note("An Indian script we do not cover yet (e.g. Telugu): listed the languages we do, place kept.")
            self.say(t("other_language", self.lang))
            return self.save()

        if not text or self.stage == "new" or GREET.fullmatch(low.strip(" !.🙏")):
            if self.stage == "done" and self.complaint_id and text:
                self.say(_t("welcome_back", self.lang, cid=self.complaint_id),
                         buttons=[_t("btn_new", self.lang), _t("btn_next_steps", self.lang), _t("btn_check", self.lang)])
            elif self.stage == "new" and len(text.split()) > 3:    # they opened with the whole story
                self.stage = "menu"
                self.route(text)
            else:
                self.menu()
            return self.save()

        if NEW_CASE.search(low) and self.stage not in ("story", "copilot", "ack"):
            self.case, self.complaint_id, self.pending, self.field, self.misses = None, None, [], None, 0
            self.last_read, self.line, self.ack = "", 0, None
            self.stage = "story"
            self.say(_t("ask_story", self.lang))
            return self.save()

        handler = {
            "menu": self.route, "after_check": self.route, "check": self.do_check, "story": self.do_story,
            "confirm": self.do_confirm, "answer": self.do_answer, "sms": self.do_sms, "sms_confirm": self.do_sms_confirm,
            "utr_digits": self.do_utr_digits, "readback": self.do_readback, "done": self.do_done,
            "copilot": self.do_copilot, "ack": self.do_ack,
        }.get(self.stage, self.route)
        handler(text)
        return self.save()

    # ---- 1. menu and the scam check -----------------------------------------
    def route(self, text: str) -> None:
        low = nz.normalise(text).lower()
        short = len(text.split()) <= 4
        if self.pending and "report" in self.pending[0] and CHAKSHU.search(low):
            return self.do_chakshu()
        if APPEAL.search(low) and re.search(r"\d{10}", re.sub(r"[\s-]", "", text)):
            return self.do_appeal(text)
        if money_gone(text):
            self.say(_t("handoff", self.lang))
            self.stage = "story"
            self.do_story(text)
        elif short and WANT_REPORT.search(low):
            self.stage = "story"
            self.say(_t("ask_story", self.lang))
        elif short and WANT_CHECK.search(low):
            self.stage = "check"
            self.say(_t("ask_check", self.lang))
        elif not short:
            self.do_check(text)
        else:
            self.menu()

    def do_check(self, text: str) -> None:
        if len(text.split()) <= 2 and WANT_REPORT.search(nz.normalise(text).lower()):
            return self.route(text)
        v = check(text, self.lang)
        self.note(f"Scam check: {v.level}. Signs found: {', '.join(v.patterns) or 'none of the 12 known patterns'}.")
        self.say(v.reply, kind="alert", level=v.level)
        if v.money_gone:
            self.say(_t("handoff", self.lang))
            self.stage = "story"
            self.do_story(text)
            return
        seen = extract(text)
        numbers = seen.fraudster.phones + seen.fraudster.upi_ids
        number = next((n for n in numbers if nr.clean_number(n)), None)
        buttons = [_t("btn_report", self.lang)]
        if number:
            sig = nr.signal(number)
            self.note(f"Number {_mask(number)}: {sig.counted} independent report(s) over {sig.days} day(s) "
                      + ("→ neutral warning shown." if sig.warn else "→ no warning (needs 3 people on 2+ days, with proof)."))
            if sig.warn:
                self.say(_t("number_warn", self.lang, masked=_mask(number)), kind="alert", level="suspicious")
            if v.level in ("scam", "suspicious"):
                looks_forwarded = self.forwarded or bool(seen.fraudster.urls) or bool(re.search(r"dear customer|dear user|click|call now|call kare", text.lower()))
                self.pending = [{"report": {"number": nr.clean_number(number), "pattern": (v.patterns or [""])[0],
                                            "channel": "sms" if self.forwarded else (seen.channel or "call"), "proof": "message" if looks_forwarded else "typed",
                                            "desc": scrub(text)[:280]}}]
                self.say(_t("offer_chakshu", self.lang))
                buttons = [_t("btn_chakshu", self.lang), _t("btn_report", self.lang)]
        self.stage = "after_check"
        self.say(_t("after_check", self.lang) + "\n\n" + _t("safety", self.lang), buttons=buttons)

    def do_chakshu(self) -> None:
        rep = self.pending[0]["report"]
        self.pending = []
        result = nr.record(rep["number"], self.chat_id, rep["proof"], rep["pattern"])
        self.note(f"Report stored as a salted hash; proof '{rep['proof']}' → "
                  + ("counts towards a warning." if result == "counted" else "kept, but does not count towards a warning."))
        when = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d-%m-%Y %H:%M")
        medium = {"sms": "SMS", "whatsapp": "WhatsApp"}.get(rep["channel"], "Call")
        self.say(_t("chakshu", self.lang, medium=medium, category=CHAKSHU_CATEGORY.get(rep["pattern"], "Any other suspected fraud"),
                    number=rep["number"], when=when, desc=rep["desc"]), kind="pack")
        self.say(_t("chakshu_thanks", self.lang), buttons=[_t("btn_report", self.lang)])

    def do_appeal(self, text: str) -> None:
        seen = extract(text)
        number = next(iter(seen.fraudster.phones), None)
        own = self.chat_id[2:] if self.chat_id.startswith("wa") else ""
        if number and nr.owner_appeal(number, own):
            self.say(_t("appeal_paused", self.lang))
        else:
            self.say(_t("appeal_need_own", self.lang))

    # ---- 2. the complaint ------------------------------------------------------
    def do_story(self, text: str) -> None:
        if find_secrets(text):
            self.note("An OTP / PIN / card number was in the message: removed before anything was saved.")
            self.say(t("sensitive", self.lang), kind="alert", level="scam")
            text = scrub(text)
        low = nz.normalise(text).lower()
        signals = any(s in low for s in FRAUD_SIGNALS) or any(ch.isdigit() for ch in text)
        if nz.word_count(text) < 3 and not signals and self.misses < 1:
            self.misses += 1                                  # one or two stray words: ask once more
            self.say(t("unclear", self.lang))
            return
        self.misses = 0
        case = extract(text, self.case)
        case.language = self.lang
        raw = getattr(self, "raw", text)
        if raw != text and text in case.narrative:          # Bengali, Tamil...: the complaint keeps their own words
            case.narrative = case.narrative.replace(text, raw)
        case.narrative = scrub(case.narrative)
        self.case = case
        has_info = (any(x.amount for x in case.transactions) or case.victim_bank or case.fraudster.phones
                    or case.fraudster.upi_ids or case.fraud_type != "other")
        if not has_info:                                      # a rant or "paise kat gaye bas": ask one thing at a time
            self.note("No details in the story yet: asking one thing at a time instead of 'please repeat'.")
            case.confirmed = True
            self.say(_t("no_detail", self.lang))
            return self.proceed()
        self.note_case("Read from the story (own rules, no AI)")
        self.stage = "confirm"
        self.say(summary(case))
        self.say(_t("confirm", self.lang), buttons=[_t("btn_yes", self.lang)])

    def do_confirm(self, text: str) -> None:
        said = intent(text)
        if said == "yes" and not _has_detail(text):
            self.case.pending_fix = None
            self.case.confirmed = True
            self.last_read = readback_line(self.case)
            return self.proceed()
        if said == "no" and not _has_detail(text):
            self.say(t("not_understood_fix", self.lang))
            return
        case, changed = apply_correction(self.case, text)
        if changed:
            self.case = case
            self.note_case("Correction understood")
            self.say(t("fixed", self.lang) + " " + summary(case))
            self.say(_t("confirm", self.lang), buttons=[_t("btn_yes", self.lang)])
            return
        if case.pending_fix:
            return self.ask_which(case)
        reason, values = explain_no_change(self.case, text)
        self.say(t(reason, self.lang, **values))

    def ask_which(self, case: Case) -> None:
        """A number or time that could belong to more than one payment: ask, never guess or add it up."""
        self.case = case
        self.note(f"Not sure which payment this belongs to ({case.pending_fix}): asking.")
        question, buttons = which_payment(case)
        self.say(question, buttons=buttons)

    def proceed(self) -> None:
        q = next_question(self.case)
        self.misses = 0
        if q is None:
            line = readback_line(self.case)
            if line == self.last_read:                        # nothing new since they said 'haan'
                self.note("Nothing missing and nothing new since the last 'haan': making the pack.")
                return self.finish()
            self.note("Nothing missing: reading the numbers back once before making the pack.")
            self.stage = "readback"
            self.say(_t("readback", self.lang, line=line), buttons=[_t("btn_yes", self.lang)])
            return
        names = {"amount": "amount", "time": "time", "bank": "bank", "fraudster": "fraudster's number", "utr": "UTR"}
        self.note(f"Still missing: {', '.join(names.get(f, f) for f in missing_fields(self.case))} → asking for the "
                  f"{names.get(q.field, q.field)} next.")
        if q.field == "utr":
            self.stage = "sms"
            self.say(_t("ask_sms", self.lang, amt=_amount_label(self.case)), buttons=[_t("btn_no_sms", self.lang)])
            return
        self.stage, self.field = "answer", q.field
        self.say(q.text, buttons=[_t("btn_dont_know", self.lang)])

    def do_answer(self, text: str) -> None:
        case, error = apply_answer(self.case, self.field, text)
        if error == "which_payment":
            return self.ask_which(case)
        if error == "corrected":
            self.case = case
            self.note_case("Correction understood in the middle of a question")
            self.say(t("fixed", self.lang) + " " + summary(case))
            return self.proceed()
        if error and error != "sms_how":
            self.misses += 1
            if self.misses >= 2:                         # two misses: move on, never trap the person
                self.note(f"Not understood twice: skipped the {self.field}, never stuck.")
                case.skipped_fields.append(self.field)
                self.case = case
                self.say(t("skipped", self.lang))
                return self.proceed()
            self.note(f"Answer for the {self.field} not understood (try {self.misses} of 2).")
            self.say(t(error, self.lang))
            return
        self.case = case
        if self.field not in case.skipped_fields:
            self.note_case(f"Answer for the {self.field} understood")
        if self.field in case.skipped_fields:
            self.say(t("skipped", self.lang))
        self.proceed()

    # ---- the bank SMS ---------------------------------------------------------
    def do_sms(self, text: str) -> None:
        low = text.lower()
        if (is_decline(text) or re.search(r"sms nahi|no sms|nahi hai|don'?t have", low)) and not re.search(r"\d{4,}", text):
            self.case.skipped_fields.append("utr")
            self.say(_t("sms_skip", self.lang))
            return self.proceed()
        result = match_messages(self.case, [SmsItem(body=b) for b in split_messages(text)])
        if not result.matches and not result.extras and not re.search(r"debited|ref no|utr|a/c|upi ref", low):
            spoken = match_spoken(self.case, text)          # they read the SMS out instead of forwarding it
            if spoken.matches and spoken.matches[0].needs_utr:
                c = spoken.matches[0]
                self.pending = [{"sms": c.sms, "txn_index": c.txn_index}]
                self.stage = "utr_digits"
                self.say(spoken.reply)
                return
            if spoken.matches:
                c = spoken.matches[0]
                self.pending = [{"sms": c.sms, "txn_index": c.txn_index, "utr": c.facts.utr}]
                self.stage = "sms_confirm"
                self.say(spoken.reply, buttons=[_t("btn_yes", self.lang)])
                return
            self.say(spoken.reply or describe(result, self.case))
            return
        reply = describe(result, self.case)
        ign = sum(result.ignored.values()) if result.ignored else 0
        self.note(f"Bank SMS: {len(split_messages(text))} received, {ign} skipped (OTP, money in, ads or other senders), "
                  f"{len(result.matches)} matched to a payment by amount and time.")
        if result.matches:
            self.pending = [{"sms": m.sms, "txn_index": m.txn_index} for m in result.matches]
        elif result.extras:
            self.pending = [{"sms": result.extras[0].sms, "txn_index": None}]
        else:
            self.say(reply)
            return
        skipped = sum(result.ignored.get(k, 0) for k in ("money_in", "not_bank_payment", "other_bank_or_unrelated"))
        if skipped:
            reply = (f"({skipped} SMS chhod diye: OTP, paise aane ke ya doosre.) " if self.lang == "hi"
                     else f"({skipped} SMS skipped: OTPs, money-in or unrelated.) ") + reply
        self.stage = "sms_confirm"
        self.say(reply, buttons=[_t("btn_yes", self.lang)])

    def do_sms_confirm(self, text: str) -> None:
        said = intent(text)
        if said == "yes" or re.search(r"yeh bhi|this too", text.lower()):
            self.case = apply_choices(self.case, [Choice(**p) for p in self.pending])
            self.pending = []
            self.note("UTR added from the bank's own SMS, only after the person said yes.")
            self.say(_t("sms_added", self.lang))
            return self.proceed()
        if said == "no":
            self.pending = []
            self.stage = "sms"
            self.say(_t("sms_rejected", self.lang))
            return
        self.stage = "sms"                                   # they sent another SMS instead of answering
        self.do_sms(text)

    def do_utr_digits(self, text: str) -> None:
        utr, reply = utr_from_speech(self.case, text)
        if not utr:
            self.say(reply)
            return
        self.pending[0]["utr"] = utr
        self.stage = "sms_confirm"
        self.say(reply, buttons=[_t("btn_yes", self.lang)])

    def do_readback(self, text: str) -> None:
        said = intent(text)
        if said == "yes" and not _has_detail(text):
            self.last_read = readback_line(self.case)
            return self.finish()
        if said == "no" and not _has_detail(text):
            self.say(t("not_understood_fix", self.lang))
            return
        case, changed = apply_correction(self.case, text)
        if changed:
            self.case = case
            self.say(t("fixed", self.lang))
            return self.proceed()
        if case.pending_fix:
            return self.ask_which(case)
        reason, values = explain_no_change(self.case, text)
        self.say(t(reason, self.lang, **values))

    # ---- the complaint pack ------------------------------------------------------
    def finish(self) -> None:
        c = self.case
        pack = build_pack(c)
        self.complaint_id = db.save(c.model_dump(), pack)
        for n in c.fraudster.phones + c.fraudster.upi_ids:
            nr.record(n, self.chat_id, "complaint", c.fraud_type)
        desk = pack["bank_email"].get("phone")
        self.note(f"Complaint {self.complaint_id} saved. Pack: 1930 script, portal text, bank email"
                  + (f" (bank fraud line {desk}, from the bank's own website)" if desk else "") + ", checklist.")
        txns = [x for x in c.transactions if x.amount]
        self.stage = "done"
        lang = self.lang
        self.say(_t("ready", lang, cid=self.complaint_id, total=rupees(sum(x.amount for x in txns)), n=len(txns)), kind="done")
        self.say(_t("call_now", lang, script=pack["call_script"]), kind="pack")
        self.say(_t("portal", lang, desc=pack["portal"]["description"]), kind="pack")
        be = pack["bank_email"]
        to = be.get("to") or ("customer care ya branch" if lang == "hi" else "customer care or branch")
        self.say(_t("email", lang, to=to, subject=be["subject"], body=be["body"]), kind="pack")
        self.say(_t("steps", lang, items=_numbered(_steps(pack, lang, c)[:5])) + "\n\n" + _t("copilot_hint", lang)
                 + "\n\n" + _t("safety", lang), buttons=[_t("btn_copilot", lang), _t("btn_next_steps", lang)])

    # ---- 1930 co-pilot: one line at a time while they are on the call --------------
    def script_lines(self) -> list[str]:
        item = db.get(self.complaint_id) or {}
        script = (item.get("pack") or {}).get("call_script") or build_pack(self.case).get("call_script", "")
        return [x.strip() for x in script.split("\n") if x.strip()]

    def say_line(self) -> None:
        lines = self.script_lines()
        self.note(f"1930 co-pilot: line {self.line + 1} of {len(lines)}, read aloud. Waiting for 'agla', 'dobara' or 'ruko'.")
        self.say(_t("copilot_line", self.lang, i=self.line + 1, n=len(lines), line=lines[self.line]), kind="speak",
                 buttons=[_t("btn_next", self.lang), _t("btn_repeat", self.lang), _t("btn_stop", self.lang)])

    def start_copilot(self) -> None:
        self.stage, self.line = "copilot", 0
        self.say(_t("copilot_start", self.lang))
        self.say_line()

    def do_copilot(self, text: str) -> None:
        low = nz.normalise(text).lower()
        if STOP.search(low):
            self.stage = "done"
            self.say(_t("copilot_stopped", self.lang), buttons=[_t("btn_copilot", self.lang)])
            return
        if REPEAT.search(low):
            return self.say_line()
        if re.search(r"\d{6,}", re.sub(r"[\s-]", "", text)):    # they already have the acknowledgement number
            self.stage = "ack"
            return self.do_ack(text)
        self.line += 1
        if self.line >= len(self.script_lines()):
            self.stage = "ack"
            self.say(_t("copilot_end", self.lang), kind="speak")
            return
        self.say_line()

    def do_ack(self, text: str) -> None:
        digits = re.sub(r"\D", "", nz.normalise(text))
        if len(digits) >= 6:
            self.ack = digits
            self.note("Acknowledgement number heard and saved with the complaint.")
            self.stage = "done"
            self.say(_t("ack_saved", self.lang, ack=digits), kind="done", buttons=[_t("btn_next_steps", self.lang)])
            return
        if is_decline(text) or re.search(r"nahi mila|nahi diya|didn'?t get|not given|baad mein|later", text.lower()):
            self.stage = "done"
            self.say(_t("done_help", self.lang, cid=self.complaint_id))
            return
        self.say(_t("ack_unclear", self.lang))

    def do_done(self, text: str) -> None:
        low = nz.normalise(text).lower()
        if COPILOT.search(low):
            return self.start_copilot()
        if NEXT_STEPS.search(low):
            item = db.get(self.complaint_id) or {}
            steps = _steps(item.get("pack") or {}, self.lang, self.case)
            ack = ""
            if self.ack:
                ack = (f"\n\n1930 acknowledgement number: {self.ack}")
            self.say(_t("return", self.lang, cid=self.complaint_id, items=_numbered(steps), ack=ack),
                     buttons=[_t("btn_copilot", self.lang)])
            return
        if (len(text.split()) <= 2 and WANT_CHECK.search(low)) or text.strip() in (TEXT["btn_check"]["hi"], TEXT["btn_check"]["en"]):
            self.stage = "check"
            self.say(_t("ask_check", self.lang))
            return
        if len(text.split()) > 4:
            self.route(text)
            return
        self.say(_t("done_help", self.lang, cid=self.complaint_id))


def handle(chat_id: str, text: str, forwarded: bool = False) -> ChatReply:
    return Chat(chat_id, forwarded).handle(text)


def reset(chat_id: str) -> None:
    db.delete_chat(chat_id)
