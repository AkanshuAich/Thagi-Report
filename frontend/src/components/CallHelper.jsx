import { useEffect, useRef, useState } from "react";
import { speak, stopSpeaking } from "../voice/speak.js";
import { canListen, listenOnce, stopListening } from "../voice/listen.js";

// Hindi speech recognition answers in Devanagari, so each word is listed in both scripts.
const NEXT = /\b(agla|agli|aage|next|ho gaya|bol diya|done|haan|ok)\b|अगला|अगली|आगे|नेक्स्ट|हो गया|बोल दिया|हाँ|हां|ओके/i;
const AGAIN = /\b(dobara|phir se|fir se|repeat|again|sunao|bolo)\b|दोबारा|फिर से|सुनाओ|रिपीट/i;
const BACK = /\b(peeche|pichhla|piche|back|previous)\b|पीछे|पिछला|बैक/i;
const STOP = /\b(ruko|band karo|stop|bas|close)\b|रुको|बंद करो|बस|स्टॉप/i;

// During the 1930 call: one line of the script at a time, big, with a button that speaks it.
// The phone is on speaker, so the call-taker hears the exact words even if the person is too shaken to read.
export default function CallHelper({ script, ui, lang, onClose }) {
  const lines = script.split("\n").map((l) => l.trim()).filter(Boolean);
  const [i, setI] = useState(0);
  const [hands, setHands] = useState(false);
  const [hearing, setHearing] = useState(false);
  const handsRef = useRef(false);
  const iRef = useRef(0);

  useEffect(() => () => {
    handsRef.current = false;
    stopSpeaking();
    stopListening();
  }, []);

  const go = (n) => {
    stopSpeaking();
    const k = Math.max(0, Math.min(lines.length - 1, n));
    iRef.current = k;
    setI(k);
    return k;
  };

  // Hands-free: the person says "agla" / "dobara" / "peeche" / "ruko" while holding the phone to the call.
  async function loop() {
    while (handsRef.current) {
      setHearing(true);
      const said = (await listenOnce(lang)) || "";
      setHearing(false);
      if (!handsRef.current) break;
      if (STOP.test(said)) {
        handsRef.current = false;
        setHands(false);
        break;
      }
      if (BACK.test(said)) await speak(lines[go(iRef.current - 1)], lang);
      else if (AGAIN.test(said)) await speak(lines[iRef.current], lang);
      else if (NEXT.test(said)) await speak(lines[go(iRef.current + 1)], lang);
    }
  }

  function toggleHands() {
    const on = !handsRef.current;
    handsRef.current = on;
    setHands(on);
    stopListening();
    if (on) speak(lines[iRef.current], lang).then(loop);
  }

  return (
    <div className="helper" role="region" aria-label={ui.callHelper}>
      <p className="helper__hint">{ui.callHelperHint}</p>
      <p className="helper__count">{ui.lineOf(i + 1, lines.length)}</p>
      <p className="helper__line" aria-live="polite">{lines[i]}</p>
      <div className="row">
        <button type="button" className="btn btn--ink" onClick={() => speak(lines[i], lang)}>{ui.sayLine}</button>
        <button type="button" className="btn btn--line" onClick={() => go(i - 1)} disabled={i === 0}>{ui.back}</button>
        <button type="button" className="btn btn--ok" onClick={() => go(i + 1)} disabled={i === lines.length - 1}>{ui.next}</button>
      </div>
      {canListen() && (
        <button type="button" className={`btn ${hands ? "btn--ink" : "btn--line"}`} onClick={toggleHands} aria-pressed={hands}>
          {hands ? (hearing ? ui.handsListening : ui.handsOn) : ui.handsStart}
        </button>
      )}
      <button type="button" className="btn btn--quiet" onClick={onClose}>{ui.close}</button>
    </div>
  );
}
