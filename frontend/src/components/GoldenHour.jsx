import { useEffect, useState } from "react";

// When did the money leave? The earliest payment's date and time (a time later than now means yesterday).
export function moneyLeftAt(kase) {
  const txns = (kase?.transactions || []).filter((t) => t.amount && t.time);
  if (!txns.length) return null;
  const now = new Date();
  const stamps = txns.map((t) => {
    const [h, m] = t.time.split(":").map(Number);
    const d = t.date ? new Date(`${t.date}T00:00:00`) : new Date(now);
    d.setHours(h, m, 0, 0);
    if (!t.date && d > now) d.setDate(d.getDate() - 1);
    return d;
  });
  return new Date(Math.min(...stamps.map((d) => d.getTime())));
}

function since(at, lang) {
  const mins = Math.max(0, Math.floor((Date.now() - at.getTime()) / 60000));
  const hi = lang === "hi";
  if (mins >= 24 * 60) {
    const d = Math.floor(mins / (24 * 60));
    return { late: true, text: hi ? `Paise gaye ${d} din ho gaye. Phir bhi abhi report kijiye, der se bhi madad milti hai.`
      : `Money left ${d} day${d > 1 ? "s" : ""} ago. Report it now anyway; late reports still help.` };
  }
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  const span = h ? (hi ? `${h} ghante ${m} minute` : `${h} h ${m} min`) : (hi ? `${m} minute` : `${m} min`);
  return { late: false, hot: mins < 180, text: hi ? `Paise gaye ${span} ho gaye. Har minute keemti hai, abhi 1930 par call kijiye.`
    : `Money left ${span} ago. Every minute counts, call 1930 now.` };
}

// The golden-hour clock in the red banner: how long since the money left.
export function GoldenHour({ kase, lang, fallback }) {
  const [, tick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 30000);
    return () => clearInterval(id);
  }, []);
  const at = moneyLeftAt(kase);
  if (!at) return fallback;
  const s = since(at, lang);
  return (
    <span className={`golden ${s.hot ? "golden--hot" : ""}`} role="timer" aria-live="off">
      <span aria-hidden="true">⏱</span> {s.text}
    </span>
  );
}

// What 1930 will ask for, and which of it we already have.
export function readiness(kase) {
  const txns = (kase?.transactions || []).filter((t) => t.amount);
  const f = kase?.fraudster || {};
  const skipped = kase?.skipped_fields || [];
  return [
    { key: "amount", ok: txns.length > 0 },
    { key: "time", ok: txns.length > 0 && txns.every((t) => t.time) },
    { key: "bank", ok: !!kase?.victim_bank },
    { key: "fraudster", ok: !!((f.phones || []).length || (f.upi_ids || []).length || (f.urls || []).length), unknown: skipped.includes("fraudster") },
    { key: "utr", ok: txns.length > 0 && txns.every((t) => t.utr), unknown: skipped.includes("utr") },
  ];
}

export function ReadyMeter({ kase, ui }) {
  const items = readiness(kase);
  const done = items.filter((i) => i.ok || i.unknown).length;
  const pct = Math.round((done / items.length) * 100);
  return (
    <div className="meter" role="group" aria-label={ui.meter.title}>
      <div className="meter__head">
        <span className="meter__title">{ui.meter.title}</span>
        <span className="meter__count">{done}/{items.length}</span>
      </div>
      <div className="meter__bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></div>
      <ul className="meter__items">
        {items.map((i) => (
          <li key={i.key} className={i.ok ? "ok" : i.unknown ? "unknown" : "todo"}>
            <span aria-hidden="true">{i.ok ? "✓" : i.unknown ? "–" : "○"}</span> {ui.meter[i.key]}
            <span className="sr-only">{i.ok ? ui.meter.have : i.unknown ? ui.meter.unknown : ui.meter.missing}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
