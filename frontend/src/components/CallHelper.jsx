import { useEffect, useState } from "react";
import { speak, stopSpeaking } from "../voice/speak.js";

// During the 1930 call: one line of the script at a time, big, with a button that speaks it.
// The phone is on speaker, so the call-taker hears the exact words even if the person is too shaken to read.
export default function CallHelper({ script, ui, lang, onClose }) {
  const lines = script.split("\n").map((l) => l.trim()).filter(Boolean);
  const [i, setI] = useState(0);

  useEffect(() => () => stopSpeaking(), []);

  const go = (n) => {
    stopSpeaking();
    setI(Math.max(0, Math.min(lines.length - 1, n)));
  };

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
      <button type="button" className="btn btn--quiet" onClick={onClose}>{ui.close}</button>
    </div>
  );
}
