import { useEffect, useState } from "react";
import { api } from "../api.js";
import { speak, stopSpeaking } from "../voice/speak.js";

// "Fill the portal with me": the complaint split into the portal form's boxes, in the form's order.
// The person copies one value, pastes it in cybercrime.gov.in, and moves on. Nothing is retyped.
export default function PortalSteps({ id, ui, lang, onClose }) {
  const [steps, setSteps] = useState(null);
  const [i, setI] = useState(0);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    let alive = true;
    api.portalSteps(id)
      .then((r) => alive && setSteps(r.steps || []))
      .catch(() => alive && setError(true));
    return () => {
      alive = false;
      stopSpeaking();
    };
  }, [id]);

  if (error) return <p className="helper__hint">{ui.sendFailed}</p>;
  if (!steps) return <p className="helper__hint">…</p>;

  const s = steps[i];
  const last = i === steps.length - 1;
  const go = (n) => {
    setCopied(false);
    stopSpeaking();
    setI(Math.max(0, Math.min(steps.length - 1, n)));
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(s.value);
      setCopied(true);
    } catch {
      /* clipboard blocked: the value is on screen to select */
    }
  };

  return (
    <div className="helper" role="region" aria-label={ui.portalHelper}>
      <p className="helper__hint">{ui.portalHelperHint}</p>
      <div className="helper__bar" aria-hidden="true"><span style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
      <p className="helper__count">{ui.stepOf(i + 1, steps.length)} · {s.section}</p>
      <p className="helper__label">{s.label}</p>
      {s.value && <p className="helper__value">{s.value}</p>}
      {s.note && <p className="helper__note">{s.note}</p>}
      {copied && <p className="helper__ok" role="status">{ui.pasteNow}</p>}
      {last && <p className="helper__ok">{ui.portalDone}</p>}
      <div className="row">
        {s.copy && <button type="button" className="btn btn--ink" onClick={copy}>{ui.copy}</button>}
        {s.key === "login" && <a className="btn btn--ink" target="_blank" rel="noreferrer" href="https://cybercrime.gov.in">{ui.openPortal}</a>}
        <button type="button" className="btn btn--line" onClick={() => speak(s.note || `${s.label}. ${s.value}`, lang)}>{ui.readAloud}</button>
        <button type="button" className="btn btn--line" onClick={() => go(i - 1)} disabled={i === 0}>{ui.back}</button>
        {!last && <button type="button" className="btn btn--ok" onClick={() => go(i + 1)}>{ui.next}</button>}
      </div>
      <button type="button" className="btn btn--quiet" onClick={onClose}>{ui.close}</button>
    </div>
  );
}
