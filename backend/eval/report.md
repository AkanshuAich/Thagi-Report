# Stress test report

60 off-script stories, run in 2.2 s. The person in each chat knows little: they say 'haan' to read-backs, 'nahi pata' to questions and 'SMS nahi hai' to the SMS step.

The first set was used to find and fix bugs. The held-out set was written after the fixes and never tuned on, so its numbers are the honest ones to quote. Fields the first read misses are asked as follow-up questions, so the pack still gets made.

## Held-out set (20 stories, never tuned on)

- Chat finished correctly: **20 of 20**
- Complaints that ended with a pack: **14 of 14** (average 5.8 messages from the person)

| Field (first read of the story) | Correct | Accuracy |
| --- | --- | --- |
| Amount(s) | 12 of 14 | 86% |
| Time | 14 of 14 | 100% |
| Bank | 14 of 14 | 100% |
| Fraud type | 6 of 7 | 86% |
| Fraudster number / UPI | 1 of 1 | 100% |

| Story | Kind | Chat | Turns | Fields missed on first read |
| --- | --- | --- | --- | --- |
| h_kyc_pan | complaint | ok | 4 | type (got {'amounts': [24000], 'time': '13:20', 'bank': 'ICICI Bank', 'type': 'other'}) |
| h_bijli_meter | complaint | ok | 4 | - |
| h_two_lakh_words | complaint | ok | 7 | - |
| h_hotel_rating | complaint | ok | 6 | amounts (got {'amounts': [], 'time': None, 'bank': 'Kotak Mahindra Bank', 'type': 'job_scam'}) |
| h_en_crypto | complaint | ok | 6 | amounts (got {'amounts': [], 'time': None, 'bank': 'SBI', 'type': 'investment_scam'}) |
| h_en_refund_qr | complaint | ok | 4 | - |
| h_gyarah_hazaar | complaint | ok | 4 | - |
| h_upi_phone | complaint | ok | 6 | - |
| h_mother_pension | complaint | ok | 6 | - |
| h_sextortion_en | complaint | ok | 6 | - |
| h_card_otp | complaint | ok | 7 | - |
| h_short_en | complaint | ok | 6 | - |
| h_no_numbers | complaint | ok | 7 | - |
| h_devanagari_job | complaint | ok | 8 | - |
| h_check_digital | check | ok | 1 | - |
| h_check_anydesk | check | ok | 1 | - |
| h_check_job | check | ok | 1 | - |
| h_check_en_kyc | check | ok | 1 | - |
| h_bengali | other_language | ok | 1 | - |
| h_greeting | empty | ok | 1 | - |

## Development set (40 stories, used to fix bugs)

- Chat finished correctly: **40 of 40**
- Complaints that ended with a pack: **32 of 32** (average 5.7 messages from the person)

| Field (first read of the story) | Correct | Accuracy |
| --- | --- | --- |
| Amount(s) | 32 of 32 | 100% |
| Time | 32 of 32 | 100% |
| Bank | 32 of 32 | 100% |
| Fraud type | 18 of 18 | 100% |
| Fraudster number / UPI | 3 of 3 | 100% |

| Story | Kind | Chat | Turns | Fields missed on first read |
| --- | --- | --- | --- | --- |
| kyc_link | complaint | ok | 4 | - |
| electricity_two_payments | complaint | ok | 4 | - |
| job_telegram | complaint | ok | 7 | - |
| dedh_lakh_trading | complaint | ok | 7 | - |
| olx_qr | complaint | ok | 5 | - |
| fifteen_k_short | complaint | ok | 7 | - |
| bare_minimum | complaint | ok | 5 | - |
| sextortion_video | complaint | ok | 5 | - |
| anydesk_customer_care | complaint | ok | 4 | - |
| three_payments | complaint | ok | 5 | - |
| pandrah_hazaar_refund | complaint | ok | 4 | - |
| father_digital_arrest | complaint | ok | 7 | - |
| upi_id_given | complaint | ok | 6 | - |
| phone_given | complaint | ok | 5 | - |
| credit_card_night | complaint | ok | 6 | - |
| instagram_iphone | complaint | ok | 8 | - |
| share_market_rtgs | complaint | ok | 6 | - |
| fake_son_accident | complaint | ok | 5 | - |
| job_two_days | complaint | ok | 7 | - |
| courier_five_rupees | complaint | ok | 5 | - |
| long_ramble | complaint | ok | 4 | - |
| typos | complaint | ok | 6 | - |
| do_hazaar_paanch_sau | complaint | ok | 8 | - |
| screen_share_boi | complaint | ok | 7 | - |
| airtel_job_phone | complaint | ok | 6 | - |
| en_cbi_parcel | complaint | ok | 6 | - |
| en_electricity | complaint | ok | 4 | - |
| en_hacked | complaint | ok | 6 | - |
| en_number_words | complaint | ok | 6 | - |
| en_sms_style | complaint | ok | 5 | - |
| devanagari_kyc | complaint | ok | 4 | - |
| rant_no_details | complaint | ok | 7 | - |
| check_otp_call | check | ok | 1 | - |
| check_lottery | check | ok | 1 | - |
| check_loan_app_threat | check | ok | 1 | - |
| check_electricity_sms | check | ok | 1 | - |
| check_en_iphone | check | ok | 1 | - |
| check_friend_money | check | ok | 1 | - |
| tamil | other_language | ok | 1 | - |
| empty | empty | ok | 1 | - |
