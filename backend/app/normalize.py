"""Text clean-up for spoken Hindi / English / Hinglish input.

Speech-to-text output is messy: "bees hazaar", "es bee eye", "abc at the rate ybl",
"49 999". These helpers turn it into something the extractor can read reliably.
"""
from __future__ import annotations

import difflib
import re
from typing import Optional

from .i18n import MARATHI_MAP, romanise_regional, script_language
from .vocab import BANKS, MULTIPLIERS, REMOTE_APPS, UNITS, UPI_APPS

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
OTHER_INDIC = re.compile(
    r"[ঀ-৿਀-੿઀-૿଀-୿஀-௿ఀ-౿ಀ-೿ഀ-ൿ]"
)
HINDI_MARKERS = {
    "hai", "tha", "thi", "mujhe", "mera", "meri", "mere", "maine", "kar", "karo", "kiya", "ke", "ki", "ka",
    "se", "pe", "par", "nahi", "gaye", "gaya", "aaya", "aayi", "bola", "boli", "kaha", "aur", "phir", "ko", "mein",
    "hum", "raha", "rahi", "kat", "bheje", "diya", "liya", "wala", "abhi", "kya", "ji", "baje",
}

# Common Devanagari words -> romanised, so the same rules work on Hindi script.
DEVANAGARI_MAP = {
    "रुपये": "rupaye", "रुपए": "rupaye", "रूपये": "rupaye", "हजार": "hazaar", "हज़ार": "hazaar", "लाख": "lakh",
    "सौ": "sau", "कट": "kat", "गए": "gaye", "गये": "gaye", "बजे": "baje", "बैंक": "bank", "कॉल": "call",
    "लिंक": "link", "नहीं": "nahi", "हाँ": "haan", "हां": "haan", "सही": "sahi", "गलत": "galat", "पुलिस": "police",
    "बिजली": "bijli", "बिल": "bill", "नौकरी": "naukri", "आया": "aaya", "मुझे": "mujhe", "मेरे": "mere", "से": "se",
    "पे": "pe", "पर": "par", "और": "aur", "फिर": "phir", "था": "tha", "है": "hai", "एक": "ek", "दो": "do",
    "तीन": "teen", "चार": "char", "पांच": "paanch", "पाँच": "paanch", "दस": "das", "बीस": "bees", "पचास": "pachaas",
    "एसबीआई": "sbi", "एचडीएफसी": "hdfc", "आईसीआईसीआई": "icici", "एक्सिस": "axis", "कोटक": "kotak", "केनरा": "canara",
    "पीएनबी": "pnb", "शाम": "shaam", "सुबह": "subah", "रात": "raat", "दोपहर": "dopahar", "कल": "kal", "आज": "aaj",
    "पैसे": "paise", "गया": "gaya", "निकल": "nikal", "खाते": "khate", "खाता": "khata", "फ्रॉड": "fraud", "ठगी": "thagi",
    "नाम": "naam", "के": "ke", "का": "ka", "की": "ki", "में": "mein", "भेजे": "bheje", "दिए": "diye", "हजार": "hazaar",
    "पता": "pata", "अगला": "agla", "अगली": "agli", "आगे": "aage", "दोबारा": "dobara", "रुको": "ruko", "बस": "bas",
    "दूसरा": "doosra", "पहला": "pehla", "वाला": "wala", "शिकायत": "shikayat", "कंप्लेंट": "complaint", "चेक": "check",
    "एसएमएस": "sms", "शुरू": "shuru", "मेरा": "mera", "नंबर": "number", "गई": "gayi", "गयी": "gayi", "हो": "ho",
    "ठीक": "theek", "जी": "ji", "नहीं पता": "nahi pata", "मालूम": "maloom", "याद": "yaad", "क्या": "kya", "अब": "ab",
    "करूं": "karun", "करूँ": "karun", "मदद": "madad", "नेक्स्ट": "next", "ओके": "ok", "हैलो": "hello", "नमस्ते": "namaste",
    "ओटीपी": "otp", "पिन": "pin", "केवाईसी": "kyc", "व्हाट्सएप": "whatsapp", "मैसेज": "message",
}
# Hindi numbers 1-99 in Devanagari -> their Hinglish word, so 'बाईस हज़ार' becomes 22000
DEVANAGARI_MAP.update({'एक': 'ek', 'दो': 'do', 'तीन': 'teen', 'चार': 'char', 'पांच': 'paanch', 'पाँच': 'paanch', 'छह': 'chhah', 'छः': 'chhah', 'छे': 'chhah', 'सात': 'saat', 'आठ': 'aath', 'नौ': 'nau', 'दस': 'das', 'ग्यारह': 'gyarah', 'बारह': 'barah', 'तेरह': 'terah', 'चौदह': 'chaudah', 'पंद्रह': 'pandrah', 'पन्द्रह': 'pandrah', 'सोलह': 'solah', 'सत्रह': 'satrah', 'अठारह': 'atharah', 'उन्नीस': 'unnis', 'बीस': 'bees', 'इक्कीस': 'ikkis', 'बाईस': 'baais', 'बाइस': 'baais', 'तेईस': 'teis', 'चौबीस': 'chaubis', 'पच्चीस': 'pachees', 'छब्बीस': 'chhabbis', 'सत्ताईस': 'sattais', 'अट्ठाईस': 'atthais', 'उनतीस': 'untis', 'तीस': 'tees', 'इकतीस': 'iktis', 'बत्तीस': 'battis', 'तैंतीस': 'taintis', 'चौंतीस': 'chautis', 'पैंतीस': 'paintis', 'छत्तीस': 'chhattis', 'सैंतीस': 'saintis', 'अड़तीस': 'adtis', 'उनतालीस': 'untalis', 'चालीस': 'chalis', 'इकतालीस': 'iktalis', 'बयालीस': 'bayalis', 'तैंतालीस': 'taintalis', 'चवालीस': 'chavalis', 'चौवालीस': 'chavalis', 'पैंतालीस': 'paintalis', 'छियालीस': 'chhiyalis', 'सैंतालीस': 'saintalis', 'अड़तालीस': 'adtalis', 'उनचास': 'unchas', 'पचास': 'pachas', 'इक्यावन': 'ikyavan', 'बावन': 'bavan', 'तिरपन': 'tirpan', 'चौवन': 'chauvan', 'पचपन': 'pachpan', 'छप्पन': 'chhappan', 'सत्तावन': 'sattavan', 'अट्ठावन': 'atthavan', 'उनसठ': 'unsath', 'साठ': 'saath', 'इकसठ': 'iksath', 'बासठ': 'basath', 'तिरसठ': 'tirsath', 'चौंसठ': 'chausath', 'पैंसठ': 'painsath', 'छियासठ': 'chhiyasath', 'सड़सठ': 'sadsath', 'अड़सठ': 'adsath', 'उनहत्तर': 'unhattar', 'सत्तर': 'sattar', 'इकहत्तर': 'ikhattar', 'बहत्तर': 'bahattar', 'तिहत्तर': 'tihattar', 'चौहत्तर': 'chauhattar', 'पचहत्तर': 'pachattar', 'छिहत्तर': 'chhihattar', 'सतहत्तर': 'satattar', 'अठहत्तर': 'athhattar', 'उनासी': 'unasi', 'उन्यासी': 'unasi', 'अस्सी': 'assi', 'इक्यासी': 'ikyasi', 'बयासी': 'bayasi', 'तिरासी': 'tirasi', 'चौरासी': 'chaurasi', 'पचासी': 'pachasi', 'छियासी': 'chhiyasi', 'सत्तासी': 'sattasi', 'अट्ठासी': 'atthasi', 'नवासी': 'navasi', 'नब्बे': 'nabbe', 'इक्यानवे': 'ikyanve', 'बानवे': 'banve', 'तिरानवे': 'tiranve', 'चौरानवे': 'chauranve', 'पचानवे': 'pachanve', 'छियानवे': 'chhiyanve', 'सत्तानवे': 'sattanve', 'अट्ठानवे': 'atthanve', 'निन्यानवे': 'ninyanve'})
DEVANAGARI_MAP.update(MARATHI_MAP)                     # Marathi shares the script
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def hindi_score(text: str) -> float:
    """Share of words that are clearly Hindi (romanised or Devanagari)."""
    if DEVANAGARI.search(text):
        return 1.0
    words = re.findall(r"[a-zA-Z]+", text.lower())
    return sum(1 for w in words if w in HINDI_MARKERS) / max(len(words), 1)


def detect_language(text: str) -> str:
    """'hi', 'en', 'bn', 'mr', 'ta', 'kn', or 'other' (an Indian script we do not cover yet, e.g. Telugu)."""
    regional = script_language(text)
    if regional:
        return regional
    if OTHER_INDIC.search(text) and not DEVANAGARI.search(text):
        return "other"
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if not words:
        return "hi"
    hits = sum(1 for w in words if w in HINDI_MARKERS)
    return "hi" if hits >= 2 or hits / max(len(words), 1) > 0.12 else "en"


def romanise_devanagari(text: str) -> str:
    text = text.translate(DEV_DIGITS)
    for dev, rom in sorted(DEVANAGARI_MAP.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(dev, f" {rom} ")
    return text


def _words_to_number(tokens: list[str]) -> Optional[int]:
    """'bees hazaar' -> 20000, 'ek lakh pachaas hazaar' -> 150000, '1.5 lakh' -> 150000."""
    total, current, seen = 0.0, 0.0, False
    for tok in tokens:
        if re.fullmatch(r"\d+(\.\d+)?", tok):
            current += float(tok)
            seen = True
        elif tok in UNITS:
            current += UNITS[tok]
            seen = True
        elif tok in MULTIPLIERS and seen:
            mult = MULTIPLIERS[tok]
            if mult >= 1000:
                total += (current or 1) * mult
                current = 0
            else:
                current = (current or 1) * mult
        else:
            return None
    value = total + current
    return int(round(value)) if seen and value > 0 else None


NUMBER_WORD = "|".join(sorted(map(re.escape, list(UNITS) + list(MULTIPLIERS)), key=len, reverse=True))
NUM_PHRASE = re.compile(
    rf"\b((?:(?:\d+(?:\.\d+)?|{NUMBER_WORD})\s*)+(?:{'|'.join(map(re.escape, MULTIPLIERS))}))\b",
    re.IGNORECASE,
)


def convert_number_words(text: str) -> str:
    """Replace phrases like 'bees hazaar' or '20k' or '1.5 lakh' with digits."""

    def repl(m: re.Match) -> str:
        phrase = m.group(1)
        tokens = re.findall(r"\d+(?:\.\d+)?|[a-zA-Z]+", phrase.lower())
        value = _words_to_number(tokens)
        return str(value) if value else phrase

    text = re.sub(r"\b(\d+(?:\.\d+)?)\s?k\b", lambda m: str(int(float(m.group(1)) * 1000)), text, flags=re.I)
    return NUM_PHRASE.sub(repl, text)


def normalise(text: str) -> str:
    """Full clean-up used before extraction."""
    t = romanise_devanagari(romanise_regional(text))
    t = t.replace("₹", " rs ")
    t = re.sub(r"\bat\s*the\s*rate(\s*of)?\b", "@", t, flags=re.I)        # "abc at the rate ybl"
    t = re.sub(r"(\w)\s+@\s+(\w)", r"\1@\2", t)
    t = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", t)                             # 49,999 -> 49999
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)                               # "49 999" -> 49999
    t = re.sub(r"(\d{1,2})\s*[.:]\s*(\d{2})\s*(?=baje|pe|par|am|pm|\b)", r"\1:\2 ", t)  # 12.40 -> 12:40
    t = convert_number_words(t)
    t = HOUR_WORD.sub(lambda m: f"{UNITS[m.group(1).lower()]:g} baje", t)       # "do baje" -> "2 baje"
    t = SHARED_UNIT.sub(_share_unit, t)                                       # "20 nahi 22 hazaar" -> 20000 nahi 22000
    return re.sub(r"\s+", " ", t).strip()


HOUR_WORD = re.compile(r"\b(ek|do|teen|tin|char|chaar|paanch|panch|chhe|chhah|saat|aath|nau|das|dus|gyarah|barah|baarah)\s+baje\b", re.I)
SHARED_UNIT = re.compile(r"(?<![\d:.])(\d{1,3})\s+(nahi|nahin|not|ki jagah|ke badle|ke bajaye|ya|or)\s+(\d{4,9})(?![\d:])", re.I)


def _share_unit(m: re.Match) -> str:
    """'20 nahi 22000': the person said 'hazaar' once for both numbers."""
    first, second = int(m.group(1)), int(m.group(3))
    for scale in (100000, 1000):
        if second % scale == 0 and second // scale < 1000:
            return f"{first * scale} {m.group(2)} {second}"
    return m.group(0)


def _fuzzy_lookup(text: str, table: dict[str, list[str]], cutoff: float = 0.86) -> list[str]:
    low = f" {text.lower()} "
    found: list[str] = []
    for canonical, variants in table.items():
        for v in variants:
            if re.search(rf"(?<![a-z]){re.escape(v.strip())}(?![a-z])", low):
                found.append(canonical)
                break
    if found:
        return found
    # fuzzy match single words against short aliases ("hdfcc", "icic")
    words = re.findall(r"[a-z]{3,}", low)
    for canonical, variants in table.items():
        singles = [v for v in variants if " " not in v.strip()]
        for w in words:
            if difflib.get_close_matches(w, singles, n=1, cutoff=cutoff):
                found.append(canonical)
                break
    return found


def find_banks(text: str) -> list[str]:
    return _fuzzy_lookup(text, BANKS)


def find_upi_apps(text: str) -> list[str]:
    return _fuzzy_lookup(text, UPI_APPS)


def find_remote_apps(text: str) -> list[str]:
    return _fuzzy_lookup(text, REMOTE_APPS, cutoff=0.9)


def word_count(text: str) -> int:
    return len(re.findall(r"\w+", text))
