"""'Kya yeh thagi hai?' - a quick check while a suspicious call or message is still going on.

The person says what is happening, in their own words. We look for the tell-tale signs of the
scams Indians report most, and answer in one line: is it a scam, why, and what to do right now.
It is rule-based on purpose: every answer comes with the reason, so it can be trusted and checked.
If money has already gone, the same story moves straight into the complaint flow.
"""
from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel, Field

from . import normalize as nz
from .i18n import pick


def _rx(*words: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + "|".join(words) + r")(?![a-z])", re.I)


# signs that money has already gone (then it is time to report, not to check)
MONEY_GONE = _rx(r"kat gaye", r"kat gaya", r"kate", r"cut gaye", r"chale gaye", r"chala gaya", r"nikal gaye", r"nikal gaya",
                 r"debit ho gaye", r"debit ho gaya", r"debited", r"bhej diye", r"bhej diya", r"de diye", r"de diya",
                 r"transfer kar diye", r"transfer kar diya", r"transfer ho gaye", r"pay kar diya", r"pay kar diye",
                 r"paise gaye", r"paisa gaya", r"lost", r"was debited", r"have sent", r"i sent", r"i paid", r"got cheated",
                 r"thag liya", r"thagi ho gayi", r"fraud ho gaya", r"fraud ho gayi")
STILL_ON_CALL = _rx(r"abhi call", r"call chal", r"call pe hoon", r"line pe", r"video call", r"bol raha hai", r"bol rahi hai",
                    r"keh raha hai", r"keh rahi hai", r"maang raha", r"maang rahi", r"is asking", r"is saying", r"says",
                    r"kya karun", r"kya karu", r"bhejun", r"bheju", r"should i")


class Pattern(BaseModel):
    key: str
    weight: int                          # 3 = a scam by itself; 2 = strong sign; 1 = warning sign
    signs: List[re.Pattern]              # every group must match
    name: dict
    reason: dict
    cap: Optional[str] = None            # "suspicious": can be real too (a relative in trouble), so never say "scam" outright

    model_config = {"arbitrary_types_allowed": True}


PATTERNS: List[Pattern] = [
    Pattern(key="digital_arrest", weight=3,
            signs=[_rx(r"cbi", r"police", r"ed", r"enforcement", r"customs", r"narcotics", r"ncb", r"crime branch", r"cyber cell",
                       r"trai", r"rbi", r"court", r"judge", r"officer", r"inspector"),
                   _rx(r"arrest", r"giraftar", r"warrant", r"case", r"fir", r"jail", r"video call", r"skype", r"verify", r"verification",
                       r"safe account", r"safe custody", r"money laundering", r"aadhaar", r"aadhar", r"drugs", r"parcel")],
            name={"hi": "digital arrest thagi", "en": "a digital arrest scam"},
            reason={"hi": "Police, CBI ya koi bhi officer phone ya video call par arrest nahi karta, na 'verify' karne ke liye paise maangta hai. 'Digital arrest' jaisa kuch hota hi nahi.",
                    "en": "Police, CBI or any officer never arrests anyone on a phone or video call, or asks for money to 'verify' you. There is no such thing as a 'digital arrest'."}),
    Pattern(key="otp_pin", weight=3,
            signs=[_rx(r"otp", r"upi pin", r"pin", r"cvv", r"password", r"code")],
            name={"hi": "OTP / PIN thagi", "en": "an OTP / PIN scam"},
            reason={"hi": "Bank, UPI app ya sarkar kabhi OTP, PIN, CVV ya password nahi maangte. Jo maange, woh thag hai.",
                    "en": "Banks, UPI apps and the government never ask for an OTP, PIN, CVV or password. Whoever asks is a fraudster."}),
    Pattern(key="remote_app", weight=3,
            signs=[_rx(r"anydesk", r"any desk", r"teamviewer", r"team viewer", r"quicksupport", r"quick support", r"rustdesk",
                       r"airdroid", r"screen share", r"screen sharing", r"app download", r"apk", r"app install")],
            name={"hi": "phone control karne wali app ki thagi", "en": "a remote-access app scam"},
            reason={"hi": "Aisi app se woh aapka phone dekh aur chala sakte hain, aur OTP padh kar paise nikal lete hain.",
                    "en": "These apps let them see and control your phone, read your OTPs and take your money."}),
    Pattern(key="receive_money", weight=3,
            signs=[_rx(r"qr", r"scan", r"collect request", r"request bheja", r"pin daalo", r"pin dalo", r"enter pin", r"approve"),
                   _rx(r"paise milenge", r"paisa milega", r"refund", r"cashback", r"receive", r"aayenge", r"wapas", r"prize", r"inaam")],
            name={"hi": "paise milne ke naam par thagi", "en": "a 'receive money' scam"},
            reason={"hi": "Paise lene ke liye kabhi QR scan ya UPI PIN daalna nahi padta. PIN daalte hi paise jaate hain, aate nahi.",
                    "en": "You never need to scan a QR or enter your UPI PIN to receive money. Entering the PIN sends money out."}),
    Pattern(key="kyc_block", weight=2,
            signs=[_rx(r"kyc", r"pan", r"account block", r"account band", r"card block", r"band ho jayega", r"block ho jayega",
                       r"suspend", r"expire", r"update karo", r"update kijiye"),
                   _rx(r"link", r"click", r"sms", r"call", r"whatsapp", r"bank se", r"bank wala", r"bank wali", r"from bank")],
            name={"hi": "KYC / account band hone ki thagi", "en": "a fake KYC / account-block scam"},
            reason={"hi": "Bank kabhi link bhej kar ya call karke KYC update nahi karwata, na account turant band karne ki dhamki deta hai.",
                    "en": "Banks never update KYC through a link or a call, or threaten to block your account right away."}),
    Pattern(key="courier", weight=2,
            signs=[_rx(r"courier", r"parcel", r"fedex", r"dhl", r"package", r"shipment"),
                   _rx(r"drugs", r"illegal", r"customs", r"seized", r"pakda", r"police", r"fees", r"charge", r"aadhaar", r"aadhar")],
            name={"hi": "courier / parcel thagi", "en": "a fake courier / parcel scam"},
            reason={"hi": "'Aapke naam ka parcel pakda gaya' kehkar dara kar paise maangna jaani-maani thagi hai.",
                    "en": "'A parcel in your name was seized' followed by a demand for money is a well-known scam."}),
    Pattern(key="job_task", weight=3,
            signs=[_rx(r"job", r"naukri", r"task", r"part time", r"work from home", r"like", r"review", r"rating", r"youtube", r"telegram"),
                   _rx(r"pay", r"deposit", r"invest", r"recharge", r"fees", r"jama", r"bhejo", r"pehle paise", r"commission")],
            name={"hi": "job / task thagi", "en": "a job / task scam"},
            reason={"hi": "Asli naukri ya kaam ke liye pehle paise jama nahi karwaye jaate.",
                    "en": "A real job never asks you to pay first."}),
    Pattern(key="investment", weight=2,
            signs=[_rx(r"invest", r"trading", r"stock", r"share", r"ipo", r"crypto", r"bitcoin", r"forex", r"scheme"),
                   _rx(r"double", r"guaranteed", r"guarantee", r"pakka", r"daily profit", r"\d+ ?%", r"return", r"group", r"tips", r"app")],
            name={"hi": "investment / trading thagi", "en": "an investment / trading scam"},
            reason={"hi": "Pakka munafa ya paise double karne ka vaada thagi ki pehchaan hai.",
                    "en": "A promise of guaranteed profit or doubling your money is a sign of fraud."}),
    Pattern(key="electricity", weight=2,
            signs=[_rx(r"bijli", r"electricity", r"light", r"power", r"bill", r"connection"),
                   _rx(r"aaj raat", r"tonight", r"cut", r"kat jayega", r"kaat denge", r"disconnect", r"band")],
            name={"hi": "bijli bill thagi", "en": "a fake electricity bill scam"},
            reason={"hi": "Bijli vibhag kisi personal number se 'aaj raat connection kaat denge' wala message nahi bhejta.",
                    "en": "The electricity board does not send 'we will cut your power tonight' messages from a personal number."}),
    Pattern(key="lottery", weight=3,
            signs=[_rx(r"lottery", r"lucky draw", r"prize", r"inaam", r"jeet", r"won", r"kbc", r"gift"),
                   _rx(r"fees", r"tax", r"charge", r"processing", r"bhejo", r"pay", r"jama")],
            name={"hi": "inaam / lottery thagi", "en": "a lottery / prize scam"},
            reason={"hi": "Inaam paane ke liye fees ya tax pehle nahi bharna padta. Yeh thagi hai.",
                    "en": "You never pay a fee or tax first to get a prize. This is a scam."}),
    Pattern(key="loan_extortion", weight=3,
            signs=[_rx(r"loan", r"loan app", r"karz", r"karza", r"recovery agent", r"recovery wale"),
                   _rx(r"viral", r"photo", r"morph", r"contacts", r"dhamki", r"threat", r"blackmail", r"badnaam", r"gaali")],
            name={"hi": "loan app ki dhamki wali thagi", "en": "a loan-app extortion scam"},
            reason={"hi": "Photo viral karne ya contacts ko bhejne ki dhamki dekar paise maangna jurm hai. Aur paise mat bhejiye, yeh rukte nahi.",
                    "en": "Threatening to leak photos or message your contacts to get money is a crime. Do not pay more; it does not stop."}),
    Pattern(key="relative_emergency", weight=2, cap="suspicious",
            signs=[_rx(r"beta", r"beti", r"son", r"daughter", r"bhai", r"relative", r"rishtedar", r"dost", r"friend", r"uncle"),
                   _rx(r"accident", r"hospital", r"police station", r"pakda", r"arrest", r"emergency", r"turant paise", r"urgent")],
            name={"hi": "rishtedar ki emergency ke naam par thagi", "en": "a fake family-emergency scam"},
            reason={"hi": "Awaaz ki nakal karke rishtedar ki emergency batana aam thagi hai. Pehle us vyakti ko khud call karke poochhiye.",
                    "en": "Faking a relative's emergency, sometimes with a copied voice, is a common scam. Call that person yourself first."}),
]

PRESSURE = _rx(r"turant", r"abhi", r"jaldi", r"immediately", r"urgent", r"within", r"minute", r"kisi ko mat batana",
               r"don'?t tell", r"secret", r"dar", r"dhamki", r"threat")
LINK_ASK = _rx(r"link", r"click", r"apk", r"is number pe call", r"is number par call", r"call this number", r"download")
PAY_ASK = _rx(r"paise bhejo", r"paise bhejne", r"transfer karo", r"transfer karne", r"pay karo", r"payment karo", r"bhejna hai",
              r"bhejne ko", r"maang rahe", r"maang raha", r"maang rahi", r"send money", r"pay now", r"upi karo")


class Verdict(BaseModel):
    level: str                          # "scam" | "suspicious" | "unknown"
    title: str
    reasons: List[str] = Field(default_factory=list)
    action: str
    patterns: List[str] = Field(default_factory=list)
    money_gone: bool = False
    language: str = "hi"
    reply: str = ""


ACTIONS = {
    "scam": {"hi": "Abhi call kaatiye. Koi paise, OTP ya PIN mat dijiye. Ghar mein kisi ko bataiye.",
             "en": "Hang up now. Do not send money, an OTP or a PIN. Tell someone at home."},
    "suspicious": {"hi": "Ruk jaiye. Paise bhejne se pehle bank ya us vyakti ko khud official number par call karke poochhiye.",
                   "en": "Stop. Before paying, call the bank or that person yourself on an official number."},
    "unknown": {"hi": "Phir bhi kisi ko OTP ya PIN mat dijiye. Shak ho to call kaatiye aur us bank ya vyakti ko khud call kijiye.",
                "en": "Still, never share an OTP or PIN. If in doubt, hang up and call the bank or person yourself."},
}
TITLES = {
    "scam": {"hi": "🔴 Yeh thagi hai.", "en": "🔴 This is a scam."},
    "suspicious": {"hi": "🟠 Yeh thagi ho sakti hai.", "en": "🟠 This could be a scam."},
    "unknown": {"hi": "🟢 Koi jaana-pehchana thagi ka sign nahi mila.", "en": "🟢 No known scam signs found."},
}
GONE = {"hi": "Agar paise chale gaye hain, to abhi complaint banaiye. 1930 par turant call kijiye.",
        "en": "If money has already gone, make the complaint now and call 1930 right away."}


def money_gone(text: str) -> bool:
    low = nz.normalise(text).lower()
    return bool(MONEY_GONE.search(low)) and not re.search(r"\b(mat|na|nahi|not|don'?t)\s+(bhejo|bhejun|bheju|send|pay)", low)


def check(text: str, lang: Optional[str] = None) -> Verdict:
    low = nz.normalise(text).lower()
    if lang not in ("hi", "en"):
        lang = "hi" if nz.hindi_score(text) >= 0.06 else "en"

    found = [p for p in PATTERNS if all(s.search(low) for s in p.signs)]
    score = sum(p.weight for p in found)
    pressure = bool(PRESSURE.search(low))
    pay_ask = bool(PAY_ASK.search(low))
    score += pressure + pay_ask + bool(LINK_ASK.search(low))

    capped = found and all(p.cap == "suspicious" for p in found)
    if not capped and (any(p.weight >= 3 for p in found) or (found and score >= 3) or score >= 4):
        level = "scam"
    elif found or (pressure and pay_ask):
        level = "suspicious"
    else:
        level = "unknown"

    reasons = [pick(p.reason, lang) for p in sorted(found, key=lambda p: -p.weight)][:2]
    if level != "unknown" and pressure and len(reasons) < 2:
        reasons.append("Jaldi karne ka dabav ya 'kisi ko mat batana' kehna thagi ki nishani hai." if lang == "hi"
                       else "Pressure to act fast, or to keep it secret, is a sign of fraud.")
    if level == "suspicious" and not found and pay_ask:
        reasons.insert(0, "Anjaan vyakti paise bhejne ko keh raha hai." if lang == "hi" else "A stranger is asking you to send money.")

    gone = money_gone(text)
    v = Verdict(level=level, title=pick(TITLES[level], lang), reasons=reasons, action=pick(ACTIONS[level], lang),
                patterns=[p.key for p in found], money_gone=gone, language=lang)
    # money already gone: no point saying "hang up", go straight to what to do now
    v.reply = " ".join([v.title, *v.reasons] + ([pick(GONE, lang)] if gone else [v.action]))
    return v
