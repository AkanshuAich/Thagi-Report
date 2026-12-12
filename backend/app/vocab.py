"""Domain vocabulary: banks, UPI apps, fraud types and Hinglish number words.

This list is also sent to Wispr Flow as `dictionary_context` so it spells
these words correctly.
"""

# canonical name -> spoken / misheard variants (lowercase)
BANKS = {
    "SBI": ["sbi", "state bank", "state bank of india", "es bee eye", "s b i", "esbiai", "sbi bank"],
    "HDFC Bank": ["hdfc", "h d f c", "hdfc bank", "edge df c"],
    "ICICI Bank": ["icici", "i c i c i", "icici bank", "ici ci"],
    "Axis Bank": ["axis", "axis bank", "access bank", "exis"],
    "Kotak Mahindra Bank": ["kotak", "kotak mahindra", "kotak bank"],
    "Punjab National Bank": ["pnb", "punjab national", "p n b"],
    "Bank of Baroda": ["bank of baroda", "bob", "baroda"],
    "Canara Bank": ["canara", "canara bank", "kenra"],
    "Union Bank of India": ["union bank"],
    "Bank of India": ["bank of india"],
    "IndusInd Bank": ["indusind", "indus ind"],
    "Yes Bank": ["yes bank"],
    "IDFC First Bank": ["idfc", "idfc first"],
    "Indian Bank": ["indian bank"],
    "India Post Payments Bank": ["ippb", "post office bank", "india post"],
    "Airtel Payments Bank": ["airtel payments", "airtel bank"],
    "Paytm Payments Bank": ["paytm bank", "paytm payments bank"],
}

UPI_APPS = {
    "PhonePe": ["phonepe", "phone pe", "fonepe", "phone p"],
    "Google Pay": ["google pay", "gpay", "g pay", "tez"],
    "Paytm": ["paytm", "pay tm", "pe tm"],
    "BHIM": ["bhim"],
    "Amazon Pay": ["amazon pay"],
    "CRED": ["cred"],
    "WhatsApp Pay": ["whatsapp pay"],
    "Net banking": ["net banking", "netbanking", "internet banking"],
}

REMOTE_APPS = {
    "AnyDesk": ["anydesk", "any desk", "eni desk"],
    "TeamViewer": ["teamviewer", "team viewer"],
    "QuickSupport": ["quicksupport", "quick support"],
    "RustDesk": ["rustdesk"],
    "APK file": [".apk", " apk", "apk file", "a p k"],
}

# fraud type -> keywords (lowercase, matched as substrings on word boundaries)
FRAUD_TYPES = {
    "fake_kyc": ["kyc", "account block", "account band", "khata band", "pan update", "aadhaar update", "account freeze ho"],
    "electricity_bill": ["bijli", "electricity", "bescom", "light kat", "power cut", "bill pending", "meter", "connection kat"],
    "digital_arrest": ["digital arrest", "cbi", "police", "customs", "parcel", "fedex", "courier", "drugs", "narcotics", "ed officer", "arrest warrant", "trai"],
    "job_scam": ["job", "naukri", "part time", "part-time", "task", "work from home", "youtube like", "hotel rating", "telegram task"],
    "investment_scam": ["invest", "trading", "share market", "stock", "crypto", "ipo", "double", "profit", "returns"],
    "sextortion": ["video call", "nude", "viral kar", "blackmail", "obscene", "recording"],
    "upi_refund_or_qr": ["qr", "scan", "collect request", "refund", "cashback", "galti se", "wrong transfer", "receive karne", "lottery", "prize"],
    "marketplace_scam": ["olx", "army officer", "facebook marketplace", "advance payment", "token amount"],
    "loan_app": ["loan app", "instant loan", "loan approved"],
    "customer_care": ["customer care", "helpline number google", "customer support number"],
}

FRAUD_LABELS = {
    "fake_kyc": {"hi": "fake KYC fraud", "en": "fake KYC fraud"},
    "electricity_bill": {"hi": "fake bijli bill fraud", "en": "fake electricity bill fraud"},
    "digital_arrest": {"hi": "digital arrest fraud", "en": "digital arrest fraud"},
    "job_scam": {"hi": "job / task fraud", "en": "job or task fraud"},
    "investment_scam": {"hi": "investment fraud", "en": "investment fraud"},
    "sextortion": {"hi": "sextortion / blackmail", "en": "sextortion or blackmail"},
    "upi_refund_or_qr": {"hi": "UPI refund / QR fraud", "en": "UPI refund or QR code fraud"},
    "marketplace_scam": {"hi": "online kharid-bikri fraud", "en": "online marketplace fraud"},
    "loan_app": {"hi": "loan app fraud", "en": "loan app fraud"},
    "customer_care": {"hi": "fake customer care fraud", "en": "fake customer care fraud"},
    "remote_access": {"hi": "screen-sharing app fraud", "en": "screen-sharing app fraud"},
    "other": {"hi": "online fraud", "en": "online fraud"},
}

# NCRP-style category text for the portal draft
NCRP_SUBCATEGORY = {
    "fake_kyc": "KYC fraud / impersonation of bank",
    "electricity_bill": "Fraud call / vishing (fake electricity bill)",
    "digital_arrest": "Impersonation of government official (digital arrest)",
    "job_scam": "Online job fraud",
    "investment_scam": "Investment / trading scam",
    "sextortion": "Sextortion",
    "upi_refund_or_qr": "UPI related fraud",
    "marketplace_scam": "E-commerce / marketplace fraud",
    "loan_app": "Loan app fraud",
    "customer_care": "Fake customer care number",
    "remote_access": "Fraud through screen-sharing app",
    "other": "Other online financial fraud",
}

CHANNELS = {
    "whatsapp": ["whatsapp", "whats app", "watsapp"],
    "video_call": ["video call"],
    "telegram": ["telegram"],
    "sms": ["sms", "message aaya", "msg aaya", "text message"],
    "email": ["email", "mail aaya"],
    "call": ["call aaya", "phone aaya", "call kiya", "phone kiya", "call", "phone pe bola", "called"],
    "link": ["link", "website", "url"],
}

# Hinglish number words
UNITS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4, "four": 4,
    "paanch": 5, "panch": 5, "five": 5, "chhe": 6, "che": 6, "six": 6, "saat": 7, "seven": 7,
    "aath": 8, "eight": 8, "nau": 9, "nine": 9, "das": 10, "dus": 10, "ten": 10,
    "gyarah": 11, "barah": 12, "baarah": 12, "pandrah": 15, "bees": 20, "twenty": 20,
    "pachees": 25, "pachchis": 25, "tees": 30, "thirty": 30, "chalis": 40, "chaalis": 40, "forty": 40,
    "pachas": 50, "pachaas": 50, "fifty": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "terah": 13, "chaudah": 14, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "pachpan": 55, "pachattar": 75,
    "dedh": 1.5, "dhai": 2.5, "aadha": 0.5, "sawa": 1.25,
}
MULTIPLIERS = {
    "sau": 100, "hundred": 100, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "thousand": 1000,
    "k": 1000, "lakh": 100000, "lac": 100000, "lakhs": 100000, "crore": 10000000,
}

YES_WORDS = ["haan", "han", "ha ji", "haanji", "haan ji", "ji haan", "sahi", "theek", "thik", "yes", "correct", "right", "ok", "okay", "bilkul", "sahi hai"]
NO_WORDS = ["nahi", "nahin", "na", "no", "galat", "wrong", "not correct", "incorrect", "badlo", "change"]


def dictionary_context() -> list[str]:
    """Words sent to Wispr Flow so it spells domain terms correctly."""
    words = list(BANKS) + list(UPI_APPS) + list(REMOTE_APPS)
    words += ["UPI", "UTR", "OTP", "KYC", "1930", "cybercrime.gov.in", "@ybl", "@okaxis", "@oksbi",
              "@okhdfcbank", "@paytm", "@ibl", "@axl", "BESCOM", "AnyDesk", "APK", "CBI", "TRAI"]
    return sorted(set(words))
