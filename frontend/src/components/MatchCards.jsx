import { time12 } from "../content.js";

const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

// The SMS the app found for each payment, with why it thinks so. Nothing is added until "Haan".
const group = (d) => d.replace(/(\d{4})(?=\d)/g, "$1 ");

export default function MatchCards({ found, dropped, onDrop, onConfirm, onReject, ui, busy,
  utrAsk, utrHeard, onUtrYes, onUtrNo, onAskDigits, demoDigits, onDemoDigits }) {
  const showing = found.matches.length ? found.matches : found.extras;
  const areExtras = !found.matches.length;
  const left = showing.filter((_, i) => areExtras || !dropped.includes(i)).length;
  const unclear = found.matches.find((m) => m.needs_utr);

  // read aloud, but the Ref number was not clear: ask for just its 12 digits, then read them back
  if (utrAsk) {
    return (
      <div className="found">
        <div className="found__item">
          <div className="found__head">
            <strong>{"₹" + Number(utrAsk.facts.amount || 0).toLocaleString("en-IN")}</strong>
            {utrAsk.facts.bank && <span>{utrAsk.facts.bank}</span>}
          </div>
          <ul className="chips">{utrAsk.reasons.map((r) => <li key={r} className="chip chip--ok">{ui.reason[r] || r}</li>)}</ul>
        </div>
        <div className="utr-ask">
          <p className="found__title">{utrHeard ? ui.utrHeardTitle : ui.utrTitle}</p>
          {utrHeard ? (
            <>
              <p className="utr-big">{group(utrHeard)}</p>
              <div className="row">
                <button type="button" className="btn btn--ok" onClick={onUtrYes} disabled={busy}>{ui.utrYes}</button>
                <button type="button" className="btn btn--line" onClick={onUtrNo} disabled={busy}>{ui.utrNo}</button>
              </div>
            </>
          ) : (
            <>
              <p className="muted">{ui.utrHint}</p>
              {utrAsk.heard_utr && <p className="muted small">{ui.utrUnclear}: {group(utrAsk.heard_utr)} ({utrAsk.heard_utr.length}/12)</p>}
              {demoDigits && <button type="button" className="btn btn--line btn--small" onClick={() => onDemoDigits(demoDigits)} disabled={busy}>{ui.demoDigits}</button>}
            </>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="found">
      <p className="found__title">{areExtras ? ui.foundExtraTitle : ui.foundTitle}</p>
      <ul className="found__list">
        {showing.map((m, i) =>
          !areExtras && dropped.includes(i) ? null : (
            <li key={m.facts.utr || i} className="found__item">
              <div className="found__head">
                <strong>{inr(m.facts.amount)}</strong>
                {m.facts.time && <span>{time12(m.facts.time)}</span>}
                {m.facts.bank && <span>{m.facts.bank}</span>}
              </div>
              <p className="found__utr">{m.facts.utr ? `UTR ${group(m.facts.utr)}` : `UTR ?`}{m.facts.to_upi ? ` → ${m.facts.to_upi}` : ""}</p>
              <ul className="chips">
                {m.reasons.map((r) => <li key={r} className="chip chip--ok">{ui.reason[r] || r}</li>)}
                {!m.exact_amount && m.txn_index != null && <li className="chip chip--warn">{ui.reason.amount_differs}</li>}
                {m.warning && <li className="chip chip--bad">{ui.reason.sender_is_mobile_number}</li>}
                {m.needs_utr && <li className="chip chip--warn">{ui.utrUnclear}</li>}
              </ul>
              <details className="found__sms">
                <summary>{ui.showSms}</summary>
                <p>{m.sms}</p>
              </details>
              {!areExtras && found.matches.length > 1 && (
                <button type="button" className="btn btn--quiet" onClick={() => onDrop(i)} disabled={busy}>{ui.notThisOne}</button>
              )}
            </li>
          )
        )}
      </ul>
      {Object.keys(found.ignored || {}).length > 0 && (
        <p className="muted small">{ui.ignoredLine(Object.values(found.ignored).reduce((a, b) => a + b, 0))}</p>
      )}
      <div className="row">
        <button type="button" className="btn btn--ok" onClick={unclear ? () => onAskDigits(unclear) : onConfirm} disabled={busy || left === 0}>
          {unclear ? ui.utrTitle : areExtras ? ui.smsAlsoFraud : left > 1 ? ui.allRight : ui.thisOne}
        </button>
        <button type="button" className="btn btn--line" onClick={onReject} disabled={busy}>{ui.smsWrong}</button>
      </div>
    </div>
  );
}
