import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import WisprInput from "./components/WisprInput.jsx";
import { DEMO_PHONE_INBOX, DEMO_STORIES, UI } from "./content.js";
import { speak, stopSpeaking } from "./voice/speak.js";

/**
 * Keypad phone demo: no internet, no app, no helper.
 * 1. Missed call to our number (free for the caller)  2. We call back
 * 3. They tell the story by voice  4. Keypad 1 / 2 to confirm
 * 5. They forward their recent bank SMS; we find the right one  6. The complaint comes back by SMS.
 * Every step uses the same backend as the app; a real SMS/voice provider would call the same endpoints.
 */
const LINE = "1800 309 1930";

// How a person might read an SMS aloud: words, pauses, and (in the demo) one digit of the Ref number missed
function readAloudDemo(m) {
  if (!m) return "";
  return m.body.includes("49999")
    ? "Dear UPI user, A C X 4521 debited by 49,999 on date 28 Nov 26, trf to KYC help, ref no 4335 1288 760, SBI"
    : "SBI, rupees 20,000 debited from A C XX4521 on 28-11-26 13:05 to VPA kyc help, UPI ref no 4335 1300 9128";
}
const CALLER = "9876500001";
const ui = UI.hi;

export default function PhoneDemo() {
  const [screen, setScreen] = useState("home"); // home | dialing | missed | incoming | call | inbox | ended
  const [subtitle, setSubtitle] = useState("");
  const [awaiting, setAwaiting] = useState(null); // story | confirm | answer | forward | sms_confirm
  const [kase, setKase] = useState(null);
  const [question, setQuestion] = useState(null);
  const [inbox, setInbox] = useState(DEMO_PHONE_INBOX.map((m) => ({ ...m, picked: false })));
  const [received, setReceived] = useState([]);
  const [found, setFound] = useState(null);
  const [utr, setUtr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [transcript, setTranscript] = useState([]);
  const [seconds, setSeconds] = useState(0);
  const lastLine = useRef("");
  const timer = useRef(null);

  useEffect(() => {
    if (["call", "inbox", "reading"].includes(screen)) {
      timer.current = setInterval(() => setSeconds((s) => s + 1), 1000);
      return () => clearInterval(timer.current);
    }
    return undefined;
  }, [["call", "inbox", "reading"].includes(screen)]);

  function ivr(text) {
    lastLine.current = text;
    setSubtitle(text);
    setTranscript((t) => [...t, { who: "line", text }]);
    speak(text, "hi");
  }

  async function step(fn) {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      ivr("Network mein dikkat hai. Thodi der mein phir koshish kijiye.");
    } finally {
      setBusy(false);
    }
  }

  // ---- call set-up ----
  function pressGreen() {
    if (screen === "home") {
      setScreen("dialing");
      setTimeout(() => setScreen("missed"), 1600);
      setTimeout(() => setScreen("incoming"), 3200);
    } else if (screen === "incoming") {
      setScreen("call");
      setSeconds(0);
      setAwaiting("story");
      ivr("Namaste, Thagi Report. Ghabraiye mat. Jo hua, apne shabdon mein bataiye. Kab hua, kitne paise gaye, kis bank se.");
    }
  }

  function pressRed() {
    stopSpeaking();
    if (["call", "inbox", "reading"].includes(screen)) {
      setScreen("ended");
      setAwaiting(null);
    } else {
      reset();
    }
  }

  function reset() {
    stopSpeaking();
    setScreen("home");
    setSubtitle("");
    setAwaiting(null);
    setKase(null);
    setQuestion(null);
    setFound(null);
    setUtr(null);
    setReceived([]);
    setTranscript([]);
    setInbox(DEMO_PHONE_INBOX.map((m) => ({ ...m, picked: false })));
  }

  // ---- what happens after each answer ----
  async function route(r) {
    setKase(r.case);
    const q = r.next_question;
    setQuestion(q || null);
    if (!q && r.status === "ok") return finish(r.case);
    if (q?.input === "sms") return askSms(r.case);
    ivr(`${r.reply.replace(/ Nahi pata to 'nahi pata' boliye\./, "")} Na pata ho to boliye "nahi pata", ya hash (#) dabaiye.`);
    setAwaiting("answer");
  }

  function askSms() {
    ivr("Ab bank ka SMS chahiye. SMS forward karna aata hai to 1 dabaiye. Nahi aata to 2 dabaiye, aur SMS padh kar sunaiye.");
    setAwaiting("sms_choice");
  }

  // the bank SMS for the next payment still missing a Ref number (what the caller would open on their phone)
  const smsToRead = () => {
    const pending = (kase?.transactions || []).find((t) => t.amount && !t.utr);
    const amt = pending ? pending.amount.toLocaleString("en-IN") : "";
    return DEMO_PHONE_INBOX.find((m) => /debited/i.test(m.body) && m.from.includes("SBI") && (m.body.includes(amt) || m.body.includes(String(pending?.amount)))) || DEMO_PHONE_INBOX[0];
  };

  async function finish(c) {
    const done = await api.complaint(c);
    const { messages } = await api.phoneReply(c, done.id);
    ivr(`Aapki complaint taiyaar hai. Number ${done.id.split("-").pop()}. Poori jaankari SMS par bhej di hai. Ab call kaat kar 1930 par call kijiye.`);
    setAwaiting(null);
    setTimeout(() => {
      setReceived(messages.map((m, i) => ({ from: "TR-THAGI", body: m, time: "Abhi", key: i })));
      setScreen("ended");
    }, 4500);
  }

  // ---- the caller speaks ----
  function onSpeak(text) {
    stopSpeaking();
    setTranscript((t) => [...t, { who: "caller", text }]);
    if (awaiting === "story") {
      return step(async () => {
        const r = await api.analyze(text, kase, "wispr_app", "hi");
        if (r.status !== "ok" && r.status !== "sensitive") return ivr(r.reply);
        setKase(r.case);
        ivr(`${r.summary} Sahi hai to 1 dabaiye. Kuch galat hai to 2 dabaiye.`);
        setAwaiting("confirm");
      });
    }
    if (awaiting === "confirm") {
      return step(async () => {
        const r = await api.correct(kase, text);
        setKase(r.case);
        ivr(`${r.reply.replace(/Kya yeh sahi hai\?/, "")} Sahi hai to 1 dabaiye. Galat ho to 2.`);
      });
    }
    if (awaiting === "answer" && question) {
      return step(async () => route(await api.answer(kase, question.field, text)));
    }
    if (awaiting === "sms_read") {
      return step(async () => {
        const r = await api.smsMatch(kase, text, null, true);
        if (!r.matches.length) return ivr(`${r.reply} SMS nahi hai to hash (#) dabaiye.`);
        setFound(r);
        if (r.matches[0].needs_utr) {
          ivr(r.reply);
          setAwaiting("utr_digits");
        } else {
          ivr(`${r.reply.replace(/Kya yeh sahi hai\?$/, "")} Sahi hai to 1 dabaiye, nahi to 2.`);
          setAwaiting("sms_confirm");
        }
      });
    }
    if (awaiting === "utr_digits") {
      return step(async () => {
        const r = await api.smsUtr(kase, text);
        if (!r.ok) return ivr(r.reply);
        setUtr(r.utr);
        ivr(`${r.reply.replace(/Sahi hai\?$/, "")} Sahi hai to 1 dabaiye, nahi to 2.`);
        setAwaiting("utr_confirm");
      });
    }
    return undefined;
  }

  // ---- keypad ----
  function pressKey(k) {
    if (!["call", "inbox", "reading"].includes(screen)) return;
    if (k === "0") return ivr(lastLine.current);
    if (awaiting === "confirm") {
      if (k === "1") return step(async () => route(await api.confirm(kase)));
      if (k === "2") return ivr("Boliye kya badalna hai. Jaise: 20 hazaar nahi, 25 hazaar tha.");
    }
    if (awaiting === "answer" && k === "#") return step(async () => route(await api.answer(kase, question.field, "nahi pata")));
    if (awaiting === "sms_choice") {
      if (k === "1") {
        ivr("Apne bank ke haal ke 3 ya 4 SMS is number par forward kijiye. Sahi wala hum khud dhoondh lenge. Call chalu rahegi.");
        setAwaiting("forward");
        return setTimeout(() => setScreen("inbox"), 600);
      }
      if (k === "2") {
        ivr("Theek hai. Bank ka SMS kholiye aur poora padh kar sunaiye. Rakam aur Ref number dheere-dheere padhiye.");
        setAwaiting("sms_read");
        return setTimeout(() => setScreen("reading"), 600);
      }
    }
    if (awaiting === "utr_confirm") {
      if (k === "1") {
        return step(async () => {
          const m = found.matches[0];
          const r = await api.smsConfirm(kase, [{ sms: m.sms, txn_index: m.txn_index, utr }]);
          setFound(null);
          setUtr(null);
          setScreen("call");
          await route(r);
        });
      }
      if (k === "2") {
        setUtr(null);
        setAwaiting("utr_digits");
        return ivr("Theek hai. Ref number ke 12 ank phir se, chaar-chaar karke boliye.");
      }
    }
    if ((awaiting === "sms_read" || awaiting === "utr_digits") && k === "#") {
      setScreen("call");
      return step(async () => route(await api.answer(kase, "utr", "nahi pata")));
    }
    if (awaiting === "sms_confirm") {
      if (k === "1") {
        return step(async () => {
          const list = found.matches.length ? found.matches : found.extras;
          const r = await api.smsConfirm(kase, list.map((m) => ({ sms: m.sms, txn_index: m.txn_index ?? null })));
          setFound(null);
          setScreen("call");
          await route(r);
        });
      }
      if (k === "2") {
        setFound(null);
        return askSms();
      }
    }
    if (awaiting === "forward" && k === "#") return step(async () => route(await api.answer(kase, "utr", "nahi pata")));
    return undefined;
  }

  // ---- forwarding SMS from the phone's inbox ----
  function forwardPicked() {
    const picked = inbox.filter((m) => m.picked);
    if (!picked.length) return;
    step(async () => {
      for (const m of picked) await api.smsInbound(CALLER, m.body);   // what the SMS provider's webhook would do
      setInbox(inbox.map((m) => ({ ...m, picked: false, sent: m.sent || m.picked })));
      setScreen("call");
      setTranscript((t) => [...t, { who: "caller", text: `(${picked.length} SMS forward kiye)` }]);
      const r = await api.smsMatch(kase, null, CALLER);
      if (r.matches.length || r.extras.length) {
        setFound(r);
        ivr(`${r.reply.replace(/(Kya yeh sahi hain\?|Yahi hai\?)$/, "")} Sahi hai to 1 dabaiye, nahi to 2.`);
        setAwaiting("sms_confirm");
      } else {
        ivr(`${r.reply} SMS nahi hai to hash (#) dabaiye.`);
        setAwaiting("forward");
      }
    });
  }

  const mmss = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const hotKeys = ["confirm", "sms_confirm", "sms_choice", "utr_confirm"].includes(awaiting) ? ["1", "2"]
    : ["answer", "forward", "sms_read", "utr_digits"].includes(awaiting) ? ["#"] : [];
  const speakingNow = ["story", "confirm", "answer", "sms_read", "utr_digits"].includes(awaiting);
  const demoLine =
    awaiting === "story" ? DEMO_STORIES[0].text
      : awaiting === "answer" && question?.field === "fraudster" ? DEMO_STORIES[0].fraudster
      : awaiting === "sms_read" ? readAloudDemo(smsToRead())
      : awaiting === "utr_digits" ? "chaar teen teen paanch, ek do aath aath, saat chhe shunya ek"
      : null;

  return (
    <div className="phone-page">
      <header className="phone-top">
        <div className="brand">
          <img src="/icon.svg" alt="" width="34" height="34" />
          <div>
            <h1>Thagi Report on a keypad phone</h1>
            <p className="muted">No internet, no app, no helper. Just a missed call.</p>
          </div>
        </div>
        <a className="btn btn--line btn--small" href="/">Smartphone app</a>
      </header>

      <main className="phone-layout">
        {/* the phone */}
        <div className="handset" aria-label="Keypad phone">
          <div className="handset__screen">
            <div className="handset__bar"><span>4G ▂▄▆</span><span>{["call", "inbox", "reading"].includes(screen) ? mmss : "12:52"}</span><span>▮▮▮▯</span></div>

            {screen === "home" && (
              <div className="hs hs--center">
                <p className="hs__big">{LINE}</p>
                <p>Green button dabaiye.<br />Missed call free hai.</p>
              </div>
            )}
            {screen === "dialing" && <div className="hs hs--center"><p>Calling…</p><p className="hs__big">{LINE}</p></div>}
            {screen === "missed" && <div className="hs hs--center"><p>Missed call bheja</p><p className="muted-on-screen">Thagi Report aapko call karega</p></div>}
            {screen === "incoming" && (
              <div className="hs hs--center hs--ring">
                <p>Incoming call</p>
                <p className="hs__big">Thagi Report</p>
                <p>{LINE}</p>
                <p className="muted-on-screen">Green = uthaiye</p>
              </div>
            )}
            {screen === "call" && (
              <div className="hs">
                <p className="hs__who">Thagi Report · {mmss}</p>
                <p className="hs__sub" aria-live="polite">{subtitle}</p>
                {busy && <p className="muted-on-screen">…</p>}
              </div>
            )}
            {screen === "inbox" && (
              <div className="hs hs--inbox">
                <p className="hs__who">Messages: forward to {LINE}</p>
                <ul>
                  {inbox.map((m, i) => (
                    <li key={i}>
                      <label className={m.sent ? "sent" : ""}>
                        <input type="checkbox" checked={m.picked} disabled={m.sent} onChange={() => setInbox(inbox.map((x, j) => (j === i ? { ...x, picked: !x.picked } : x)))} />
                        <span><b>{m.from}</b> {m.time}<br />{m.body.slice(0, 58)}…</span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {screen === "reading" && (
              <div className="hs hs--inbox">
                <p className="hs__who">{smsToRead().from} · {smsToRead().time}</p>
                <p className="hs__sms">{smsToRead().body}</p>
                <p className="muted-on-screen">Call chalu hai. Yeh SMS padh kar sunaiye.</p>
                {subtitle && <p className="hs__line" aria-live="polite">{subtitle}</p>}
              </div>
            )}
            {screen === "ended" && (
              <div className="hs hs--inbox">
                <p className="hs__who">{received.length ? "Naye SMS" : "Call khatam"}</p>
                <ul>
                  {received.map((m) => (
                    <li key={m.key} className="new"><span><b>{m.from}</b> {m.time}<br />{m.body}</span></li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="handset__soft">
            {screen === "inbox" ? (
              <>
                <button type="button" onClick={forwardPicked} disabled={busy || !inbox.some((m) => m.picked)}>Forward</button>
                <button type="button" onClick={() => setScreen("call")}>Back</button>
              </>
            ) : (
              <>
                <button type="button" onClick={() => (screen === "call" ? setScreen("inbox") : null)} disabled={screen !== "call"}>Messages</button>
                <button type="button" onClick={reset}>Reset</button>
              </>
            )}
          </div>
          <div className="handset__calls">
            <button type="button" className="call-btn call-btn--green" onClick={pressGreen} aria-label="Call / answer">✆</button>
            <button type="button" className="call-btn call-btn--red" onClick={pressRed} aria-label="End call"><span>✆</span></button>
          </div>
          <div className="handset__keys">
            {["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"].map((k) => (
              <button key={k} type="button" onClick={() => pressKey(k)} className={hotKeys.includes(k) ? "hot" : ""}>{k}</button>
            ))}
          </div>
        </div>

        {/* the caller's voice + what is happening */}
        <section className="phone-side">
          <div className="panel-card">
            <h2>{speakingNow ? "Call par boliye" : "Kaise kaam karta hai"}</h2>
            {speakingNow ? (
              <>
                <p className="muted">Asli line par yeh call ki awaaz hogi. Demo mein yahan boliye.</p>
                <WisprInput ui={ui} lang="hi" mode={awaiting === "story" ? "story" : "gaps"} wisprApi={false} onSubmit={onSpeak} busy={busy} onStatus={() => {}} />
                {demoLine && <button type="button" className="btn btn--line btn--small" onClick={() => onSpeak(demoLine)} disabled={busy}>Demo: “{demoLine.slice(0, 48)}{demoLine.length > 48 ? "…" : ""}”</button>}
              </>
            ) : (
              <ol className="pipeline pipeline--single">
                <li><strong>Missed call</strong><span>Free. Kisi app ya internet ki zaroorat nahi.</span></li>
                <li><strong>Hum call karte hain</strong><span>Victim apni baat boli mein batata hai.</span></li>
                <li><strong>1 ya 2 dabaiye</strong><span>Jo samjha, woh padh kar sunaya jaata hai. Keypad se haan ya na.</span></li>
                <li><strong>SMS forward kijiye, ya padh kar sunaiye</strong><span>Forward: sahi SMS hum khud dhoondhte hain. Padh kar: jo suna, woh pehle batayi rakam aur bank se milate hain; Ref number saaf na ho to sirf 12 ank dobara poochte hain.</span></li>
                <li><strong>Complaint SMS par</strong><span>Complaint number, UTR aur 1930 ke liye zaroori baatein.</span></li>
              </ol>
            )}
          </div>

          {transcript.length > 0 && (
            <div className="panel-card">
              <h2>Call ki baatcheet</h2>
              <ol className="log log--plain">
                {transcript.map((m, i) => (
                  <li key={i} className={`msg ${m.who === "line" ? "msg--app" : "msg--you"}`}>
                    <span className="msg__who">{m.who === "line" ? "Thagi Report" : "Caller"}</span>
                    <span className="msg__text">{m.text}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
