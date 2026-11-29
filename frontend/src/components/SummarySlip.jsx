import { CHANNEL_NAMES, FRAUD_NAMES, time12 } from "../content.js";

const inr = (n) => (n == null ? "" : "₹" + Number(n).toLocaleString("en-IN"));

// The read-back, laid out like a filled-in complaint slip so every fact can be checked at a glance.
export default function SummarySlip({ kase, ui, highlight }) {
  const f = kase.fraudster || {};
  const txns = (kase.transactions || []).filter((t) => t.amount);
  const total = txns.reduce((s, t) => s + t.amount, 0);
  const ids = [...(f.phones || []), ...(f.upi_ids || []), ...(f.urls || []), ...(f.apps || [])];

  const Row = ({ label, children, k }) => (
    <div className={`slip__row ${highlight === k ? "slip__row--flash" : ""}`}>
      <dt>{label}</dt>
      <dd>{children || <span className="muted">{ui.unknown}</span>}</dd>
    </div>
  );

  return (
    <dl className="slip">
      <Row label={ui.fields.type} k="type">{FRAUD_NAMES[kase.fraud_type] || FRAUD_NAMES.other}</Row>
      <Row label={ui.fields.channel} k="channel">{CHANNEL_NAMES[kase.channel] || kase.channel}</Row>
      <Row label={ui.fields.bank} k="bank">{kase.victim_bank}</Row>
      <Row label={ui.fields.payments} k="amount">
        {txns.length > 0 && (
          <ul className="slip__payments">
            {txns.map((t, i) => (
              <li key={i}>
                <strong>{inr(t.amount)}</strong>
                {t.time && <span className="slip__time">{time12(t.time)}</span>}
                {t.utr && <span className="utr">UTR {t.utr}</span>}
              </li>
            ))}
            {txns.length > 1 && <li className="slip__total">{ui.total} {inr(total)}</li>}
          </ul>
        )}
      </Row>
      <Row label={ui.fields.fraudster} k="fraudster">{ids.length ? ids.join(", ") : null}</Row>
      {f.claimed_identity && <Row label={ui.fields.pretended} k="identity">{f.claimed_identity}</Row>}
    </dl>
  );
}
