import { useEffect, useState } from "react";
import { api } from "../api.js";

// Sending the complaint straight to a bank or a reporting partner. Switched on only for a pilot;
// until then it says so plainly. Nothing is sent without the person's tick.
export default function SendDirect({ id, ui, lang }) {
  const [channels, setChannels] = useState([]);
  const [agree, setAgree] = useState({});
  const [result, setResult] = useState({});

  useEffect(() => {
    api.channels(lang).then((r) => setChannels((r.channels || []).filter((c) => c.name !== "manual"))).catch(() => {});
  }, [lang]);

  const on = channels.filter((c) => c.available);

  const send = async (name) => {
    try {
      await api.send(id, name);
      setResult({ ...result, [name]: { ok: true, text: ui.sent } });
    } catch {
      setResult({ ...result, [name]: { ok: false, text: ui.sendFailed } });
    }
  };

  return (
    <div className="send">
      <p className="send__title">{ui.sendTitle}</p>
      {on.length === 0 && <p className="helper__note">{ui.sendNone}</p>}
      {on.map((c) => (
        <div key={c.name} className="send__row">
          <p className="helper__label">{ui.channelNames?.[c.name] || c.label}</p>
          <label className="send__consent">
            <input type="checkbox" checked={!!agree[c.name]} onChange={() => setAgree({ ...agree, [c.name]: !agree[c.name] })} />
            <span>{ui.sendConsent}</span>
          </label>
          <button type="button" className="btn btn--ink" disabled={!agree[c.name] || !!result[c.name]?.ok} onClick={() => send(c.name)}>{ui.sendBtn}</button>
          {result[c.name] && <p className={result[c.name].ok ? "helper__ok" : "helper__err"} role="status">{result[c.name].text}</p>}
        </div>
      ))}
      <a className="btn btn--quiet" href={api.intakeUrl(id)} download>{ui.downloadData}</a>
    </div>
  );
}
