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
    assert detect_language("ನನಗೆ ಕರೆ ಬಂತು") == "other"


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
    assert client.post("/api/analyze", json={"text": "ನನಗೆ ಕರೆ ಬಂತು ಹಣ ಹೋಯಿತು"}).json()["status"] == "other_language"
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
