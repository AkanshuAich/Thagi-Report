# Thagi Report

**Speak what happened. Get a complete cyber-fraud complaint in two minutes.**

When someone in India loses money to an online or UPI fraud, the bank can freeze the money only if the complaint
reaches the 1930 helpline and cybercrime.gov.in fast, with the right details: amounts, times, the transaction ID
(UTR) and the fraudster's UPI ID or phone number. Victims are in shock, many find forms hard, and the "golden hour"
is lost. In 2025 India saw about 24 lakh financial-fraud complaints and ₹22,495 crore reported lost
(Ministry of Home Affairs, Rajya Sabha reply, Feb 2026).

Thagi Report lets the victim simply **tell the story out loud** in Hindi, English or Hinglish. It understands the
story, reads it back to check it, asks only for what is missing, and prepares:

- a script to read on the **1930** call,
- ready text for **cybercrime.gov.in**,
- an email asking the **bank to freeze** the money,
- a safety **checklist**.

Theme: **Everyday access for all**.

![Laptop](docs/laptop-check.png)

| Speak with Wispr Flow | Check | Complaint ready |
|---|---|---|
| ![](docs/phone-speak.png) | ![](docs/phone-check.png) | ![](docs/phone-ready.png) |

---

## Run it (one command)

```bash
docker compose up --build
```

Open **http://localhost:3000**. No keys and no `.env` file are needed. Press **"Demo kahani chalaaiye"**
(Play a demo story) to see the whole flow.

Have the Wispr Flow app running, click the seal and hold **Ctrl + Win** (Windows) or **Fn** (Mac) to speak.

### Put it online for free (Render)

1. Push this repo to GitHub (public).
2. On [render.com](https://render.com), sign in with GitHub, then **New → Blueprint** and pick the repo. `render.yaml`
   sets up a free Docker web service. No card and no keys are needed.
3. After the first build (about 5 minutes) the app is live at `https://thagi-report.onrender.com` (or similar).

The free instance sleeps after 15 minutes with no visitors and takes about a minute to wake, so open the link once
before a demo. Saved complaints reset when it restarts.

### Run without Docker (for development)

```bash
# backend (port 3000)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 3000

# frontend (port 5173, forwards /api to 3000)
cd frontend
npm install
npm run dev
```

On Windows, double-click `run-dev.cmd`: backend on 8010, app on http://127.0.0.1:5180 (avoids ports 3000, 5173, 8000, 8001).

Tests: `cd backend && pytest -q`

Stress test (60 off-script stories through the real engine and chat): `cd backend && python -m eval.stress`.
It writes `eval/report.md`. The held-out set was written after the bug fixes and never tuned on, so its numbers are the
honest ones to quote.

---

## The voice flow

| Step | The person says | The app says / shows |
|---|---|---|
| 1. Welcome | – | "Ghabraiye mat. Jo hua, apne shabdon mein bataiye." A red bar offers **Call 1930** first. |
| 2. Story (Wispr Flow) | "Mujhe call aaya, bola SBI se hoon, KYC update karna hai. Link kholte hi 12:40 pe 49,999 kat gaye, phir 1:05 pe 20,000 aur." | Live text while they speak. |
| 3. Read-back | "Haan" / "Nahi" / "20,000 nahi, 25,000 tha" | A filled-in complaint slip, spoken aloud: "Aapke saath fake KYC fraud hua. Do payment gaye…  Kya yeh sahi hai?" |
| 4. Missing details | "Uska number 98765 43210 tha" / "Nahi pata" | One question at a time. The UTR comes from the **pasted bank SMS**, never from speech. |
| 5. Complaint ready | – | 1930 script (read aloud, copy, WhatsApp), cybercrime.gov.in fields, bank email, checklist. Saved as `TR-…`. |

### When things go wrong

| Problem | What the app does |
|---|---|
| Noise / too short | "Awaaz saaf nahi aayi…" After two tries: "Phone munh ke paas rakhiye, ya box mein likh dijiye." |
| Nothing arrives | After 15 seconds in the Wispr box: "Shortcut dabakar rakhiye, boliye, phir chhodiye." |
| Misheard words | Bank and app names are matched loosely ("es bee eye" → SBI, "hdfcc" → HDFC). Number words are understood ("bees hazaar" → 20,000, "dedh lakh" → 1,50,000). |
| Mixed languages | Hindi, English and Hinglish all work. Replies follow the language the person mostly used. |
| Another Indian language | "Abhi Hindi ya English mein boliye, jaldi aur bhashayein aa rahi hain." |
| Wrong details | Corrections by voice: "2,000 nahi, 20,000 tha", "SBI nahi, HDFC". Then the slip is read back again. |
| Bad formats | UPI ID must have `@`, phone must be 10 digits starting 6–9, UTR must be 12 digits. Otherwise it asks again. |
| "Nahi yaad", "nahi bolunga" | Treated as "don't know": the app says "Koi baat nahi" and moves on. Two unclear answers to the same question also move on, so a panicking person is never stuck. |
| "Paste kar raha hoon" | Not an error: the app explains where to paste. Pasting into the SMS box is read straight away. |
| Ref number misheard when read aloud | Never guessed: words like "to", "for", "no" are not treated as digits. If fewer than 12 digits are heard, only the Ref number is asked again and read back before it is used. |
| Read-aloud amount does not match | "SMS mein 4,999 rupaye sune, par aapne 49,999 bataya tha. Ek baar phir padhenge?" Nothing is added. |
| Wrong SMS | An SMS for money coming in (salary, refund) is rejected. An SMS whose amount the person never mentioned is not attached silently: the app asks "yeh bhi fraud tha?" first. The same SMS twice is ignored. |
| No internet | The story is saved on the phone (IndexedDB) and sent automatically when the internet returns. |
| OTP / PIN / card number | The app stops the person ("Yeh kisi ko mat bataiye, humein bhi nahi") and removes it from the record. |

---

## Wispr Flow is the voice of Thagi Report

Every step is answered by voice through **Wispr Flow**: the story, "haan / nahi", corrections, the fraudster's
number, even the bank SMS. There is no browser speech recognition.

1. **Wispr Flow app (main path).** The person clicks the Wispr Flow seal (or the box), holds their Wispr Flow
   shortcut and speaks:
   - Windows: **Ctrl + Win**
   - Mac: **Fn**
   - Android: tap the box, then the **Flow bubble**, speak, tap ✓

   Wispr Flow turns panicked, mixed Hindi-English speech into clean text (fillers removed, self-corrections fixed)
   and writes it into the box. Thagi Report spots that a dictation has landed, marks it "Wispr Flow" in the
   conversation and sends it on by itself. Nobody has to type or press Send.
2. **Wispr Flow API (optional).** If `WISPR_API_KEY` is set, a "Record with Wispr API" button records 16 kHz WAV
   in the browser and sends it to the Wispr Flow API with a `dictionary_context` of bank names, UPI handles and
   fraud terms (`GET /api/vocabulary`).
3. **Typing** still works for anyone without Wispr Flow.

If you set your own Wispr Flow shortcut (for example holding **Caps Lock**), use that instead.

**One-time Wispr Flow setup:** sign in to the Wispr Flow app, choose **Hinglish** as the language, and add words like
SBI, HDFC Bank, PhonePe, Google Pay, Paytm, UPI, UTR, OTP, KYC, @ybl, @okaxis, 1930 to Wispr Flow's Dictionary.
The full list is at `GET /api/vocabulary`.

Our own voice replies use the browser's text-to-speech and are always shown as text too. When the Wispr shortcut
is pressed, the app stops talking so Wispr Flow only hears the person.

## One chat number: check a call, or report a fraud (`/chat`)

The Thagi Report chat number (WhatsApp in production) does two jobs, both by speaking:

| Moment | What the person sends | What comes back |
| --- | --- | --- |
| **Still on a suspicious call** | "CBI officer bol raha hai, video call pe hoon, paise transfer karo" | 🔴 scam / 🟠 suspicious / 🟢 no known signs, the reason in one line, and what to do now |
| **Money already gone** (minutes or days later) | The story, corrections, the forwarded bank SMS | The same read-back, matching and complaint pack as the app, sent as chat messages |
| **Coming back later** | "Ab kya karun?" | The next steps for their saved complaint |

- **The scam check** (`app/scam_check.py`) is rule-based on purpose, so every verdict comes with its reason. It knows digital arrest,
  OTP/PIN requests, remote-access apps, "scan to receive money", fake KYC, courier, job/task, investment, electricity bill,
  lottery and fake family emergencies. A possible real emergency is never called a scam outright.
- **If money has already gone**, the same message moves straight into the complaint, so nothing is typed twice.
- **The chat** (`app/chat.py`) keeps its place per phone number in SQLite and reuses the app's engine: extraction,
  corrections, missing details, SMS matching and the complaint pack.
- **For production**, `/api/chat/inbound` takes `From` and `Body` like a WhatsApp Business API provider's webhook and returns
  the replies. The `/chat` page shows the same flow on a phone screen for the demo.

**Hands-free and voice everywhere**

- Every choice can be said: "pehla wala", "doosra", "haan", "nahi pata", "SMS nahi hai". Hindi voice typing in Devanagari works too.
- Before the pack is made, the numbers are read back once: "15,000 rupaye, 9:00 pm, UTR ke aakhri 4 ank 7 6 0 1. Sahi hai?"
- Tap 🎙 once for hands-free: replies are read out and the next answer is heard, with no typing or tapping.
- **1930 co-pilot:** say "call shuru" during the call; the chat reads the script one line at a time ("agla", "dobara", "ruko")
  and saves the acknowledgement number the person says at the end. The app's call helper takes the same spoken commands.

**Never stuck**

- A rant, "paise kat gaye bas" or a story with no details goes straight to one question at a time.
- Two misses on a question skip it; another Indian language gets a kind "Hindi ya English mein boliye" and keeps its place.
- No internet: the app and chat still show a basic 1930 script and a call button. If copying is blocked, the text downloads.
- Every key reply carries the safety line: we never ask for money, an OTP or a PIN, and "recovery" fees are a second fraud.

**Every report helps the next person, without blacklisting anyone** (`app/number_reports.py`)

- After a scam check with a number in it, the chat prepares a **Chakshu** report (Sanchar Saathi) for the person to file in
  their own name: medium, closest category, number, time and a short description, with the link. Nothing is filed for them.
- A number gets a warning only after **3 different people over at least 2 days** report it with proof (a forwarded message or a
  finished complaint). Typed-only reports never count; one person counts once; at most 3 new numbers per person a day;
  a burst from brand-new reporters within an hour is held.
- 1930, emergency, toll-free and short numbers are never tagged. Messaging from the reported number itself pauses its warning.
- The warning always says it is not verified and that numbers can be spoofed. Numbers and reporters are stored only as salted
  hashes, deleted after 90 days, and there is no public lookup list. Demo data: `9812345670` has two older reports
  (switch off with `DEMO_SEED=0`).

**Bank fraud lines** (`app/bank_directory.py`): the fraud helpline and, where published, the email for 9 banks, each copied
from the bank's own website with the source link. Unknown banks get "the number on the back of your debit card".

The app also shows a **golden-hour clock** (how long since the money left) and a **"ready for 1930" meter**
(amount, time, bank, fraudster, UTR), so the person knows what is still missing before they call.

## WhatsApp on a real phone (Meta Cloud API)

The same chat runs on real WhatsApp through Meta's Cloud API (`app/whatsapp_meta.py`). Meta's free test number reaches up
to 5 phone numbers you verify in the dashboard, with normal replies and reply buttons.

1. **Public address.** Deploy on Render, or run locally and open a tunnel: `cloudflared tunnel --url http://127.0.0.1:8010`.
2. **Meta app.** developers.facebook.com > Create app (Business) > add WhatsApp > API Setup. Add your phones as recipients.
3. **Settings.** Copy `.env.example` to `.env` and fill `META_TOKEN`, `META_PHONE_ID`, `META_VERIFY_TOKEN` (a word you pick),
   `META_APP_SECRET`, and `SARVAM_API_KEY` for voice notes. Restart the backend.
4. **Webhook.** In WhatsApp > Configuration, callback URL `https://<address>/api/whatsapp/meta`, verify token = your word,
   then subscribe to the `messages` field.
5. **Check.** Open `https://<address>/api/whatsapp/status`, then send "hi" from a verified phone.

What it does: text and voice notes in (voice notes are transcribed and echoed back as "Humne suna"), every reply out, the chat's
choices as WhatsApp reply buttons, forwarded messages marked as proof for number reports, signature check when the app secret
is set, and each message handled once even when Meta resends it. The temporary token lasts 24 hours; a System User token
does not expire.

### Live WhatsApp screen (`/live`)

For showing the real chat on a big screen without switching to the phone: open `http://localhost:5180/live` (or the
backend's own address) on the computer running Thagi Report, then chat from the phone. Each message in, each reply out
and the complaint as it fills in (amount, time, bank, UTR, fraudster details, then the pack) appear within a second,
pushed by server-sent events (`/api/whatsapp/live/stream`, with `/api/whatsapp/live?since=N` polling as a fallback).
Replies WhatsApp refused (for example an expired token) are marked "Not delivered". Kept in memory only, the sender
shown as the last 4 digits, OTPs and PINs removed. These endpoints refuse requests that come through the Cloudflare
tunnel, so the public link never shows anyone's chat (`LIVE_VIEW_PUBLIC=1` lifts this, for a hosted demo).
"Clear screen" empties it before a fresh demo.

## Finding the right bank SMS (nobody reads out a 12-digit number)

The person does not have to find "the right SMS". They paste, share or forward a few recent ones, and the
**matcher** (`backend/app/sms_match.py`) picks the right one for each payment they described:

1. Keeps only **money-out** messages. OTPs, salary or refund credits and ads are skipped.
2. Keeps the **bank they named**. When the sender name is known, a registered bank sender such as
   `AX-SBIUPI-T` (TRAI's DLT header with a T/S suffix) scores higher, and a "bank" SMS from a plain mobile
   number is flagged as suspicious.
3. Matches the **amount** exactly (or flags "slightly different") and the **time** they told us.
4. Reads the result back: *"2 SMS mil gaye: 49,999 rupaye, UTR …7601; 20,000 rupaye 1:05 pm pe, UTR …9128. Kya yeh
   sahi hain?"* Nothing is added until the person says **haan**. A money-out SMS that matches nothing is offered
   as "was this fraud too?".

Four ways to get the SMS in:

| Who | How |
|---|---|
| Anyone who cannot copy, paste or forward | **Read the SMS out loud.** What we hear is checked against the amount, bank and time told earlier. The Ref number is read back in groups ("4335 1288 7601. Sahi hai?"). If it was not heard as 12 digits, only those 12 digits are asked again, four at a time, in Hindi or English ("chaar teen teen paanch…") |
| Smartphone, in the web app | Paste one or many SMS into the box (read as soon as it lands) |
| Android, app added to home screen | Long-press the bank SMS → **Share** → Thagi Report. The app reopens where the person left off and matches it (PWA share target, `/share`) |
| Keypad phone | **Forward** recent bank SMS to our number; the SMS provider's webhook posts them to `/api/sms/inbound` |

![Matcher](docs/sms-match.png)

## Keypad phone: no internet, no app, no helper

Open **http://localhost:3000/phone** for the demo.

1. **Missed call** to one number (free for the caller).
2. **We call back.** The person tells the story by voice.
3. The line reads it back: **press 1** if right, **2** to correct by voice.
4. Missing details by voice; **#** for "don't know".
5. "Can you forward an SMS? **Press 1.** If not, **press 2** and read it out loud."
   - Forward: the matcher finds the right ones among everything forwarded and reads them back; **press 1**.
   - Read aloud: the person reads the bank SMS on their screen. The line repeats the amount and Ref number;
     if a digit was missed it asks for just the 12 digits again, reads them back, and the person **presses 1**.
6. The complaint comes back as **SMS**: complaint number, amounts with UTRs, and safety steps (block card/UPI,
   never share OTP, recovery-fee calls are fraud too).

The demo drives the same backend a real voice/SMS provider (for example Exotel) would call: `/api/sms/inbound`
for forwarded SMS and `/api/phone/reply` for the reply SMS. The live phone line is the next step after the prototype.

![Keypad phone demo](docs/keypad-phone.png)

### What is and is not possible (researched)

- A **website cannot read SMS** (browsers only allow one special OTP format), so the web app uses paste or Share.
- A **keypad phone cannot be read remotely**, so the caller forwards SMS.
- An **Android app** could read bank SMS on the phone with permission, but Google Play allows this only for listed
  uses (for example "SMS-based money management" or "anti-SMS phishing") after review. Planned, not in the prototype.
- The **Account Aggregator** framework could fetch the exact transaction from the bank with OTP consent, through a
  licensed partner. Planned.

## From "ready" to "reported": filing help today, direct sending later

Even with a script, people slip when they file. So the last step helps them file, and the code is ready for direct
sending once a bank or police partner allows it.

| Stage | What happens | Status |
| --- | --- | --- |
| 1930 call helper | One line of the script at a time, in big text, with a **Say** button. The phone is on speaker, so the call-taker hears the exact words. | In the prototype |
| Fill the portal with me | The complaint split into the cybercrime.gov.in form's boxes, in the form's order (`/api/complaints/{id}/portal`). Copy, paste, Next. Missing values say what to do ("find the UPI Ref No in the bank SMS"). The person logs in and types the OTP themselves. | In the prototype |
| Structured complaint data | `thagi.intake/v1` JSON (`/api/complaints/{id}/intake.json`): incident, transactions with UTRs, suspect, description, and checks such as "read-back confirmed by the person". | In the prototype |
| Bank partner | `bank_email` channel: sends the freeze email plus the JSON to a partner bank's fraud desk. Switched on by `SMTP_HOST` and `BANK_FRAUD_EMAIL`. | Ready, needs a pilot bank |
| Reporting partner API | `partner_api` channel: posts the JSON to an approved intake API (a bank, or a state 1930 desk). Switched on by `PARTNER_API_URL`. | Ready, needs an approved partner |
| Direct to 1930 / NCRP | I4C already links banks to its fraud system by real-time API, and big complaints become e-Zero FIRs automatically. A third-party app needs I4C / MHA approval for that. | Future |

Every send needs the person's tick, is written to an audit log (`/api/complaints/{id}/deliveries`, with the time of
consent), and is limited per channel, because a wrong complaint can freeze an innocent person's account. If a send
fails, the person is told to file on 1930 and the portal themselves.

## Understanding the story

The backend uses its own **rule-based extractor** (`backend/app/extractor.py`). It needs no API key and never
invents numbers. It finds the fraud type, every payment and its time, the bank, the UPI app and the fraudster's
phone, UPI ID, links and apps. An optional LLM (`LLM_API_KEY`, any OpenAI-compatible endpoint) can improve the
fraud-type label and read corrections the rules miss. Amounts and IDs always come from rules plus the person's confirmation.

**Corrections, said any way.** "dusra wala 22,000 tha", "the second one was 22000", "bees hazaar nahi baais hazaar",
"बीस हज़ार नहीं बाईस हज़ार", "pehla 1:50 pe tha", "25,000 wala nahi hua tha", "ek hi payment tha" and corrections said
in the middle of another question are all understood by the rules. A number that could belong to more than one payment
is never added up: the bot asks "22,000 kis payment ki jagah hai?" with tap buttons, and adds a new payment only when
the person says so ("ek aur", "alag payment"). With `LLM_API_KEY` set, sentences the rules still miss go to the model,
which may only propose edits using numbers and times the person actually said; the person confirms the new read-back.

---

## Project layout

```
docker-compose.yml   one command, port 3000
Dockerfile           builds React, then runs FastAPI which serves it
.env.example         optional keys only
backend/
  app/main.py        API routes + serves the React build
  app/extractor.py   story → fraud type, payments, times, bank, fraudster details
  app/normalize.py   Hinglish numbers, Devanagari, misheard names, language detection
  app/dialogue.py    read-back, next question, corrections, yes/no
  app/sms_parser.py  exact UTR / amount / receiver from one bank SMS (SBI, HDFC and other formats)
  app/sms_match.py   picks the right SMS from many by bank, sender, amount and time; checks a read-aloud SMS
  app/spoken.py      understands an SMS read aloud: digit words, "double eight", amounts in words
  app/outputs.py     1930 script, portal draft, bank email, checklist
  app/portal.py      portal form steps and structured complaint data (thagi.intake/v1)
  app/channels.py    where a complaint can be sent: manual, partner bank email, partner API
  app/scam_check.py  'Kya yeh thagi hai?': scam patterns, verdict, reason and what to do
  app/chat.py        the chat number: menu, scam check, full complaint by chat, read-back, 1930 co-pilot
  app/number_reports.py  reports on a fraudster's number, with guards against fake reports
  app/bank_directory.py  bank fraud helplines and emails, each with its official source
  app/whatsapp_meta.py   WhatsApp Cloud API: webhook, voice notes, reply buttons, sending
  app/live.py            Live WhatsApp screen: messages and complaint state, kept in memory for /live
  app/stt.py         voice-note transcription (Sarvam AI, or the Wispr Flow API with ffmpeg)
  app/safety.py      blocks and scrubs OTP / PIN / card numbers
  app/validators.py  UPI, phone, UTR checks
  app/stt_wispr.py   optional Wispr Flow API call ("key not set" without a key)
  app/llm.py         optional LLM label helper
  app/db.py          SQLite list of prepared complaints
  tests/             pytest for the whole flow
  eval/              stress test: 60 off-script stories (stories.py), runner (stress.py), report.md
frontend/src/
  App.jsx            the four-step flow
  PhoneDemo.jsx      keypad phone demo (/phone): missed call, keypad, forwarding SMS, reply SMS
  ChatDemo.jsx       chat number demo (/chat): scam check and full complaint by chat on a phone screen
  flowStore.js       resumes a complaint after sharing an SMS from the Messages app
  components/        WisprInput (voice box), MatchCards (SMS found), SummarySlip, ComplaintPack,
                     CallHelper, PortalSteps, SendDirect, GoldenHour (clock + meter), History
  voice/             recorder (16 kHz WAV for the Wispr Flow API), text-to-speech, hands-free listening
  offlineQueue.js    saves the story while offline
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Which engines are active |
| GET | `/api/vocabulary` | Words for Wispr Flow's dictionary |
| POST | `/api/transcribe` | Wispr Flow API (503 "key_not_set" without a key) |
| POST | `/api/analyze` | Story → case + read-back |
| POST | `/api/intent` | "haan" / "nahi" |
| POST | `/api/confirm` | Confirm the read-back |
| POST | `/api/correct` | Spoken correction |
| POST | `/api/answer` | Answer one missing question |
| POST | `/api/sms` | Add a pasted bank SMS |
| POST | `/api/sms/match` | Many SMS (pasted, shared or forwarded) → the right one per payment |
| POST | `/api/sms/match` with `spoken: true` | One SMS read out loud → checked against the story |
| POST | `/api/sms/utr` | Just the 12 Ref number digits, spoken (Hindi or English digit words, "double", groups) |
| POST | `/api/sms/confirm` | Attach the SMS the person confirmed |
| POST | `/api/sms/inbound` | Webhook: SMS forwarded from a keypad phone (`From`, `Body`) |
| POST | `/api/phone/reply` | The reply SMS for a keypad phone (each under 160 characters) |
| POST | `/api/complaint` | Build and save the complaint pack |
| GET | `/api/complaints` | Past complaints |
| GET | `/api/complaints/{id}/portal` | The portal form's fields, in order, for "fill the portal with me" |
| GET | `/api/complaints/{id}/intake.json` | Structured complaint data (`thagi.intake/v1`), as a download |
| GET | `/api/channels` | Where a complaint can be sent, and which are switched on |
| POST | `/api/complaints/{id}/send` | Send to a channel (`{"channel": "partner_api", "consent": true}`) |
| GET | `/api/complaints/{id}/deliveries` | Audit log of sends |
| POST | `/api/scam-check` | "Kya yeh thagi hai?": level, reasons, what to do, and whether money already went |
| POST | `/api/chat` | One chat message (`{"chat_id", "text", "forwarded"}`); returns the replies and where the chat stands |
| POST | `/api/chat/reset` | Start a chat over |
| POST | `/api/chat/inbound` | Webhook shape for a WhatsApp Business API provider (`From`, `Body`) |
| GET | `/api/whatsapp/meta` | Meta's webhook verification (`hub.challenge`) |
| POST | `/api/whatsapp/meta` | Meta Cloud API webhook: text, voice notes, button taps |
| GET | `/api/whatsapp/status` | Setup check: which settings are present, recent events (no message text) |
| GET | `/api/whatsapp/live?since=N` | Live screen: WhatsApp messages in and out, and the complaint state, after item N (this computer only) |
| GET | `/api/whatsapp/live/stream` | The same as server-sent events, pushed as they happen |
| POST | `/api/whatsapp/live/clear` | Empty the live screen |

Interactive docs: http://localhost:3000/docs

## Limits of this prototype

- It **prepares** the complaint and walks the person through filing it. Submitting to 1930 and cybercrime.gov.in is
  still done by the person (there is no public API for outside apps). Direct sending works only for partner channels
  that are switched on.
- Speech works best in Hindi, English and Hinglish. Other Indian languages are the next step (e.g. BHASHINI).
- It never asks for, stores or repeats an OTP, PIN, CVV or password.
