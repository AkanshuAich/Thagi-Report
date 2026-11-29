import { useCallback, useEffect, useRef, useState } from "react";
import { api, OfflineError } from "../api.js";
import { openMic } from "../voice/recorder.js";
import { stopSpeaking } from "../voice/speak.js";

/**
 * Wispr Flow is the voice of Thagi Report.
 *
 * The person holds their Wispr Flow shortcut (Ctrl + Win on Windows, Fn on Mac,
 * the Flow bubble on Android) and speaks. Wispr Flow writes clean text straight
 * into this box. We notice that a dictation has landed and send it on our own,
 * so the person never has to type or press Send.
 *
 * If the server has a Wispr Flow API key, a second button records audio here and
 * sends it to the Wispr Flow API instead.
 */
export default function WisprInput({ ui, lang, mode, wisprApi, onSubmit, busy, onStatus, demoText, big = false }) {
  const [text, setText] = useState("");
  const [source, setSource] = useState("typed");
  const [state, setState] = useState("idle"); // idle | ready | got | recording
  const [level, setLevel] = useState(0);
  const box = useRef(null);
  const autoTimer = useRef(null);
  const waitTimer = useRef(null);
  const mic = useRef(null);

  const submit = useCallback(
    (value, src) => {
      const v = (value ?? text).trim();
      if (!v || busy) return;
      clearTimeout(autoTimer.current);
      clearTimeout(waitTimer.current);
      onSubmit(v, src || source);
      setText("");
      setSource("typed");
      setState(document.activeElement === box.current ? "ready" : "idle");
    },
    [text, source, busy, onSubmit]
  );

  function armWaitHint() {
    clearTimeout(waitTimer.current);
    waitTimer.current = setTimeout(() => {
      if (!box.current?.value) onStatus?.(ui.waiting);
    }, 15000);
  }

  function focusBox() {
    box.current?.focus();
  }

  // A dictation arrives as a big block of text at once: that is Wispr Flow.
  function onInput(e) {
    const ne = e.nativeEvent;
    const value = e.target.value;
    // typing adds one letter at a time; a dictation lands as a whole word or sentence ("Haan." included)
    const burst =
      (ne.data && ne.data.length >= 3) ||
      ["insertFromPaste", "insertFromDrop"].includes(ne.inputType) ||
      value.length - text.length >= 3;
    setText(value);
    onStatus?.("");
    clearTimeout(waitTimer.current);
    clearTimeout(autoTimer.current);
    if (burst) {
      setSource("wispr_app");
      setState("got");
      // Wispr Flow can paste in parts: wait for a short quiet moment, then send.
      autoTimer.current = setTimeout(() => submit(value, "wispr_app"), mode === "story" ? 2200 : 1400);
    } else if (source !== "wispr_app") {
      setSource("typed");
    }
  }

  function onKeyDown(e) {
    // the Wispr shortcut starts: stop our own voice so Wispr only hears the person
    if (e.ctrlKey || e.metaKey || ["Fn", "Meta", "CapsLock", "Control"].includes(e.key)) stopSpeaking();
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  // Optional: record here and send to the Wispr Flow API (needs WISPR_API_KEY on the server)
  async function toggleApiRecording() {
    if (state === "recording") {
      setState("idle");
      const m = mic.current;
      mic.current = null;
      setLevel(0);
      const audio = await m?.stop();
      if (!audio) return;
      try {
        const r = await api.transcribe(audio, lang === "en" ? "en" : "hi");
        if (r.ok && r.text) submit(r.text, "wispr_api");
        else onStatus?.(r.message);
      } catch (e) {
        if (e instanceof OfflineError) onStatus?.(ui.offline);
      }
      return;
    }
    stopSpeaking();
    try {
      mic.current = await openMic({ onLevel: setLevel, record: true });
      setState("recording");
    } catch {
      onStatus?.(ui.waiting);
    }
  }

  // Demo: show a story arriving in the box the way a Wispr Flow dictation does.
  useEffect(() => {
    if (!demoText) return;
    let i = 0;
    setSource("demo");
    setState("got");
    const id = setInterval(() => {
      i += 7;
      setText(demoText.slice(0, i));
      if (i >= demoText.length) {
        clearInterval(id);
        setTimeout(() => submit(demoText, "demo"), 700);
      }
    }, 28);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demoText]);

  useEffect(() => () => {
    clearTimeout(autoTimer.current);
    clearTimeout(waitTimer.current);
  }, []);

  const sealText = state === "got" ? ui.sealGot : state === "ready" ? ui.sealReady : ui.sealIdle;

  return (
    <div className={`wispr ${big ? "wispr--big" : ""} wispr--${state}`}>
      <button
        type="button"
        className="seal"
        onClick={focusBox}
        aria-label={sealText}
        style={{ "--level": Math.min(1, level * 6) }}
      >
        <svg className="seal__ring" viewBox="0 0 200 200" aria-hidden="true">
          <defs>
            <path id={`ring-${big ? "b" : "s"}`} d="M100,100 m-82,0 a82,82 0 1,1 164,0 a82,82 0 1,1 -164,0" />
          </defs>
          <text>
            <textPath href={`#ring-${big ? "b" : "s"}`} textLength="510" lengthAdjust="spacing">
              BOLIYE ✦ HUM SUN RAHE HAIN ✦ BOLIYE ✦
            </textPath>
          </text>
        </svg>
        <span className="seal__core">
          {state === "got" ? (
            <svg viewBox="0 0 24 24" width="46" height="46" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          ) : (
            <svg viewBox="0 0 24 24" width="46" height="46" aria-hidden="true">
              <rect x="9" y="2.5" width="6" height="12" rx="3" fill="currentColor" />
              <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
          )}
        </span>
      </button>

      <div className="wispr__side">
        <p className="wispr__state" aria-live="polite">{sealText}</p>
      </div>

      <div className="composer">
        <textarea
          ref={box}
          value={text}
          onChange={onInput}
          onKeyDown={onKeyDown}
          onFocus={() => {
            if (state !== "got") setState("ready");
            armWaitHint();
          }}
          onBlur={() => state === "ready" && setState("idle")}
          placeholder={ui.boxPlaceholder[mode]}
          rows={big ? 4 : 2}
          aria-label={ui.boxPlaceholder[mode]}
        />
        <div className="composer__bar">
          
          {wisprApi && (
            <button type="button" className={`btn btn--line btn--small ${state === "recording" ? "btn--rec" : ""}`} onClick={toggleApiRecording} disabled={busy}>
              {state === "recording" ? ui.stopApi : ui.recordApi}
            </button>
          )}
          <button type="button" className="btn btn--ink btn--small" onClick={() => submit()} disabled={busy || !text.trim()}>
            {busy ? ui.sending : ui.send}
          </button>
        </div>
      </div>
    </div>
  );
}
