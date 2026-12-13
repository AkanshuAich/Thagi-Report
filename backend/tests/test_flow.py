"""Tests for the voice-flow logic. Run: cd backend && pytest -q"""
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app.dialogue import apply_answer, apply_correction, intent, missing_fields, rupees  # noqa: E402
from app.extractor import extract  # noqa: E402
from app.main import app  # noqa: E402
from app.normalize import detect_language, normalise  # noqa: E402
from app.safety import find_secrets, scrub  # noqa: E402
from app.sms_parser import parse_sms  # noqa: E402
from app.validators import is_valid_phone, is_valid_upi, is_valid_utr  # noqa: E402

KYC_STORY = ("Mujhe call aaya, bola SBI se hoon, KYC update karna hai. "
             "Link kholte hi 12:40 pe 49,999 kat gaye, phir 1:05 pe 20,000 aur.")
SMS = ("Dear Customer, Rs.49,999.00 debited from A/c XX4521 on 28-11-26 12:40:11 to VPA kyc.help@ybl. "
       "UPI Ref No 433512887601. If not you, call 1800111109 -SBI")

client = TestClient(app)


def test_kyc_story_two_payments_with_times():
    c = extract(KYC_STORY)
    assert c.fraud_type == "fake_kyc"
    assert c.victim_bank == "SBI"
    assert [(t.amount, t.time) for t in c.transactions] == [(49999, "12:40"), (20000, "13:05")]
    assert c.language == "hi"


def test_english_story_upi_and_bank():
    c = extract("Someone on WhatsApp said my electricity would be cut tonight, "
                "I paid ₹4,500 to bescom.update@ybl at 9:30 pm from HDFC using PhonePe.")
    assert c.fraud_type == "electricity_bill"
    assert c.channel == "whatsapp"
    assert c.fraudster.upi_ids == ["bescom.update@ybl"]
    assert c.transactions[0].amount == 4500 and c.transactions[0].time == "21:30"
    assert c.language == "en"


def test_hinglish_number_words_and_spoken_upi():
    assert "20000" in normalise("bees hazaar")
    assert "150000" in normalise("dedh lakh rupaye")
    c = extract("telegram pe task ke liye pehle 5000 phir bees hazaar bheje, abc123 at the rate okaxis pe")
    assert [t.amount for t in c.transactions] == [5000, 20000]
    assert c.fraudster.upi_ids == ["abc123@okaxis"]
    assert c.fraud_type == "job_scam"


def test_phone_and_utr_never_become_amounts():
    c = extract("9876543210 se call aaya, 3000 rupaye kat gaye, ref 433512887601")
    assert [t.amount for t in c.transactions] == [3000]
    assert c.fraudster.phones == ["9876543210"]


def test_misheard_bank_names():
    assert extract("es bee eye se 500 rupaye kat gaye").victim_bank == "SBI"
    assert extract("hdfcc account se 700 rupaye gaye").victim_bank == "HDFC Bank"


def test_correction_amount_and_bank():
    c = extract(KYC_STORY)
    fixed, changed = apply_correction(c, "nahi, 20,000 nahi, 25,000 tha")
    assert changed and [t.amount for t in fixed.transactions] == [49999, 25000]
    fixed2, changed2 = apply_correction(c, "SBI nahi, HDFC")
    assert changed2 and fixed2.victim_bank == "HDFC Bank"


def test_yes_no_intent():
    assert intent("haan sahi hai") == "yes"
    assert intent("Yes, correct") == "yes"
    assert intent("nahi, kuch galat hai") == "no"
    assert intent("hmm") == "unknown"


def test_sms_parser_gets_exact_utr():
    f = parse_sms(SMS)
    assert f.amount == 49999 and f.utr == "433512887601"
    assert f.bank == "SBI" and f.to_upi == "kyc.help@ybl" and f.account_last_digits == "4521"


def test_validators():
    assert is_valid_upi("name@ybl") and not is_valid_upi("nameybl")
    assert is_valid_phone("+91 98765 43210") and not is_valid_phone("12345")
    assert is_valid_utr("433512887601") and not is_valid_utr("43351288")


def test_answer_rejects_bad_formats_and_accepts_dont_know():
    c = extract(KYC_STORY)
    _, err = apply_answer(c, "fraudster", "uska number 12345 tha")
    assert err == "bad_phone"
    c2, err2 = apply_answer(c, "fraudster", "nahi pata")
    assert err2 is None and "fraudster" not in missing_fields(c2)


def test_secrets_are_detected_and_scrubbed():
    assert find_secrets("mera OTP 482913 hai")
    assert "482913" not in scrub("mera OTP 482913 hai")
    assert not find_secrets("maine OTP bata diya tha")


def test_language_detection():
    assert detect_language("I paid money to a fraud") == "en"
    assert detect_language("mujhe call aaya aur paise kat gaye") == "hi"
    assert detect_language("ನನಗೆ ಕರೆ ಬಂತು") == "kn" and detect_language("আমার টাকা কেটে গেছে") == "bn"
    assert detect_language("என் பணம் போயிடுச்சு") == "ta" and detect_language("मला फोन आला आणि पैसे गेले") == "mr"
    assert detect_language("मुझे call aaya") == "hi" and detect_language("నాకు కాల్ వచ్చింది") == "other"   # Telugu: not yet


def test_indian_rupee_grouping():
    assert rupees(149999) == "1,49,999" and rupees(500) == "500"


def test_api_full_flow():
    r = client.post("/api/analyze", json={"text": KYC_STORY, "source": "demo"}).json()
    assert r["status"] == "ok" and "Kya yeh sahi hai" in r["reply"]
    case = client.post("/api/confirm", json={"case": r["case"]}).json()["case"]
    r = client.post("/api/sms", json={"case": case, "sms": SMS}).json()
    assert r["case"]["transactions"][0]["utr"] == "433512887601"
    out = client.post("/api/complaint", json={"case": r["case"]}).json()
    assert out["id"].startswith("TR-")
    assert "1930" in out["reply"] and "49,999" in out["pack"]["call_script"]
    assert client.get("/api/complaints").json()["items"][0]["id"] == out["id"]


def test_api_handles_noise_other_language_and_secrets():
    assert client.post("/api/analyze", json={"text": "haan hmm"}).json()["status"] == "unclear"
    assert client.post("/api/analyze", json={"text": "నాకు కాల్ వచ్చింది డబ్బు పోయింది"}).json()["status"] == "other_language"
    r = client.post("/api/analyze", json={"text": "call aaya, mera OTP 482913 hai, 5000 rupaye kat gaye"}).json()
    assert r["status"] == "sensitive" and "482913" not in r["case"]["narrative"]


def test_health_works_without_keys():
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["wispr_api"] is False
    r = client.post("/api/transcribe", json={"audio_b64": "AAAA"})
    assert r.status_code == 503 and r.json()["error"] == "key_not_set"


def test_time_words():
    from app.extractor import find_times
    assert [t for _, t in find_times("shaam 7 baje")] == ["19:00"]
    assert [t for _, t in find_times("raat 2 baje")] == ["02:00"]
    assert [t for _, t in find_times("subah 9 baje")] == ["09:00"]
    assert [t for _, t in find_times("3 baje")] == ["15:00"]


def test_english_story_stays_english_when_english_chosen():
    r = client.post("/api/analyze", json={"text": "I got an SMS saying the electricity bill is pending, I paid 4,500 rupees at 9:30 pm from HDFC.", "ui_lang": "en"}).json()
    assert r["case"]["language"] == "en" and r["reply"].startswith("You faced")


# ---- cases from a real test run (28 Nov) ----
STORY_50K = ("Mujhe call aaya, bola SBI se hoon, KYC update karna hai. Link kholte hi 12:40 pe ₹50,000 kat gaye, "
             "phir 1:05 pe ₹20,000 aur kat gaye. Mujhe iski complaint likhwani hai.")


def test_many_ways_of_saying_dont_know_skip_the_question():
    c = extract(STORY_50K)
    for said in ["nahi yaar", "nahi yaad hai.", "Phone number mujhe nahi yaad hai.", "nahi bolunga.", "I don't remember"]:
        c2, err = apply_answer(c, "fraudster", said)
        assert err is None and "fraudster" in c2.skipped_fields, said


def test_unclear_fraudster_answer_gets_a_helpful_message():
    _, err = apply_answer(extract(STORY_50K), "fraudster", "woh aadmi bahut tez bol raha tha")
    assert err == "fraudster_unclear"


def test_saying_i_will_paste_is_not_an_error():
    c = extract(STORY_50K)
    for said in ["Theek hai, main usko paste karta hoon.", "Paste maine kar diya hai."]:
        c2, err = apply_answer(c, "utr", said)
        assert err == "sms_how" and "utr" not in c2.skipped_fields


def test_sms_with_a_different_amount_never_overwrites_the_story():
    case = client.post("/api/confirm", json={"case": extract(STORY_50K).model_dump()}).json()["case"]
    wrong = ("A/c XX4521 debited Rs 5,000.00 on 19-Oct-26 10:42 by UPI to rahul.k@okbank. Ref 629283718192. "
             "Avl Bal Rs 24,500.12.")
    r = client.post("/api/sms", json={"case": case, "sms": wrong}).json()
    assert r["status"] == "sms_mismatch" and "5,000" in r["reply"]
    assert [t["amount"] for t in r["case"]["transactions"]] == [50000, 20000]
    assert "rahul.k@okbank" not in r["case"]["fraudster"]["upi_ids"]
    # the person says "haan, yeh bhi": it is added as one more payment
    r2 = client.post("/api/sms", json={"case": case, "sms": wrong, "force": True}).json()
    assert [t["amount"] for t in r2["case"]["transactions"]] == [50000, 20000, 5000]


def test_salary_credit_sms_is_rejected():
    case = client.post("/api/confirm", json={"case": extract(STORY_50K).model_dump()}).json()["case"]
    salary = ("Dear Customer, your salary of Rs 42,000.00 from Sunrise Foods Pvt Ltd reached A/c XX4521 on 31-Oct-26 "
              "by NEFT. UTR SUNF2610310042. Avl Bal Rs 61,240.50.")
    r = client.post("/api/sms", json={"case": case, "sms": salary}).json()
    assert r["status"] == "unclear" and "aane" in r["reply"]
    assert [t["amount"] for t in r["case"]["transactions"]] == [50000, 20000]


def test_matching_sms_attaches_to_the_right_payment():
    case = client.post("/api/confirm", json={"case": extract(STORY_50K).model_dump()}).json()["case"]
    sms20 = "Rs.20,000.00 debited from A/c XX4521 on 28-11-26 13:05 to VPA kyc.help@ybl. UPI Ref No 433513009128 -SBI"
    r = client.post("/api/sms", json={"case": case, "sms": sms20}).json()
    txns = r["case"]["transactions"]
    assert txns[1]["utr"] == "433513009128" and txns[0]["utr"] is None
    assert "50,000" in r["reply"]                       # now asks for the other payment's SMS
    again = client.post("/api/sms", json={"case": r["case"], "sms": sms20}).json()
    assert "pehle hi" in again["reply"]


# ---- SMS matcher: find the right bank SMS by bank, amount and time ----
INBOX = [
    {"sender": "AX-SBIUPI-T", "body": "Dear UPI user A/C X4521 debited by 49999.00 on date 28Nov26 trf to KYC HELP Refno 433512887601. If not u? call 1800111109 -SBI"},
    {"sender": "AX-SBIUPI-T", "body": "Rs.20,000.00 debited from A/c XX4521 on 28-11-26 13:05 to VPA kyc.help@ybl. UPI Ref No 433513009128 -SBI"},
    {"sender": "VM-SBIOTP-T", "body": "OTP for transaction of Rs 49,999 is 482913. Do not share it with anyone -SBI"},
    {"sender": "JD-SBIINB-S", "body": "Dear Customer, your salary of Rs 42,000.00 reached A/c XX4521 on 27-11-26 by NEFT. UTR SBIN226110042. -SBI"},
    {"sender": "VK-AMAZON-P", "body": "Big sale! Flat Rs 500 off on orders above Rs 2,999. Shop now."},
    {"sender": "AD-HDFCBK-T", "body": "Rs 500.00 debited from HDFC Bank A/c **7719 on 28-11-26 to VPA chai@ybl. UPI Ref No 512398700412."},
    {"sender": "+919812345678", "body": "SBI: Rs 20,000 debited from A/c XX4521 on 28-11-26 13:06 Ref No 999988887777. Call 9812345678 to reverse."},
]


def _confirmed(story):
    return client.post("/api/confirm", json={"case": extract(story).model_dump()}).json()["case"]


def test_matcher_picks_the_right_sms_from_a_full_inbox():
    case = _confirmed(KYC_STORY)
    r = client.post("/api/sms/match", json={"case": case, "items": INBOX}).json()
    picked = {m["txn_index"]: m["facts"]["utr"] for m in r["matches"]}
    assert picked == {0: "433512887601", 1: "433513009128"}   # genuine SBI sender wins over the fake one
    assert "433512887601"[-4:] in r["reply"] and "?" in r["reply"]
    assert r["ignored"]["money_in"] == 1                     # salary is ignored
    assert all(e["facts"]["utr"] != "512398700412" for e in r["extras"])   # HDFC chai payment is not this case


def test_matcher_works_on_pasted_text_without_sender_names():
    case = _confirmed(KYC_STORY)
    blob = "\n\n".join(m["body"] for m in INBOX[:4])
    r = client.post("/api/sms/match", json={"case": case, "text": blob}).json()
    assert {m["facts"]["utr"] for m in r["matches"]} == {"433512887601", "433513009128"}


def test_confirming_matches_fills_utrs_and_moves_on():
    case = _confirmed(KYC_STORY)
    r = client.post("/api/sms/match", json={"case": case, "items": INBOX}).json()
    choices = [{"sms": m["sms"], "txn_index": m["txn_index"]} for m in r["matches"]]
    done = client.post("/api/sms/confirm", json={"case": case, "choices": choices}).json()
    assert [t["utr"] for t in done["case"]["transactions"]] == ["433512887601", "433513009128"]
    assert "kyc.help@ybl" in done["case"]["fraudster"]["upi_ids"]


def test_close_amount_is_flagged_and_unmatched_debit_is_an_extra():
    case = _confirmed("call aaya, KYC ke naam pe SBI se 12:40 pe 50,000 kat gaye")
    r = client.post("/api/sms/match", json={"case": case, "items": INBOX[:2]}).json()
    assert r["matches"][0]["exact_amount"] is False and "thodi alag" in r["reply"]
    assert r["extras"][0]["facts"]["amount"] == 20000


def test_keypad_phone_forwards_sms_through_webhook():
    case = _confirmed(KYC_STORY)
    client.post("/api/sms/inbound", data={"From": "9876500001", "Body": INBOX[0]["body"]})
    client.post("/api/sms/inbound", json={"From": "9876500001", "Body": INBOX[3]["body"] + "\n\n" + INBOX[1]["body"]})
    r = client.post("/api/sms/match", json={"case": case, "from_number": "9876500001"}).json()
    assert {m["facts"]["utr"] for m in r["matches"]} == {"433512887601", "433513009128"}
    reply = client.post("/api/phone/reply", json={"case": case, "complaint_id": "TR-1"}).json()["messages"]
    assert reply[0].startswith("Thagi Report TR-1") and all(len(m) <= 160 for m in reply)


# ---- SMS read out loud (for people who cannot forward or paste) ----
from app.spoken import digits_from_speech, normalise_spoken_sms  # noqa: E402


def test_spoken_digits_in_hindi_english_and_groups():
    assert digits_from_speech("4335 1288 7601") == "433512887601"
    assert digits_from_speech("four three three five, one two double eight, seven six zero one") == "433512887601"
    assert digits_from_speech("chaar teen teen paanch ek do aath aath saat chhe shunya ek") == "433512887601"
    assert digits_from_speech("go to the bank for no reason") == ""          # ordinary words never become digits


def test_spoken_sms_with_amount_in_words():
    text, utr = normalise_spoken_sms("Dear UPI user, account X4521 debited by forty nine thousand nine hundred "
                                     "ninety nine rupees, ref number four three three five one two double eight "
                                     "seven six zero one, SBI")
    assert utr == "433512887601" and "49999" in text


def test_read_aloud_sms_matches_the_story_and_reads_ref_back():
    case = _confirmed(KYC_STORY)
    spoken = "Dear UPI user A C X 4521 debited by 49,999 on date 28 Nov 26 trf to KYC help, ref no 4335 1288 7601. SBI"
    r = client.post("/api/sms/match", json={"case": case, "text": spoken, "spoken": True}).json()
    m = r["matches"][0]
    assert m["txn_index"] == 0 and m["facts"]["utr"] == "433512887601" and not m["needs_utr"]
    assert "4335 1288 7601" in r["reply"]                         # full number read back to check
    done = client.post("/api/sms/confirm", json={"case": case, "choices": [{"sms": m["sms"], "txn_index": 0}]}).json()
    assert done["case"]["transactions"][0]["utr"] == "433512887601"


def test_missing_digit_asks_for_ref_number_again():
    case = _confirmed(KYC_STORY)
    r = client.post("/api/sms/match", json={"case": case, "text": "SBI, 49,999 rupaye debited, ref no 4335 1288 760",
                                            "spoken": True}).json()
    m = r["matches"][0]
    assert m["needs_utr"] and "11 ank" in r["reply"]
    bad = client.post("/api/sms/utr", json={"case": case, "text": "chaar teen teen paanch"}).json()
    assert bad["ok"] is False and "4 ank" in bad["reply"]
    ok = client.post("/api/sms/utr", json={"case": case, "text": "chaar teen teen paanch, ek do aath aath, saat chhe shunya ek"}).json()
    assert ok["ok"] and ok["utr"] == "433512887601" and "4335 1288 7601" in ok["reply"]
    done = client.post("/api/sms/confirm", json={"case": case, "choices": [{"sms": m["sms"], "txn_index": 0, "utr": ok["utr"]}]}).json()
    assert done["case"]["transactions"][0]["utr"] == "433512887601"


def test_read_aloud_amount_that_does_not_match_is_questioned():
    case = _confirmed(KYC_STORY)
    r = client.post("/api/sms/match", json={"case": case, "text": "SBI se 4,999 rupaye debited, ref no 4335 1288 7601",
                                            "spoken": True}).json()
    assert not r["matches"] and "4,999" in r["reply"] and "phir" in r["reply"]


def test_read_aloud_money_in_is_rejected():
    case = _confirmed(KYC_STORY)
    r = client.post("/api/sms/match", json={"case": case, "text": "your salary of 42,000 rupees credited to account, ref no 1234 5678 9012",
                                            "spoken": True}).json()
    assert not r["matches"] and "aane" in r["reply"]


# ---- corrections, from a real test run (29 Nov) ----
STORY_29 = ("SBI se mujhe call aaya tha aur KYC update karne bol rahe the. Uske baad 12:40 ke kareeb mere account se "
            "₹50,000 kat gaye aur 1:05 ke kareeb ₹20,000 kat gaye.")


def _pairs(case):
    return [(t["amount"], t["time"]) for t in case["transactions"]]


def test_each_amount_gets_the_time_said_with_it():
    c = extract(STORY_29)
    assert [(t.amount, t.time) for t in c.transactions] == [(50000, "12:40"), (20000, "13:05")]


def test_total_is_not_a_payment():
    c = extract("12:40 baje ₹50,000 gaye aur 1:05 baje ₹20,000 gaye to kul ₹70,000 gaye hain.")
    assert [t.amount for t in c.transactions] == [50000, 20000]


def test_restating_payments_fixes_them_instead_of_swapping():
    case = extract("12:40 pe 20,000 aur 1:05 pe 50,000 kat gaye").model_dump()      # times the wrong way round
    r = client.post("/api/correct", json={"case": case, "text": "Nahi. ₹50,000 12:40 baje gaye aur ₹20,000 1:05 baje gaye."}).json()
    assert _pairs(r["case"]) == [(50000, "12:40"), (20000, "13:05")] and "badal diya" in r["reply"]


def test_repeating_what_is_already_there_says_so():
    case = extract(STORY_29).model_dump()
    r = client.post("/api/correct", json={"case": case, "text": "Nahi, ₹50,000 12:40 baje aur ₹20,000 1:05 baje, kul ₹70,000."}).json()
    assert _pairs(r["case"]) == [(50000, "12:40"), (20000, "13:05")]
    assert "pehle se" in r["reply"] and "Kya yeh sahi hai" in r["reply"]


def test_remove_a_payment_in_words_or_digits():
    case = extract(STORY_29 + " Phir 3 baje 70,000 bhi kat gaye.").model_dump()
    assert len(case["transactions"]) == 3
    r = client.post("/api/correct", json={"case": case, "text": "Nahi, sattar hazaar rupaye nahi gaye hain. Use hata dijiye."}).json()
    assert [t["amount"] for t in r["case"]["transactions"]] == [50000, 20000]
    r2 = client.post("/api/correct", json={"case": r["case"], "text": "70,000 nahi tha, usse hata dijiye."}).json()
    assert "list mein nahi" in r2["reply"]


def test_replace_amount_time_bank_and_add_payment():
    case = extract(STORY_29).model_dump()
    for said, check in [
        ("20,000 nahi, 25,000 tha", lambda c: _pairs(c)[1] == (25000, "13:05")),
        ("nahi 1:05 nahi, 1:15 tha", lambda c: _pairs(c)[1][1] == "13:15"),
        ("aur ek payment 3 baje 5,000 ka bhi gaya tha", lambda c: _pairs(c)[-1] == (5000, "15:00")),
        ("5,000 wala hata dijiye", lambda c: len(c["transactions"]) == 2),
        ("SBI nahi, HDFC", lambda c: c["victim_bank"] == "HDFC Bank"),
    ]:
        case = client.post("/api/correct", json={"case": case, "text": said}).json()["case"]
        assert check(case), said


def test_plain_no_asks_what_is_wrong():
    r = client.post("/api/correct", json={"case": extract(STORY_29).model_dump(), "text": "Nahi"}).json()
    assert r["status"] == "unclear" and "Kya galat hai" in r["reply"]


# ---- integration-ready outputs ---------------------------------------------------------------

def _saved_complaint():
    r = client.post("/api/analyze", json={"text": KYC_STORY}).json()
    case = r["case"]
    case["transactions"][0]["utr"] = "433512887601"
    case["fraudster"]["phones"] = ["9876543210"]
    case["confirmed"] = True
    return client.post("/api/complaint", json={"case": case}).json()["id"]


def test_portal_steps_follow_the_form_and_mark_gaps():
    cid = _saved_complaint()
    steps = client.get(f"/api/complaints/{cid}/portal").json()["steps"]
    keys = [s["key"] for s in steps]
    assert keys[0] == "login" and keys[-1] == "submit"
    assert keys.index("category") < keys.index("bank_1") < keys.index("suspect_phone") < keys.index("description")
    by_key = {s["key"]: s for s in steps}
    assert by_key["utr_1"]["value"] == "433512887601" and by_key["utr_1"]["copy"]
    assert by_key["utr_2"]["value"] == "" and not by_key["utr_2"]["copy"] and "UPI Ref" in by_key["utr_2"]["note"]
    assert by_key["amount_2"]["value"] == "20000"
    assert "OTP" in by_key["login"]["note"]


def test_intake_json_is_structured_and_downloadable():
    cid = _saved_complaint()
    r = client.get(f"/api/complaints/{cid}/intake.json")
    assert "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["schema"] == "thagi.intake/v1" and data["complaint_ref"] == cid
    assert data["total_amount_inr"] == 69999
    assert [t["utr"] for t in data["transactions"]] == ["433512887601", None]
    assert data["checks"]["read_back_confirmed_by_person"] is True
    assert data["checks"]["all_transactions_have_utr"] is False
    assert data["victim"]["mobile"] is None


def test_sending_needs_consent_and_a_switched_on_channel(monkeypatch):
    cid = _saved_complaint()
    names = {c["name"]: c for c in client.get("/api/channels").json()["channels"]}
    assert names["manual"]["available"] and not names["partner_api"]["available"]
    assert client.post(f"/api/complaints/{cid}/send", json={"channel": "manual"}).status_code == 400
    assert client.post(f"/api/complaints/{cid}/send", json={"channel": "partner_api", "consent": True}).status_code == 409
    assert client.post(f"/api/complaints/{cid}/send", json={"channel": "manual", "consent": True}).json()["status"] == "ready_for_person"

    # a partner API, once switched on, receives the structured complaint; every send is logged
    import app.channels as ch
    got = {}

    class Resp:
        def raise_for_status(self): pass
        def json(self): return {"reference": "ACK-77"}

    def fake_post(url, json, headers, timeout):
        got.update(url=url, payload=json, headers=headers)
        return Resp()

    monkeypatch.setenv("PARTNER_API_URL", "https://partner.example/intake")
    monkeypatch.setenv("PARTNER_API_KEY", "k")
    monkeypatch.setattr(ch.httpx, "post", fake_post)
    out = client.post(f"/api/complaints/{cid}/send", json={"channel": "partner_api", "consent": True}).json()
    assert out["partner_reference"] == "ACK-77"
    assert got["payload"]["complaint_ref"] == cid and got["headers"]["Authorization"] == "Bearer k"
    log = client.get(f"/api/complaints/{cid}/deliveries").json()["items"]
    assert [d["channel"] for d in log] == ["manual", "partner_api"] and log[-1]["consent_at"]


def test_failed_send_is_logged_and_points_to_manual_filing(monkeypatch):
    cid = _saved_complaint()
    import app.channels as ch

    def boom(*a, **k):
        raise ch.httpx.ConnectError("down")

    monkeypatch.setenv("PARTNER_API_URL", "https://partner.example/intake")
    monkeypatch.setattr(ch.httpx, "post", boom)
    r = client.post(f"/api/complaints/{cid}/send", json={"channel": "partner_api", "consent": True})
    assert r.status_code == 502 and "1930" in r.json()["detail"]
    assert client.get(f"/api/complaints/{cid}/deliveries").json()["items"][-1]["status"] == "failed"


# ---- "Kya yeh thagi hai?" and the chat number ---------------------------------------------------

def test_scam_check_names_the_scam_and_why():
    r = client.post("/api/scam-check", json={"text": "Koi CBI officer bol raha hai mera Aadhaar money laundering case mein hai, "
                                                      "video call pe hoon, paise transfer karne bol raha hai"}).json()
    assert r["level"] == "scam" and "digital_arrest" in r["patterns"]
    assert "video call" in r["reply"] and "call kaatiye" in r["reply"].lower()
    r = client.post("/api/scam-check", json={"text": "Someone on telegram says do like and review tasks, first deposit 1000 to earn commission"}).json()
    assert r["level"] == "scam" and r["language"] == "en" and "job_task" in r["patterns"]


def test_scam_check_stays_careful_when_it_could_be_real():
    r = client.post("/api/scam-check", json={"text": "Mummy ko call aaya ki beta ka accident hua hai hospital mein turant paise bhejo"}).json()
    assert r["level"] == "suspicious"                       # it might be real: tell them to call the person first
    r = client.post("/api/scam-check", json={"text": "Mera dost bol raha hai usko 2000 chahiye kal tak"}).json()
    assert r["level"] == "unknown" and "OTP" in r["reply"]


def test_scam_check_sees_money_already_gone():
    r = client.post("/api/scam-check", json={"text": "Bank se call aaya OTP diya aur 49,999 kat gaye"}).json()
    assert r["money_gone"] is True and "complaint" in r["reply"].lower()


def _chat(cid, text):
    return client.post("/api/chat", json={"chat_id": cid, "text": text}).json()


def test_chat_full_complaint_from_story_to_pack():
    cid = "test-full"
    client.post("/api/chat/reset", json={"chat_id": cid})
    assert _chat(cid, "hi")["stage"] == "menu"
    assert _chat(cid, "2")["stage"] == "story"
    r = _chat(cid, "Mujhe call aaya, bola SBI se hoon, KYC update karna hai. WhatsApp pe link bheja. "
                   "Link kholte hi 12:40 pe 49,999 kat gaye, phir 1:05 pe 25,000 aur.")
    assert r["stage"] == "confirm" and "25,000" in r["messages"][0]["text"]
    r = _chat(cid, "25,000 nahi, 20,000 tha")
    assert "20,000" in r["messages"][0]["text"] and r["stage"] == "confirm"
    assert _chat(cid, "haan")["stage"] == "answer"
    r = _chat(cid, "nahi pata")
    assert r["stage"] == "sms"
    r = _chat(cid, "\n\n".join(m["body"] for m in INBOX[:4]))
    assert r["stage"] == "sms_confirm" and "2 SMS mil gaye" in r["messages"][0]["text"]
    r = _chat(cid, "haan")
    assert r["stage"] == "readback" and "7 6 0 1" in r["messages"][-1]["text"]   # numbers read back before the pack
    r = _chat(cid, "haan")
    assert r["stage"] == "done" and r["complaint_id"]
    kinds = [m["kind"] for m in r["messages"]]
    assert kinds.count("pack") == 3 and "done" in kinds
    assert [t["utr"] for t in r["case"]["transactions"]] == ["433512887601", "433513009128"]
    r = _chat(cid, "ab kya")
    assert r["complaint_id"] in r["messages"][0]["text"] and "1930" in r["messages"][0]["text"]
    # coming back later with "hi": welcome back with tap buttons, and a new complaint starts fresh
    r = _chat(cid, "hi")
    assert r["stage"] == "done" and r["complaint_id"] in r["messages"][0]["text"]
    assert len(r["messages"][0]["buttons"]) == 3
    r = _chat(cid, "🆕 Nayi complaint")
    assert r["stage"] == "story" and not r["complaint_id"]


def test_chat_check_then_handoff_keeps_one_story():
    cid = "test-check"
    client.post("/api/chat/reset", json={"chat_id": cid})
    r = _chat(cid, "Koi CBI officer bol raha hai mera Aadhaar case mein hai, video call pe hoon, paise transfer karne bol raha hai")
    assert r["messages"][0]["kind"] == "alert" and r["messages"][0]["level"] == "scam" and r["stage"] == "after_check"
    # later the same person comes back after losing money: the story goes straight into the complaint
    r = _chat(cid, "Maine unko 3 baje 50,000 transfer kar diye HDFC se, ab kya karun")
    assert r["stage"] == "confirm" and "50,000" in " ".join(m["text"] for m in r["messages"])


def test_chat_never_traps_and_skips_after_two_misses():
    cid = "test-miss"
    client.post("/api/chat/reset", json={"chat_id": cid})
    _chat(cid, "2")
    _chat(cid, "Bank se call aaya, link khola aur 10,000 kat gaye 2 baje SBI se")
    r = _chat(cid, "haan")
    assert r["stage"] == "answer"                            # asks for the fraudster's number
    _chat(cid, "pata nahi kaun tha woh aadmi sach mein")       # declines: skipped
    r = _chat(cid, "SMS nahi hai")
    assert r["stage"] == "done"


def test_chat_inbound_webhook_uses_phone_number():
    r = client.post("/api/chat/inbound", data={"From": "whatsapp:+919876543210", "Body": "hi"}).json()
    assert r["to"] == "919876543210" and "Thagi Report" in r["replies"][0]


def test_stress_set_every_story_finishes():
    """60 off-script stories (eval/stories.py): every chat must end with a pack, an alert or a kind reply."""
    from eval.stress import run_set
    from eval.stories import HELD_OUT, STORIES
    for stories in (STORIES, HELD_OUT):
        res = run_set(stories)
        failed = [r["id"] for r in res["rows"] if not r["chat"]["ok"]]
        assert not failed, failed


def test_chat_readback_and_1930_copilot_by_voice():
    cid = "test-copilot"
    client.post("/api/chat/reset", json={"chat_id": cid})
    _chat(cid, "pehla wala")                                   # menu choice said, not tapped
    r = _chat(cid, "doosra")
    assert r["stage"] == "story"
    _chat(cid, "Kal raat 9 baje KYC ke naam pe call aaya, SBI se 15,000 kat gaye, number 9876543210 tha")
    _chat(cid, "haan")
    r = _chat(cid, "SMS nahi hai")
    assert r["stage"] == "done"                                # nothing new since 'haan': no second read-back
    r = _chat(cid, "call shuru")
    assert r["stage"] == "copilot" and r["messages"][-1]["kind"] == "speak" and "(1/" in r["messages"][-1]["text"]
    r = _chat(cid, "dobara")
    assert "(1/" in r["messages"][-1]["text"]
    for _ in range(12):
        r = _chat(cid, "agla")
        if r["stage"] == "ack":
            break
    assert r["stage"] == "ack"
    r = _chat(cid, "mera number hai 2 0 2 6 1 2 1 2 3 4 5")
    assert r["stage"] == "done" and "20261212345" in r["messages"][0]["text"]
    r = _chat(cid, "ab kya")
    assert "20261212345" in r["messages"][0]["text"]


def test_chat_rant_and_bare_story_still_reach_questions():
    cid = "test-rant"
    client.post("/api/chat/reset", json={"chat_id": cid})
    r = _chat(cid, "paise kat gaye bas")
    assert r["stage"] == "answer"                              # straight to "kitne rupaye gaye?", never stuck
    client.post("/api/chat/reset", json={"chat_id": cid})
    r = _chat(cid, "నిన్న నా ఖాతా నుండి డబ్బు")                      # Telugu: not yet, says which languages work
    assert "Hindi" in r["messages"][0]["text"] and "தமிழ்" in r["messages"][0]["text"]


def test_number_reports_resist_fake_reports():
    from datetime import timedelta
    from app import number_reports as nr
    n = "9000011111"
    # typed-only reports never count, however many
    for i in range(5):
        nr.record(n, f"typer-{i}", "typed")
    assert not nr.signal(n).warn
    # three real reports on ONE day: still no warning (needs at least two different days)
    for i in range(3):
        assert nr.record(n, f"real-{i}", "message") == "counted"
    assert nr.signal(n).warn is False and nr.signal(n).counted == 3
    # the same person again counts once
    assert nr.record(n, "real-0", "message") == "duplicate"
    # an older report from someone else on another day: now a warning
    with nr._conn() as con:
        con.execute("UPDATE number_reports SET created_at=? WHERE reporter_hash=?",
                    ((nr._now() - timedelta(days=4)).isoformat(), nr._hash("real-0")))
    assert nr.signal(n).warn
    # never tagged: 1930, toll-free, short numbers
    assert nr.record("1930", "x", "message") == "never" and nr.signal("18001234567").status == "never"
    # one reporter, many numbers: past the daily limit the rest are kept but never counted
    out = [nr.record(f"98000000{i:02d}", "spammer", "message") for i in range(5)]
    assert out[:3] == ["counted"] * 3 and out[3:] == ["held", "held"]
    # owner reply: only from the reported number itself
    assert not nr.owner_appeal(n, "9999999999")
    assert nr.owner_appeal(n, n) and nr.signal(n).status == "paused"


def test_number_reports_burst_from_new_reporters_is_held():
    from datetime import timedelta
    from app import number_reports as nr
    n = "9000022222"
    with nr._conn() as con:                                   # two genuine older reports
        for i, d in enumerate((6, 2)):
            con.execute("INSERT INTO number_reports (number_hash, reporter_hash, proof, created_at) VALUES (?,?,?,?)",
                        (nr._hash(n), nr._hash(f"old-{i}"), "message", (nr._now() - timedelta(days=d)).isoformat()))
    for i in range(5):                                        # then a sudden burst from brand-new reporters
        nr.record(n, f"burst-{i}", "message")
    assert nr.signal(n).status == "held" and not nr.signal(n).warn


def test_chat_warning_loop_report_then_next_person_is_warned():
    msg = "Dear customer, aapka bijli connection aaj raat kat jayega. Turant is number pe call kare 9812345670"
    for who in ("loop-a", "loop-b"):
        client.post("/api/chat/reset", json={"chat_id": who})
    r = client.post("/api/chat", json={"chat_id": "loop-a", "text": msg, "forwarded": True}).json()
    assert not any("XXXXXX5670" in m["text"] for m in r["messages"])     # 2 older reports: not enough yet
    r = _chat("loop-a", "report karein")
    assert "sancharsaathi.gov.in" in r["messages"][0]["text"] and "9812345670" in r["messages"][0]["text"]
    r = client.post("/api/chat", json={"chat_id": "loop-b", "text": msg, "forwarded": True}).json()
    warn = [m for m in r["messages"] if "XXXXXX5670" in m["text"]]
    assert warn and "pakka nahi" in warn[0]["text"]                        # worded as unverified, never "fraud number"


# ---- WhatsApp through Meta's Cloud API (no network: the Graph API calls are replaced by fakes) ----
def _meta_payload(msg: dict, phone_id: str = "123456") -> dict:
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": "15550001111", "phone_number_id": phone_id},
        "contacts": [{"profile": {"name": "Test"}, "wa_id": "919811122233"}], "messages": [msg]}}]}]}


def _meta_setup(monkeypatch, secret=""):
    from app import whatsapp_meta as wm
    sent = []

    async def fake_send(path, body):
        sent.append((path, body))
        return 200

    async def fake_download(media_id):
        return b"OggS-fake-audio"

    async def fake_stt(audio, mime="audio/ogg", lang=None):
        return "Kal raat 9 baje SBI se 15,000 kat gaye, KYC ka call tha"

    monkeypatch.setenv("META_TOKEN", "test-token")
    monkeypatch.setenv("META_VERIFY_TOKEN", "thagi-verify")
    monkeypatch.setenv("META_APP_SECRET", secret)
    monkeypatch.setattr(wm, "send", fake_send)
    monkeypatch.setattr(wm, "download", fake_download)
    monkeypatch.setattr(wm.stt, "transcribe", fake_stt)
    return wm, sent


def test_whatsapp_meta_verify_handshake(monkeypatch):
    _meta_setup(monkeypatch)
    ok = client.get("/api/whatsapp/meta", params={"hub.mode": "subscribe", "hub.verify_token": "thagi-verify", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get("/api/whatsapp/meta", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "42"})
    assert bad.status_code == 403


def test_whatsapp_meta_text_buttons_and_dedupe(monkeypatch):
    wm, sent = _meta_setup(monkeypatch)
    client.post("/api/chat/reset", json={"chat_id": "wa919811122233"})
    msg = {"from": "919811122233", "id": "wamid.T1", "timestamp": "1", "type": "text", "text": {"body": "hi"}}
    r = client.post("/api/whatsapp/meta", json=_meta_payload(msg))
    assert r.json() == {"received": 1}
    bodies = [b for _, b in sent]
    assert bodies[0]["status"] == "read"                                        # blue ticks first
    menu = [b for b in bodies if b.get("type") == "interactive"][0]
    assert "Thagi Report" in menu["interactive"]["body"]["text"]
    titles = [x["reply"]["title"] for x in menu["interactive"]["action"]["buttons"]]
    assert all(len(t) <= 20 for t in titles) and len(titles) == 2
    assert all(p == "123456/messages" for p, _ in sent)                          # phone ID taken from the webhook
    # Meta resends the same message: it is handled once
    sent.clear()
    assert client.post("/api/whatsapp/meta", json=_meta_payload(msg)).json() == {"received": 0}
    assert sent == []
    # tapping a reply button sends back its id (the full text), which the chat understands
    button_id = menu["interactive"]["action"]["buttons"][1]["reply"]["id"]
    tap = {"from": "919811122233", "id": "wamid.T2", "timestamp": "2", "type": "interactive",
           "interactive": {"type": "button_reply", "button_reply": {"id": button_id, "title": "x"}}}
    client.post("/api/whatsapp/meta", json=_meta_payload(tap))
    assert any("Shuru se boliye" in (b.get("text") or {}).get("body", "") for _, b in sent)


def test_whatsapp_meta_voice_note_and_signature(monkeypatch):
    import hashlib
    import hmac
    import json as _json
    wm, sent = _meta_setup(monkeypatch, secret="app-secret")
    client.post("/api/chat/reset", json={"chat_id": "wa919811122233"})
    msg = {"from": "919811122233", "id": "wamid.V1", "timestamp": "3", "type": "audio",
           "audio": {"id": "MEDIA1", "mime_type": "audio/ogg; codecs=opus", "voice": True}}
    raw = _json.dumps(_meta_payload(msg)).encode()
    assert client.post("/api/whatsapp/meta", content=raw, headers={"content-type": "application/json"}).status_code == 401
    sig = "sha256=" + hmac.new(b"app-secret", raw, hashlib.sha256).hexdigest()
    r = client.post("/api/whatsapp/meta", content=raw, headers={"content-type": "application/json", "x-hub-signature-256": sig})
    assert r.status_code == 200
    texts = [(b.get("text") or {}).get("body", "") + (b.get("interactive") or {}).get("body", {}).get("text", "") for _, b in sent]
    assert any("Humne suna" in t for t in texts)                                 # shows what it heard
    assert any("15,000" in t for t in texts)                                     # the story went into the complaint flow


def test_whatsapp_meta_long_text_splits_buttons():
    from app.whatsapp_meta import build_payloads
    out = build_payloads("91999", "x" * 2000, ["Haan, sahi hai"], "hi")
    assert out[0]["type"] == "text" and out[1]["type"] == "interactive"
    assert out[1]["interactive"]["body"]["text"] == "Chuniye 👇"


# ---- Live view: the real WhatsApp chat mirrored on the big screen ----------------------------------
def test_whatsapp_live_mirrors_chat_and_case(monkeypatch):
    wm, sent = _meta_setup(monkeypatch)
    client.post("/api/chat/reset", json={"chat_id": "wa919811122233"})
    client.post("/api/whatsapp/live/clear")
    start = client.get("/api/whatsapp/live").json()["seq"]
    story = ("Mujhe call aaya SBI se hoon bola, OTP 482913 maanga, phir 2 baje 25,000 kat gaye")
    msg = {"from": "919811122233", "id": "wamid.L1", "timestamp": "5", "type": "text", "text": {"body": story}}
    client.post("/api/whatsapp/meta", json=_meta_payload(msg))
    items = client.get("/api/whatsapp/live", params={"since": start}).json()["items"]
    kinds = [i["kind"] for i in items]
    assert kinds[0] == "in" and "case" in kinds and "out" in kinds            # message in, complaint state, replies
    first = items[0]
    assert first["chat"] == "•••• 2233"                                       # only the last 4 digits
    assert "482913" not in first["text"] and "25,000" in first["text"]        # the OTP is removed before it is shown
    case = [i for i in items if i["kind"] == "case"][-1]["case"]
    assert any(p["amount"] == 25000 for p in case["payments"])
    outs = [i for i in items if i["kind"] == "out"]
    assert outs and any(o["buttons"] for o in outs)
    # a voice note shows what was heard
    voice = {"from": "919811122233", "id": "wamid.L2", "timestamp": "6", "type": "audio",
             "audio": {"id": "MEDIA2", "mime_type": "audio/ogg"}}
    seq = client.get("/api/whatsapp/live").json()["seq"]
    client.post("/api/whatsapp/meta", json=_meta_payload(voice))
    heard = client.get("/api/whatsapp/live", params={"since": seq}).json()["items"][0]
    assert heard["via"] == "voice" and "15,000" in heard["text"]
    # a number from before a server restart (ahead of ours) gets everything, marked as a reset
    assert client.get("/api/whatsapp/live", params={"since": 10**9}).json().get("reset") is True
    # clearing empties the screen
    client.post("/api/whatsapp/live/clear")
    assert [i["kind"] for i in client.get("/api/whatsapp/live").json()["items"]] == ["cleared"]


def test_whatsapp_live_only_on_this_computer(monkeypatch):
    monkeypatch.delenv("LIVE_VIEW_PUBLIC", raising=False)
    tunnel = {"cf-connecting-ip": "203.0.113.7"}
    assert client.get("/api/whatsapp/live", headers=tunnel).status_code == 403
    assert client.post("/api/whatsapp/live/clear", headers=tunnel).status_code == 403
    assert client.get("/api/whatsapp/live/stream", headers=tunnel).status_code == 403
    assert client.get("/api/whatsapp/live").status_code == 200


def test_whatsapp_live_marks_failed_sends(monkeypatch):
    wm, sent = _meta_setup(monkeypatch)

    async def expired_token(path, body):
        return 401                                                          # Meta refuses: token expired

    monkeypatch.setattr(wm, "send", expired_token)
    client.post("/api/chat/reset", json={"chat_id": "wa919811122233"})
    seq = client.get("/api/whatsapp/live").json()["seq"]
    msg = {"from": "919811122233", "id": "wamid.F1", "timestamp": "7", "type": "text", "text": {"body": "hi"}}
    client.post("/api/whatsapp/meta", json=_meta_payload(msg))
    outs = [i for i in client.get("/api/whatsapp/live", params={"since": seq}).json()["items"] if i["kind"] == "out"]
    assert len(outs) == 1 and outs[0]["delivered"] is False                 # shown once, marked, no flood of retries


# ---- Fixing one payment without losing the others; answering 'kitne baje?' with just an hour ---------
def test_correction_changes_only_that_payment_and_time_asks_by_amount():
    from app import chat
    cid = "fix_one_payment"
    chat.reset(cid)
    chat.handle(cid, "hi")
    r = chat.handle(cid, "SBI se call aaya, bola KYC karna hai. Phir 2 baje 25,000 kat gaye, bas 20,000.")
    assert [(t.amount, t.time) for t in r.case.transactions] == [(25000, "14:00"), (20000, None)]
    r = chat.handle(cid, "20,000 mein bhi 22,000 the.")                     # no 'nahi': still a swap, not a new list
    assert [(t.amount, t.time) for t in r.case.transactions] == [(25000, "14:00"), (22000, None)]
    r = chat.handle(cid, "haan")
    assert "22,000 rupaye wala payment" in r.messages[-1].text               # says which payment it means
    r = chat.handle(cid, "do")                                               # a bare 'do' answers 'kitne baje?'
    assert [(t.amount, t.time) for t in r.case.transactions] == [(25000, "14:00"), (22000, "14:00")]


def test_correction_variants():
    from app.dialogue import apply_correction, bare_hour
    from app.models import Case, Transaction
    case = Case(transactions=[Transaction(amount=25000, time="14:00"), Transaction(amount=20000, time="15:00")])
    pay = lambda c: [(t.amount, t.time) for t in c.transactions]
    assert pay(apply_correction(case, "20,000 ki jagah 22,000")[0]) == [(25000, "14:00"), (22000, "15:00")]
    assert pay(apply_correction(case, "22,000 tha, 20,000 nahi")[0]) == [(25000, "14:00"), (22000, "15:00")]
    assert pay(apply_correction(case, "20,000 nahi, 22,000 tha")[0]) == [(25000, "14:00"), (22000, "15:00")]
    restated = pay(apply_correction(case, "25,000 aur 22,000 gaye the")[0])  # 'aur': the list is restated
    assert sorted(a for a, _ in restated) == [22000, 25000]
    for said, want in [("do", "14:00"), ("2", "14:00"), ("2 baj", "14:00"), ("saadhe teen", "15:30"),
                       ("dhai baje", "14:30"), ("shaam 5", "17:00"), ("subah 10", "10:00"), ("lagbhag 11 baje", "11:00")]:
        assert bare_hour(said) == want, said
    assert bare_hour("pata nahi") is None and bare_hour("25,000") is None


# ---- Corrections said any way; a number we can't place is asked about, never added up -------------
_TWO = "SBI se call aaya, KYC ke naam pe link bheja. 2 baje 25,000 kat gaye, phir 2:10 pe 20,000."


def _fix(said: str):
    from app.dialogue import apply_correction
    case, changed = apply_correction(extract(_TWO), said)
    return [(t.amount, t.time) for t in case.transactions], changed, case.pending_fix


def test_corrections_said_many_ways():
    second_22 = [(25000, "14:00"), (22000, "14:10")]
    for said in ["dusra wala 22,000 tha", "second payment 22,000 tha", "20 nahi 22 hazaar", "bees hazaar nahi baais hazaar",
                 "बीस हज़ार नहीं बाईस हज़ार था", "the second one was 22000", "20000 ko 22000 kar do",
                 "nahi, 20,000 wala galat hai, woh 22,000 tha", "20,000 ki jagah 22,000", "20,000 mein bhi 22,000 the"]:
        assert _fix(said)[0] == second_22, said
    assert _fix("pehla 24,000 tha")[0] == [(24000, "14:00"), (20000, "14:10")]
    assert _fix("time galat hai, pehla 1:50 pe tha")[0] == [(25000, "13:50"), (20000, "14:10")]
    assert _fix("dusra 2:30 baje")[0] == [(25000, "14:00"), (20000, "14:30")]
    assert _fix("ek hi payment tha, 25,000")[0] == [(25000, "14:00")]
    assert _fix("25,000 wala nahi hua tha")[0] == [(20000, "14:10")]
    assert _fix("dusra wala hua hi nahi")[0] == [(25000, "14:00")]
    assert _fix("ek aur payment tha 5,000 ka")[0][-1] == (5000, None)        # said 'ek aur': added


def test_unplaced_number_is_asked_about_not_added():
    payments, changed, pending = _fix("22,000 tha")
    assert payments == [(25000, "14:00"), (20000, "14:10")] and not changed and pending == {"amount": 22000, "time": None}
    payments, changed, pending = _fix("1:50 tha")
    assert not changed and pending == {"amount": None, "time": "13:50"}
    # the web app: the question comes back, then 'dusra' answers it
    case = extract(_TWO).model_dump()
    r = client.post("/api/correct", json={"case": case, "text": "22,000 tha"}).json()
    assert "kis payment ki jagah" in r["reply"] and len(r["case"]["transactions"]) == 2
    r = client.post("/api/correct", json={"case": r["case"], "text": "dusra"}).json()
    assert [(t["amount"], t["time"]) for t in r["case"]["transactions"]] == [(25000, "14:00"), (22000, "14:10")]
    r = client.post("/api/correct", json={"case": case, "text": "22,000 tha"}).json()
    r = client.post("/api/correct", json={"case": r["case"], "text": "Alag payment hai"}).json()
    assert [t["amount"] for t in r["case"]["transactions"]] == [25000, 20000, 22000]


def test_fix_in_the_middle_of_a_question():
    from app import chat
    cid = "fix_mid_question"
    chat.reset(cid)
    chat.handle(cid, "hi")
    chat.handle(cid, "SBI se call aaya, KYC ke naam pe link bheja. 25,000 kat gaye, phir 20,000.")
    chat.handle(cid, "haan")                                                   # asks the time of the 25,000
    r = chat.handle(cid, "dusra 22,000 tha")
    assert [t.amount for t in r.case.transactions] == [25000, 22000] and "badal diya" in r.messages[0].text
    r = chat.handle(cid, "18,000 wala 2 baje")                                 # unknown amount: asked, not added
    assert "kis payment ki jagah" in r.messages[-1].text and len(r.case.transactions) == 2
    r = chat.handle(cid, "ek aur payment tha")                                 # 'naya'/'ek aur' does not restart the chat
    assert r.case is not None and len(r.case.transactions) == 3


def test_ai_fallback_cannot_invent_numbers(monkeypatch):
    from app import dialogue, llm
    monkeypatch.setattr(dialogue, "llm_configured", lambda: True)
    monkeypatch.setattr(llm, "understand_fix", lambda payments, said: [{"op": "set_amount", "payment": 2, "amount": 22000}])
    said = "arre woh jo baad mein gaya, uska figure baais hazaar sahi hai"     # rules alone: not understood
    assert _fix(said)[0] == [(25000, "14:00"), (22000, "14:10")]
    monkeypatch.setattr(llm, "understand_fix", lambda payments, said: [{"op": "set_amount", "payment": 2, "amount": 99999}])
    assert _fix("arre woh jo baad mein gaya, galat hai")[0] == [(25000, "14:00"), (20000, "14:10")]  # 99999 never said
    monkeypatch.setattr(llm, "understand_fix", lambda payments, said: [{"op": "add", "amount": 22000}])
    assert len(_fix("uska figure baais hazaar")[0]) == 2                    # no 'ek aur': no new payment



# ---- Regional languages: Bengali, Marathi, Tamil, Kannada, in and out ---------------------------------
def test_regional_languages_whole_complaint():
    from app import chat
    runs = {
        "bn": (["বাংলা", "SBI থেকে কল এল, KYC-র নামে লিংক পাঠাল। দুপুর ২টায় ২৫,০০০ টাকা কেটে গেছে।", "হ্যাঁ",
                "জানি না", "SMS নেই", "হ্যাঁ"], "আপনার অভিযোগ তৈরি", "আর্থিক সাইবার প্রতারণার"),
        "mr": (["मला SBI मधून फोन आला, KYC च्या नावाने लिंक पाठवली. दुपारी 2 वाजता 25,000 रुपये कापले गेले.", "होय",
                "माहित नाही", "SMS नाही", "होय"], "तुमची तक्रार तयार आहे", "सायबर फसवणुकीची तक्रार"),
        "ta": (["தமிழ்", "SBI வங்கியிலிருந்து கால் வந்தது, KYC லிங்க் அனுப்பினார்கள். மதியம் 2 மணிக்கு 25,000 ரூபாய் போயிடுச்சு.",
                "ஆமாம்", "தெரியாது", "SMS இல்லை", "ஆமாம்"], "உங்கள் புகார் தயார்", "சைபர் மோசடியைப் புகார்"),
        "kn": (["ಎಸ್‌ಬಿಐ ಇಂದ ಕರೆ ಬಂತು, KYC ಲಿಂಕ್ ಕಳಿಸಿದರು. ಮಧ್ಯಾಹ್ನ 2 ಗಂಟೆಗೆ 25,000 ರೂಪಾಯಿ ಹೋಯಿತು.", "ಹೌದು", "ಗೊತ್ತಿಲ್ಲ",
                "SMS ಇಲ್ಲ", "ಹೌದು"], "ನಿಮ್ಮ ದೂರು ಸಿದ್ಧವಾಗಿದೆ", "ಸೈಬರ್ ವಂಚನೆಯ"),
    }
    for lang, (msgs, ready, script) in runs.items():
        cid = "regional-" + lang
        chat.reset(cid)
        chat.handle(cid, "hi")
        texts = ""
        for m in msgs:
            r = chat.handle(cid, m)
            texts += " ".join(x.text for x in r.messages)
        assert r.stage == "done" and r.lang == lang, lang
        assert [(t.amount, t.time) for t in r.case.transactions] == [(25000, "14:00")], lang
        assert ready in texts and script in texts, lang                    # pack and 1930 script in their language
        assert "I am reporting a fake KYC fraud" in texts                   # the portal text stays in English


def test_regional_numbers_and_corrections():
    from app.dialogue import apply_correction
    for said in ["দ্বিতীয়টা বাইশ হাজার ছিল", "दुसरे 22,000 होते", "இரண்டாவது இருபத்திரண்டாயிரம்", "ಎರಡನೇದು ಇಪ್ಪತ್ತೆರಡು ಸಾವಿರ"]:
        case = extract("SBI se call aaya. 2 baje 25,000 kat gaye, phir 2:10 pe 20,000.")
        fixed, changed = apply_correction(case, said)
        assert changed and [t.amount for t in fixed.transactions] == [25000, 22000], said
    assert normalise("দুপুর ২টায় ২৫ হাজার টাকা") == "dopahar 2 baje 25000 rupaye"
    assert normalise("do baje") == "2 baje"                                 # also helps Hindi
