import { useCallback, useEffect, useRef, useState } from "react";
import { api, OfflineError } from "./api.js";
import ComplaintPack from "./components/ComplaintPack.jsx";
import History from "./components/History.jsx";
import MatchCards from "./components/MatchCards.jsx";
import SummarySlip from "./components/SummarySlip.jsx";
import { GoldenHour, ReadyMeter } from "./components/GoldenHour.jsx";
import WisprInput from "./components/WisprInput.jsx";
import { DEMO_INBOX, DEMO_STORIES, LANGUAGES, UI } from "./content.js";
import { clearFlow, loadFlow, saveFlow, takeSharedText } from "./flowStore.js";
import { takePending } from "./offlineQueue.js";
import { setMuted, speak, stopSpeaking } from "./voice/speak.js";

// One core flow: tell → check → fill gaps → complaint ready. Every step is answered by voice through Wispr Flow.
const STEP = { STORY: 0, CHECK: 1, GAPS: 2, READY: 3 };
const MODE = ["story", "check", "gaps", "gaps"];
const looksLikeSms = (t) => /(debited|ref\s*no|utr|rrn|a\/c|inr|rs\.)/i.test(t) && /\d{10,}/.test(t.replace(/\s/g, ""));

// true on a phone-sized screen: the complaint screen then works like an app (action card and composer by the thumb)
function usePhone() {
  const query = "(max-width: 720px)";
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return undefined;
    const on = () => setPhone(mq.matches);
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return phone;
}

export default function App({ startLang = null }) {
  const phone = usePhone();
  const [lang, setLang] = useState("hi");
  const [step, setStep] = useState(STEP.STORY);
  const [kase, setKase] = useState(null);
  const [question, setQuestion] = useState(null);
  const [log, setLog] = useState([{ who: "app", text: UI.hi.welcome }]);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [unclearCount, setUnclearCount] = useState(0);
  const [pack, setPack] = useState(null);
  const [complaintId, setComplaintId] = useState("");
  const [health, setHealth] = useState({ wispr_api: false, llm: false });
  const [mute, setMute] = useState(false);
  const [demo, setDemo] = useState(null);
  const [demoText, setDemoText] = useState("");
  const [sms, setSms] = useState("");
  const [historyKey, setHistoryKey] = useState(0);
  const [found, setFound] = useState(null);            // SMS the matcher picked, waiting for "haan"
  const [dropped, setDropped] = useState([]);           // matches the person said were wrong
  const [utrAsk, setUtrAsk] = useState(null);           // read aloud, Ref number unclear: waiting for its 12 digits
  const [utrHeard, setUtrHeard] = useState(null);       // 12 digits heard, waiting for "haan"
  const misses = useRef({ field: null, count: 0 });     // repeated unclear answers to the same question
  const ui = UI[lang] || UI.hi;
  const greeted = useRef(false);
  const logEnd = useRef(null);
  const kaseRef = useRef(null);
  kaseRef.current = kase;

  useEffect(() => {
    api.health().then(setHealth).catch(() => {});
  }, []);

  // Pick up where the person left off (for example after sharing an SMS from the Messages app)
  const shared = useRef(takeSharedText());
  useEffect(() => {
    const saved = loadFlow();
    if (saved) {
      setLang(saved.lang || "hi");
      setStep(saved.step ?? STEP.STORY);
      setKase(saved.kase || null);
      setQuestion(saved.question || null);
      setLog(saved.log?.length ? saved.log : [{ who: "app", text: UI[saved.lang || "hi"].welcome }]);
      setPack(saved.pack || null);
      setComplaintId(saved.complaintId || "");
      kaseRef.current = saved.kase || null;
    }
    const text = shared.current;
    if (text) {
      if (saved?.step === STEP.GAPS && saved?.question?.input === "sms") setTimeout(() => matchSms(text, saved.kase), 300);
      else setSms(text);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (kase || step !== STEP.STORY) saveFlow({ lang, step, kase, question, log: log.slice(-40), pack, complaintId });
  }, [lang, step, kase, question, log, pack, complaintId]);
  useEffect(() => {
    setMuted(mute);
  }, [mute]);
  useEffect(() => {
    const el = logEnd.current?.parentElement;
    if (el) el.scrollTop = el.scrollHeight;   // keep the newest message in view without moving the page
  }, [log]);
  // a language tapped on the home page: start in it
  useEffect(() => {
    if (startLang?.code) setLang(startLang.code);
  }, [startLang]);
  // on a phone the page is one chat: bring the newest message and the next action into view, like a messaging app
  useEffect(() => {
    if (!phone || log.length < 2) return;                     // the first screen stays at the top
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    requestAnimationFrame(() => window.scrollTo({ top: document.body.scrollHeight, behavior: reduce ? "auto" : "smooth" }));
  }, [phone, log.length, step, question, found, pack]);

  // switching language before anything was said also switches the welcome line
  useEffect(() => {
    setLog((l) => (l.length === 1 && l[0].who === "app" ? [{ who: "app", text: UI[lang].welcome }] : l));
  }, [lang]);

  const say = useCallback((text, l = lang) => {
    if (!text) return;
    setLog((prev) => [...prev, { who: "app", text }]);
    speak(text, l);
  }, [lang]);

  const heard = (text, source) =>
    setLog((prev) => [...prev, { who: "you", text, source, words: text.split(/\s+/).filter(Boolean).length }]);

  // greet out loud once the person first touches the page (browsers block sound before that)
  useEffect(() => {
    const greet = () => {
      if (greeted.current) return;
      greeted.current = true;
      if (!kaseRef.current) speak(UI[lang].welcome, lang);
    };
    window.addEventListener("pointerdown", greet, { once: true });
    return () => window.removeEventListener("pointerdown", greet);
  }, [lang]);

  // send a story that was saved while offline
  useEffect(() => {
    const flush = async () => {
      const pending = await takePending();
      const story = pending.reverse().find((p) => p.path === "/api/analyze");
      if (story) {
        setStatus(UI[lang].backOnline);
        handleStory(story.body.text, story.body.source, true);
      }
    };
    window.addEventListener("online", flush);
    flush();
    return () => window.removeEventListener("online", flush);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function applyResponse(r, nextStep) {
    setKase(r.case);
    setQuestion(r.next_question || null);
    const l = r.case?.language || lang;
    if (l !== lang) setLang(l);
    say(r.reply, l);
    if (nextStep !== undefined) setStep(nextStep);
  }

  async function run(fn) {
    setBusy(true);
    setStatus("");
    try {
      await fn();
    } catch (e) {
      if (e instanceof OfflineError) {
        setStatus(ui.offline);
        speak(ui.offline, lang);
      } else {
        setStatus(e.message);
      }
    } finally {
      setBusy(false);
    }
  }

  // ---- step handlers -------------------------------------------------------
  const handleStory = (text, source, replay = false) =>
    run(async () => {
      if (!replay) heard(text, source);
      const r = await api.analyze(text, kaseRef.current, source, lang);
      if (r.status === "unclear" || r.status === "other_language") {
        const n = unclearCount + 1;
        setUnclearCount(n);
        say(n >= 2 && r.status === "unclear" ? ui.unclearAgain : r.reply, r.case?.language || lang);
        return;
      }
      setUnclearCount(0);
      applyResponse(r, STEP.CHECK);
    });

  // numbers said as words count as details too ("sattar hazaar", "bees hazaar", "fifty thousand")
  const hasDetail = (t) => /\d|@|hazaar|hazar|lakh|sau\b|hundred|thousand|baje|bank|sbi|hdfc|icici|axis|hata|remove/i.test(t);

  const handleCheck = (text, source) =>
    run(async () => {
      heard(text, source);
      const { intent } = await api.intent(text);
      // a plain "haan" confirms; everything else (a plain "nahi" included) goes to the correction logic,
      // which asks "Kya galat hai?" when there is nothing to change
      if (intent === "yes" && !hasDetail(text)) return doConfirm();
      const r = await api.correct(kaseRef.current, text);
      applyResponse(r);
      setFixing(r.status === "unclear");
    });

  async function doConfirm() {
    const r = await api.confirm(kaseRef.current);
    setFixing(false);
    if (r.next_question) applyResponse(r, STEP.GAPS);
    else await finish(r.case, true);
  }
  const confirm = () => run(doConfirm);

  const handleAnswer = (text, source) =>
    run(async () => {
      if (source) heard(text, source);
      if (question?.input === "sms") {
        // 1. Ref number digits were read back: "haan" attaches them, anything else is a new try
        if (utrHeard) {
          const { intent } = await api.intent(text);
          if (intent === "yes") return attachSpoken(utrHeard);
          if (intent === "no" && !/\d/.test(text)) {
            setUtrHeard(null);
            return say(lang === "hi" ? "Theek hai. Ref number ke 12 ank phir se, chaar-chaar karke boliye." : "Okay. Say the 12 digits again, four at a time.");
          }
        }
        // 2. waiting for just the 12 digits of the Ref number
        if (utrAsk || utrHeard) {
          const r = await api.smsUtr(kaseRef.current, text);
          say(r.reply);
          setUtrHeard(r.ok ? r.utr : null);
          return;
        }
        // 3. SMS found: "haan" confirms (or asks for digits if the Ref number was unclear)
        if (found) {
          const { intent } = await api.intent(text);
          if (intent === "yes") {
            const unclear = found.matches.find((m) => m.needs_utr);
            if (unclear) {
              setUtrAsk(unclear);
              return say(lang === "hi" ? "Ab sirf Ref number ke 12 ank, chaar-chaar karke dheere boliye." : "Now say only the 12 digits of the Ref number, four at a time.");
            }
            return doConfirmFound();
          }
          if (intent === "no") {
            setFound(null);
            setDropped([]);
            return say(lang === "hi" ? "Theek hai. SMS phir se bhejiye ya padh kar sunaiye." : "Okay. Send the SMS again or read it out.");
          }
        }
        // 4. pasted SMS go to the matcher; a spoken reading of one SMS goes to the read-aloud matcher
        if (/\d|ref|debit|rupaye|rs\b|rupees/i.test(text)) return doMatch(text, null, source);
        // "paste kar diya": use what is already in the SMS box
        if (sms.trim()) return doMatch(sms);
      }
      const r = await api.answer(kase, question.field, text);
      if (r.status === "unclear") {
        const m = misses.current;
        m.count = m.field === question.field ? m.count + 1 : 1;
        m.field = question.field;
        if (m.count >= 2) {
          // two unclear answers to the same question: don't trap a panicking person, move on
          misses.current = { field: null, count: 0 };
          const skip = await api.answer(kase, question.field, "nahi pata");
          applyResponse(skip);
          if (!skip.next_question && skip.status === "ok") await finish(skip.case);
          return;
        }
      } else {
        misses.current = { field: null, count: 0 };
      }
      applyResponse(r);
      if (!r.next_question && r.status === "ok") await finish(r.case);
    });

  // Several SMS in, the right ones out: bank, amount and time are matched against what the person told us
  async function doMatch(text, caseOverride, source) {
    const c = caseOverride || kaseRef.current;
    let r = await api.smsMatch(c, text);
    // nothing in it looked like a pasted SMS: maybe the person read one out loud
    if (!r.matches.length && !r.extras.length && source !== "typed") {
      const spoken = await api.smsMatch(c, text, null, true);
      if (spoken.matches.length || !/\n/.test(text)) r = spoken;
    }
    setDropped([]);
    setUtrAsk(null);
    setUtrHeard(null);
    if (r.matches.length || r.extras.length) {
      setFound(r);
      if (r.spoken && r.matches.some((m) => m.needs_utr)) setUtrAsk(r.matches.find((m) => m.needs_utr));
    } else setFound(null);
    say(r.reply, c.language);
  }

  // a read-aloud SMS whose Ref number was confirmed digit by digit
  async function attachSpoken(utr) {
    const m = utrAsk || found?.matches?.[0];
    const r = await api.smsConfirm(kaseRef.current, [{ sms: m.sms, txn_index: m.txn_index, utr }]);
    setFound(null);
    setUtrAsk(null);
    setUtrHeard(null);
    applyResponse(r);
    if (!r.next_question && r.status === "ok") await finish(r.case);
  }
  const matchSms = (text = sms, caseOverride) => run(() => doMatch(text, caseOverride));

  async function doConfirmFound() {
    const picked = found.matches.filter((m, i) => !dropped.includes(i));
    const choices = (picked.length ? picked : found.extras).map((m) => ({ sms: m.sms, txn_index: m.txn_index ?? null }));
    if (!choices.length) {
      setFound(null);
      return say(lang === "hi" ? "Theek hai. Aur SMS bhejiye." : "Okay. Send more SMS.");
    }
    const r = await api.smsConfirm(kaseRef.current, choices);
    setFound(null);
    setDropped([]);
    setSms("");
    applyResponse(r);
    if (!r.next_question && r.status === "ok") await finish(r.case);
  }
  const confirmFound = () => run(doConfirmFound);
  const skipQuestion = () => handleAnswer("nahi pata");

  async function finish(finalCase, announce = false) {
    const c = finalCase || kaseRef.current;
    const r = await api.complaint(c);
    setPack(r.pack);
    setComplaintId(r.id);
    setStep(STEP.READY);
    setHistoryKey((k) => k + 1);
    if (announce) say(r.reply, c.language);
  }

  // one Wispr Flow box answers whatever the current step needs
  function onVoice(text, source) {
    stopSpeaking();
    if (step === STEP.STORY) return handleStory(text, source);
    if (step === STEP.CHECK) return handleCheck(text, source);
    if (step === STEP.GAPS) return handleAnswer(text, source);
  }

  async function openPast(id) {
    const d = await api.complaintDetail(id);
    setKase(d.case);
    setPack(d.pack);
    setComplaintId(d.id);
    setStep(STEP.READY);
  }

  function reset(keepDemo = false) {
    stopSpeaking();
    setFound(null);
    setDropped([]);
    setUtrAsk(null);
    setUtrHeard(null);
    setSms("");
    clearFlow();
    misses.current = { field: null, count: 0 };
    setStep(STEP.STORY);
    setKase(null);
    setQuestion(null);
    setLog([{ who: "app", text: UI[lang].welcome }]);
    setStatus("");
    setPack(null);
    setFixing(false);
    setUnclearCount(0);
    if (!keepDemo) setDemo(null);
    setDemoText("");
  }

  function playDemo() {
    reset(true);
    const d = DEMO_STORIES[lang === "en" ? 1 : 0];
    setDemo(d);
    setTimeout(() => setDemoText(d.text), 60);
  }

  async function pasteFromClipboard() {
    try {
      setSms(await navigator.clipboard.readText());
    } catch {
      setStatus(lang === "hi" ? "Clipboard nahi khula. SMS ko box mein paste kijiye." : "Clipboard is blocked. Paste the SMS into the box.");
    }
  }

  const demoInbox = demo ? DEMO_INBOX[demo.lang] : null;

  // the complaint as it fills in: the right-hand column on a big screen, the card above the composer on a phone
  const work = (
    <section className="work" aria-live="polite">
          {step === STEP.STORY && phone && <History ui={ui} onOpen={openPast} refreshKey={historyKey} />}
          {step === STEP.STORY && !phone && (
            <div className="panel-card intro">
              <h2>{ui.emptyTitle}</h2>
              <ol className="pipeline">
                {ui.pipeline.map(([title, body], i) => (
                  <li key={title} className={i === 1 ? "pipeline__wispr" : ""}>
                    <strong>{title}</strong>
                    <span>{body}</span>
                  </li>
                ))}
              </ol>
              <History ui={ui} onOpen={openPast} refreshKey={historyKey} />
            </div>
          )}

          {step === STEP.CHECK && kase && (
            <div className="panel-card">
              <h2>{ui.checkTitle}</h2>
              <ReadyMeter kase={kase} ui={ui} />
              <SummarySlip kase={kase} ui={ui} />
              <div className="row">
                <button type="button" className="btn btn--ok" onClick={confirm} disabled={busy}>{ui.yes}</button>
                <button type="button" className="btn btn--line" onClick={() => { setFixing(true); say(ui.fixHint); }} disabled={busy}>{ui.no}</button>
              </div>
              <p className="muted">{fixing ? ui.fixHint : ui.sayYesNo}</p>
            </div>
          )}

          {step === STEP.GAPS && kase && question && (
            <div className="panel-card panel-card--gaps">
              <h2>{question.text}</h2>
              {question.input === "sms" && (
                <div className="sms">
                  {found ? (
                    <MatchCards
                      utrAsk={utrAsk}
                      utrHeard={utrHeard}
                      onUtrYes={() => run(() => attachSpoken(utrHeard))}
                      onUtrNo={() => { setUtrHeard(null); say(lang === "hi" ? "Theek hai. 12 ank phir se boliye." : "Okay. Say the 12 digits again."); }}
                      onAskDigits={(m) => { setUtrAsk(m); say(lang === "hi" ? "Ab sirf Ref number ke 12 ank, chaar-chaar karke dheere boliye." : "Now say only the 12 digits of the Ref number, four at a time."); }}
                      demoDigits={demo ? (demo.lang === "en" ? "five one two three, nine eight seven zero, zero four one two" : "chaar teen teen paanch, ek do aath aath, saat chhe shunya ek") : null}
                      onDemoDigits={(t) => handleAnswer(t, "demo")}
                      found={found}
                      dropped={dropped}
                      onDrop={(i) => setDropped([...dropped, i])}
                      onConfirm={confirmFound}
                      onReject={() => { setFound(null); setDropped([]); say(lang === "hi" ? "Theek hai. Aur SMS bhejiye." : "Okay. Send more SMS."); }}
                      ui={ui}
                      busy={busy}
                    />
                  ) : (
                    <>
                      <label htmlFor="sms">{ui.smsTitle}</label>
                      <textarea
                        id="sms"
                        rows={4}
                        value={sms}
                        onChange={(e) => setSms(e.target.value)}
                        onPaste={(e) => {
                          const pasted = e.clipboardData.getData("text");
                          if (pasted.trim()) setTimeout(() => matchSms(pasted), 50);   // read it as soon as it lands
                        }}
                        placeholder={ui.smsPlaceholder}
                      />
                      <p className="muted small">{ui.smsWhy}</p>
                      <div className="row">
                        <button type="button" className="btn btn--ink" onClick={() => matchSms()} disabled={busy || !sms.trim()}>{ui.useSms}</button>
                        <button type="button" className="btn btn--line" onClick={pasteFromClipboard}>{ui.pasteSms}</button>
                        {demoInbox && <button type="button" className="btn btn--line" onClick={() => matchSms(demoInbox)}>{ui.demoInbox}</button>}
                      </div>
                      <div className="readout">
                        <p><strong>{ui.readTitle}</strong> {ui.readHint}</p>
                        {demo && <button type="button" className="btn btn--line btn--small" onClick={() => handleAnswer(ui.demoReadText, "demo")} disabled={busy}>{ui.demoRead}</button>}
                      </div>
                    </>
                  )}
                </div>
              )}
              {demo?.fraudster && question.field === "fraudster" && (
                <button type="button" className="btn btn--line" onClick={() => handleAnswer(demo.fraudster, "demo")}>Demo: “{demo.fraudster}”</button>
              )}
              <button type="button" className="btn btn--quiet" onClick={skipQuestion} disabled={busy}>
                {question.input === "sms" ? ui.noSms : ui.skip}
              </button>
              <ReadyMeter kase={kase} ui={ui} />
              <SummarySlip kase={kase} ui={ui} highlight={question.field} />
            </div>
          )}

          {step === STEP.READY && pack && <ComplaintPack pack={pack} id={complaintId} ui={ui} lang={kase?.language || lang} />}
        </section>
  );

  return (
    <div className="app">
      <aside className="urgent" role="note">
        <p><strong>{ui.urgentTitle}</strong> <GoldenHour kase={kase} lang={kase?.language || lang} fallback={ui.urgentBody} /></p>
        <a className="btn btn--alert" href="tel:1930">{ui.call1930}</a>
      </aside>

      <header className="top">
        <div className="brand">
          <img src="/icon.svg" alt="" width="38" height="38" />
          <div>
            <h1>Thagi Report</h1>
            <p className="muted">{ui.tagline}</p>
          </div>
        </div>
        <ol className="steps" aria-label="Progress">
          {ui.steps.map((s, i) => (
            <li key={s} className={i === step ? "on" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined}>
              <span className="steps__n">{i + 1}</span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
        <div className="controls">
          <label className="langpick">
            <span className="sr-only">Language</span>
            <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Language">
              {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          </label>
          <button type="button" className="btn btn--line btn--small sound" aria-pressed={mute} onClick={() => setMute(!mute)}
            aria-label={mute ? ui.sound[1] : ui.sound[0]}>
            <span className="sound__icon" aria-hidden="true">{mute ? "🔇" : "🔊"}</span>
            <span className="sound__text">{mute ? ui.sound[1] : ui.sound[0]}</span>
          </button>
        </div>
      </header>

      <div className={`layout ${step === STEP.STORY ? "layout--story" : "layout--work-first"} ${phone ? "layout--phone" : ""}`}>
        {/* left: the conversation, spoken through Wispr Flow */}
        <section className="talk" aria-label={ui.talkTitle}>
          <ol className="log">
            {log.map((m, i) => (
              <li key={i} className={`msg msg--${m.who}`}>
                <span className="msg__who">
                  {m.who === "app" ? ui.app : ui.you}
                  {m.who === "you" && <span className={`via via--${m.source}`}>{ui.via[m.source] || m.source}</span>}
                  {m.who === "you" && <span className="msg__count">{m.words} {ui.words}</span>}
                </span>
                <span className="msg__text">{m.text}</span>
              </li>
            ))}
            {busy && <li className="msg msg--app msg--typing" aria-label={ui.sending}><span /><span /><span /></li>}
            <li ref={logEnd} aria-hidden="true" />
          </ol>
          {status && <p className="status" role="status">{status}</p>}
          {status === ui.offline && (
            <div className="offline-call">
              <p><b>{ui.offlineCall}</b></p>
              <p className="offline-call__script">{ui.offlineScript}</p>
              <a className="btn btn--ink" href="tel:1930">📞 1930</a>
            </div>
          )}

          {phone && step !== STEP.STORY && work}

          {step !== STEP.READY ? (
            <WisprInput
              ui={ui}
              lang={lang}
              mode={MODE[step]}
              wisprApi={health.wispr_api}
              onSubmit={onVoice}
              busy={busy}
              onStatus={setStatus}
              demoText={demoText}
              big={step === STEP.STORY}
            />
          ) : (
            <button type="button" className="btn btn--ink btn--wide" onClick={() => reset()}>{ui.newCase}</button>
          )}

          {phone && step === STEP.STORY && work}
          <div className="talk__foot">
            {step === STEP.STORY && <button type="button" className="btn btn--line btn--small" onClick={playDemo} disabled={busy}>{ui.demo}</button>}
            {!phone && <a className="btn btn--quiet" href="/phone">{ui.keypadLink}</a>}
          </div>
        </section>

        {!phone && work}
      </div>

      <footer className="foot">
        <p>{ui.privacy}</p>
        <p>{lang === "hi" ? "Complaint 1930 aur cybercrime.gov.in par aapko hi jama karni hai." : "You still submit the complaint on 1930 and cybercrime.gov.in."}</p>
      </footer>
    </div>
  );
}
