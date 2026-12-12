import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { DEMO_PHONE_INBOX } from "./content.js";
import { speak, stopSpeaking } from "./voice/speak.js";
import { canListen, listenOnce, stopListening } from "./voice/listen.js";
import { ReadyMeter } from "./components/GoldenHour.jsx";
import { UI } from "./content.js";

/**
 * The Thagi Report chat number (WhatsApp in production), shown on a phone.
 * One number, two jobs: "Kya yeh thagi hai?" while a call is still going on,
 * and the full complaint after money has gone. People speak their messages
 * (voice keyboard) or type; bank SMS are forwarded into the same chat.
 * The server keeps the conversation, so the same flow runs behind a real WhatsApp webhook.
 */
const DEMO_CHECK =
  "Koi CBI officer bol raha hai mera Aadhaar money laundering case mein hai. Video call pe hoon, bol raha hai kisi ko mat batana aur verification ke liye paise transfer karo.";
// a scam SMS from a number that two other people reported earlier (demo data on the server)
const DEMO_SCAM_SMS =
  "Dear customer, aapka bijli connection aaj raat 9:30 baje kat jayega kyunki pichhla bill update nahi hua. Turant is number pe call kare 9812345670";
const DEMO_STORY =
  "Mujhe call aaya, bola SBI se hoon, KYC update karna hai. WhatsApp pe link bheja. Link kholte hi 12:40 pe 49,999 kat gaye, phir 1:05 pe 25,000 aur.";

function newChatId() {
  return "demo-" + Math.random().toString(36).slice(2, 10);
}
function loadChatId() {
  try {
    return localStorage.getItem("thagi-chat-id") || null;
  } catch {
    return null;
  }
}
function saveChatId(id) {
  try {
    localStorage.setItem("thagi-chat-id", id);
  } catch {
    /* private window: a new chat each visit is fine */
  }
}
const plain = (t) => t.replace(/\p{Extended_Pictographic}|\uFE0F|\u20E3/gu, "");

// What to read aloud from one reply: a co-pilot line first, then a warning, then "complaint ready", then the question.
function toSpeak(msgs) {
  const lines = msgs.filter((m) => m.kind === "speak");
  if (lines.length) return lines.map((m) => m.text).join(" ");
  const pick = msgs.find((m) => m.kind === "alert") || msgs.find((m) => m.kind === "done") ||
    [...msgs].reverse().find((m) => m.kind !== "pack");
  return pick ? pick.text : "";
}

// Copy a pack; if the phone blocks copying, download it as a text file instead.
function copyOrDownload(text, name) {
  const save = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  if (!navigator.clipboard) return save();
  navigator.clipboard.writeText(text).catch(save);
}

const clock = () => new Date().toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

export default function ChatDemo() {
  const [chatId, setChatId] = useState(() => loadChatId() || newChatId());
  const [log, setLog] = useState([]); // {who: "bot"|"you", text, kind, level, buttons, forwarded, at}
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState("new");
  const [showInbox, setShowInbox] = useState(false);
  const [picked, setPicked] = useState(() => DEMO_PHONE_INBOX.map(() => false));
  const [voice, setVoice] = useState(true);
  const [handsFree, setHandsFree] = useState(false);
  const [listening, setListening] = useState(false);
  const handsRef = useRef(false);
  const [trace, setTrace] = useState([]);       // what the engine did on the last message
  const [kase, setKase] = useState(null);
  const opened = useRef("");
  const auto = useRef(null);
  const end = useRef(null);
  const box = useRef(null);

  useEffect(() => {
    saveChatId(chatId);
    if (opened.current !== chatId) {
      opened.current = chatId;                   // open each chat once (React runs effects twice in development)
      send("", { silent: true });
    }
    return () => {
      stopSpeaking();
      stopListening();
    };
  }, [chatId]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [log, busy]);

  async function send(message, opts = {}) {
    const body = (message ?? "").trim();
    if (!opts.silent && !body) return;
    clearTimeout(auto.current);
    if (!opts.silent) {
      setLog((l) => [...l, { who: "you", text: body, forwarded: !!opts.forwarded, at: clock() }]);
      setText("");
    }
    setBusy(true);
    try {
      const r = await api.chat(chatId, body, !!opts.forwarded);
      setStage(r.stage);
      if (!opts.silent && r.trace?.length) {
        const said = opts.forwarded ? "Forwarded SMS" : `“${body.length > 48 ? body.slice(0, 48) + "…" : body}”`;
        setTrace((t) => [...t, { said, lines: r.trace }].slice(-4));     // the last few turns, newest at the bottom
      }
      setKase(r.case || null);
      const msgs = (r.messages || []).map((m) => ({ who: "bot", ...m, at: clock() }));
      // a short pause between bubbles reads like a real chat
      for (let i = 0; i < msgs.length; i++) {
        await new Promise((res) => setTimeout(res, i === 0 ? 250 : 450));
        setLog((l) => [...l, msgs[i]]);
      }
      const lang = r.lang || "hi";
      const line = toSpeak(msgs);
      if (handsRef.current) {
        // hands-free: listen only after the reply has been read out, so the app does not hear itself
        const said = line ? speak(plain(line), lang) : Promise.resolve();
        said.then(() => setTimeout(() => hear(lang), 200));
      } else if (voice && line && !opts.silent) {
        speak(plain(line), lang);
      }
    } catch {
      setLog((l) => [...l,
        { who: "bot", text: "Network mein dikkat hai. Aapka message phir bhej dijiye. Paise gaye hain to intezaar mat kijiye, abhi 1930 par call kijiye:", kind: "alert", level: "suspicious", at: clock() },
        { who: "bot", text: "📞 1930 par yeh boliye:\n\nNamaste. Mujhe financial cyber fraud report karna hai. Mere bank account se online thagi mein paise gaye hain. Main rakam, samay aur bank ka naam bata raha hoon. Kripya paise turant freeze karwaiye aur mera acknowledgement number bataiye.", kind: "pack", at: clock() }]);
    } finally {
      setBusy(false);
      box.current?.focus();
    }
  }

  // Hands-free: after each reply is read out, listen for the answer and send it. No keyboard, no taps.
  async function hear(lang) {
    if (!handsRef.current) return;
    setListening(true);
    const said = await listenOnce(lang);
    setListening(false);
    if (!handsRef.current) return;
    if (said) send(said);
    else setTimeout(() => hear(lang), 400);           // silence: keep listening while hands-free is on
  }

  function toggleHandsFree() {
    const on = !handsRef.current;
    handsRef.current = on;
    setHandsFree(on);
    stopSpeaking();
    stopListening();
    setListening(false);
    if (on) speak(plain("Haath-free chalu. Boliye, main sun raha hoon."), "hi").then(() => hear("hi"));
  }

  // A dictation lands as a whole sentence at once: send it after a short quiet moment.
  function onInput(e) {
    const value = e.target.value;
    const ne = e.nativeEvent;
    const burst = (ne.data && ne.data.length >= 3) || ["insertFromPaste", "insertFromDrop"].includes(ne.inputType) || value.length - text.length >= 3;
    setText(value);
    clearTimeout(auto.current);
    if (burst) auto.current = setTimeout(() => send(value), value.split(/\s+/).length > 6 ? 2000 : 1300);
  }

  function onKey(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(text);
    }
  }

  // demo helper: fill the box the way dictation does, so the auto-send path is the real one
  function dictate(sentence) {
    setText(sentence);
    clearTimeout(auto.current);
    auto.current = setTimeout(() => send(sentence), 900);
  }

  function forward() {
    const chosen = DEMO_PHONE_INBOX.filter((_, i) => picked[i]).map((m) => m.body);
    if (!chosen.length) return;
    setShowInbox(false);
    setPicked(DEMO_PHONE_INBOX.map(() => false));
    send(chosen.join("\n\n"), { forwarded: true });
  }

  async function restart() {
    stopSpeaking();
    stopListening();
    try {
      await api.chatReset(chatId);
    } catch {
      /* a new id is enough */
    }
    setLog([]);
    setTrace([]);
    setKase(null);
    setStage("new");
    setChatId(newChatId());
  }

  const last = log.length ? log[log.length - 1] : null;
  const chips = last && last.who === "bot" && !busy ? last.buttons || [] : [];
  const wantsSms = stage === "sms" || stage === "sms_confirm";

  return (
    <div className="phone-page">
      <header className="phone-top">
        <div className="brand">
          <img src="/icon.svg" alt="" width="34" height="34" />
          <div>
            <h1>Thagi Report on chat</h1>
            <p className="muted">One number. Check a suspicious call, or report a fraud. Just speak.</p>
          </div>
        </div>
      </header>

      <main className="phone-layout phone-layout--chat">
        <div className="smart" aria-label="Phone showing the Thagi Report chat">
          <div className="smart__notch" aria-hidden="true" />
          <div className="chat">
            <div className="chat__head">
              <img src="/icon.svg" alt="" width="36" height="36" />
              <div>
                <p className="chat__name">Thagi Report</p>
                <p className="chat__sub">{busy ? "samajh raha hoon…" : listening ? "🎙 sun raha hoon…" : "Hum sun rahe hain"}</p>
              </div>
              <button type="button" className="chat__voice" aria-pressed={voice} onClick={() => { stopSpeaking(); setVoice(!voice); }}
                title={voice ? "Jawab bolkar sunayega" : "Awaaz band"}>{voice ? "🔊" : "🔈"}</button>
            </div>

            <div className="chat__body" aria-live="polite">
              {log.map((m, i) => (
                <div key={i} className={`bub bub--${m.who}${m.kind ? " bub--" + m.kind : ""}${m.level ? " bub--" + m.level : ""}`}>
                  {m.forwarded && <p className="bub__fwd">↪ Forwarded · {m.text.split(/\n\s*\n/).length} SMS</p>}
                  <p className="bub__text">{m.forwarded ? m.text.split(/\n\s*\n/).map((x) => "• " + x.slice(0, 60) + "…").join("\n") : m.text}</p>
                  <p className="bub__meta">
                    {m.who === "bot" && (
                      <>
                        <button type="button" className="bub__act" onClick={() => speak(plain(m.text), "hi")}>Sunaiye</button>
                        {m.kind === "pack" && (
                          <button type="button" className="bub__act" onClick={() => copyOrDownload(m.text.split("\n\n").slice(1).join("\n\n"), "thagi-report.txt")}>Copy</button>
                        )}
                      </>
                    )}
                    <span>{m.at}</span>
                  </p>
                </div>
              ))}
              {busy && <div className="bub bub--bot bub--typing" aria-label="Typing"><span /><span /><span /></div>}
              <div ref={end} />
            </div>

            {chips.length > 0 && (
              <div className="chat__chips">
                {chips.map((b) => (
                  <button type="button" key={b} onClick={() => send(b)}>{b}</button>
                ))}
              </div>
            )}

            {showInbox && (
              <div className="chat__inbox" role="dialog" aria-label="Messages to forward">
                <p className="chat__inbox-title">Bank SMS chuniye aur forward kijiye</p>
                <ul>
                  {DEMO_PHONE_INBOX.map((m, i) => (
                    <li key={i}>
                      <label>
                        <input type="checkbox" checked={picked[i]} onChange={() => setPicked(picked.map((p, j) => (j === i ? !p : p)))} />
                        <span><b>{m.from}</b> · {m.time}<br />{m.body.slice(0, 90)}…</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <div className="row">
                  <button type="button" className="btn btn--small btn--line" onClick={() => setPicked(DEMO_PHONE_INBOX.map(() => true))}>Sab chuniye</button>
                  <button type="button" className="btn btn--small btn--ink" onClick={forward} disabled={!picked.some(Boolean)}>Forward</button>
                </div>
              </div>
            )}

            <div className="chat__compose">
              <button type="button" className={`chat__attach${wantsSms ? " hot" : ""}`} onClick={() => setShowInbox(!showInbox)} title="Bank SMS forward kijiye" aria-label="Forward bank SMS">↪</button>
              <textarea
                ref={box}
                rows={1}
                value={text}
                onChange={onInput}
                onKeyDown={onKey}
                placeholder="Boliye ya likhiye…"
                aria-label="Message"
              />
              {canListen() && (
                <button type="button" className={`chat__mic${handsFree ? " on" : ""}${listening ? " live" : ""}`} onClick={toggleHandsFree}
                  aria-pressed={handsFree} aria-label={handsFree ? "Haath-free band kijiye" : "Haath-free chalu kijiye"}
                  title={handsFree ? "Haath-free chalu hai: bas boliye" : "Haath-free: bina chhuye baat kijiye"}>🎙</button>
              )}
              <button type="button" className="chat__send" onClick={() => send(text)} disabled={!text.trim() || busy} aria-label="Send">➤</button>
            </div>
          </div>
        </div>

        <aside className="phone-side">
          <section className="panel logic" aria-live="polite">
            <h2>How it understood you</h2>
            {trace.length ? (
              trace.map((turn, k) => (
                <div key={k} className="logic__block">
                  <p className="logic__turn">{turn.said}</p>
                  <ol className="logic__list">
                    {turn.lines.map((line, i) => <li key={i}>{line}</li>)}
                  </ol>
                </div>
              ))
            ) : (
              <p className="muted">Send a message. Each step the chat takes shows up here: what it read, what is still missing and why it asks the next question.</p>
            )}
            {kase && (kase.transactions?.length > 0 || kase.victim_bank) && <ReadyMeter kase={kase} ui={UI.en} />}
          </section>
          <section className="panel">
            <h2>Try it</h2>
            <p className="muted">Speak into the message box on the phone, or use these to see each path.</p>
            <div className="demo-actions">
              <button type="button" className="btn btn--line" onClick={() => dictate(DEMO_CHECK)} disabled={busy}>
                <b>Still on a scam call</b><span>"CBI officer… video call… paise transfer karo"</span>
              </button>
              <button type="button" className="btn btn--line" onClick={() => dictate(DEMO_STORY)} disabled={busy}>
                <b>Money already gone</b><span>Tell the story, fix one amount by voice, forward the SMS</span>
              </button>
              <button type="button" className="btn btn--line" onClick={() => setShowInbox(true)} disabled={busy}>
                <b>Forward bank SMS</b><span>Pick from the phone's inbox, OTPs and ads included</span>
              </button>
              <button type="button" className="btn btn--line" onClick={() => send(DEMO_SCAM_SMS, { forwarded: true })} disabled={busy}>
                <b>Forward a scam SMS</b><span>Report the number on Chakshu. Then start a new chat and forward it again: the next person is warned</span>
              </button>
              <button type="button" className="btn btn--line" onClick={() => send("call shuru")} disabled={busy || stage !== "done"}>
                <b>Help me on the 1930 call</b><span>Reads the script one line at a time; say "agla" for the next</span>
              </button>
              <button type="button" className="btn btn--quiet" onClick={restart}>Start a new chat</button>
            </div>
          </section>
          <section className="panel">
            <h2>How it works</h2>
            <ol className="how">
              <li><b>One number</b> saved in the phone, shared on bank SMS alerts and 1930 posters.</li>
              <li><b>Before money goes:</b> describe the call, get <i>scam / suspicious</i> with the reason and what to do now.</li>
              <li><b>After money goes:</b> the story becomes a complete complaint. Read-back, corrections, missing details, bank SMS matched.</li>
              <li><b>Every report helps the next person:</b> a number is flagged only after several different people report it with proof, on different days, and the warning always says it is not verified.</li>
              <li><b>Hands-free:</b> tap 🎙 once. Replies are read out and your answers are heard, including "haan", "doosra" and "agla".</li>
              <li><b>On the 1930 call:</b> the chat reads the script line by line and saves the acknowledgement number you say.</li>
              <li><b>Come back any time:</b> the chat remembers the case. "Ab kya karun?" gives the next steps.</li>
            </ol>
            <p className="muted small">The same engine runs the app, this chat and the keypad line. In production this chat runs on the WhatsApp Business API through an Indian provider (webhook: <code>/api/chat/inbound</code>).</p>
          </section>
        </aside>
      </main>
    </div>
  );
}
