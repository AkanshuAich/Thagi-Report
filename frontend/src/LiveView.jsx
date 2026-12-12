import { useEffect, useMemo, useRef, useState } from "react";

/**
 * Live WhatsApp: the real chat with the bot, mirrored here as it happens, next to the complaint taking shape.
 * For showing on a big screen while someone chats from their own phone. Works only on the computer
 * running Thagi Report (the server refuses it through the public link).
 */

const STEPS = [
  { key: "story", label: "Story", stages: ["new", "menu", "story", "check", "after_check", "copilot", "ack"] },
  { key: "check", label: "Read-back", stages: ["readback", "confirm"] },
  { key: "gaps", label: "Missing details", stages: ["answer", "sms", "sms_confirm", "utr_digits"] },
  { key: "done", label: "Pack ready", stages: ["done"] },
];
const stepIndex = (stage) => Math.max(0, STEPS.findIndex((s) => s.stages.includes(stage)));

const rupees = (n) => "₹" + Number(n).toLocaleString("en-IN");

function mergeItems(prev, batch) {
  if (batch.reset) return batch.items;
  const seen = new Set(prev.map((i) => i.seq));
  let next = prev;
  for (const item of batch.items) {
    if (seen.has(item.seq)) continue;
    next = item.kind === "cleared" ? [item] : [...next, item];
  }
  return next.slice(-400);
}

// Keeps the list in step with the server: a live stream, with polling once a second if the stream fails.
function useLiveFeed() {
  const [items, setItems] = useState([]);
  const [state, setState] = useState("connecting"); // connecting | live | polling | offline | blocked
  const seqRef = useRef(0);

  useEffect(() => {
    let stopped = false;
    let es = null;
    let poll = null;
    const take = (batch) => {
      if (batch.reset || batch.seq < seqRef.current) seqRef.current = 0;
      seqRef.current = batch.seq;
      setItems((prev) => mergeItems(prev, batch));
    };
    const startPolling = () => {
      if (poll || stopped) return;
      setState("polling");
      const tick = async () => {
        try {
          const r = await fetch(`/api/whatsapp/live?since=${seqRef.current}`);
          if (r.status === 403) { setState("blocked"); clearInterval(poll); return; }
          take(await r.json());
          setState("polling");
        } catch {
          setState("offline");
        }
      };
      tick();
      poll = setInterval(tick, 1000);
    };
    let failures = 0;
    let opened = false;
    let giveUp = null;
    if ("EventSource" in window) {
      es = new EventSource(`/api/whatsapp/live/stream?since=0`);
      // a stream that never opens (a proxy holding it back) must not leave the page on "Connecting…"
      giveUp = setTimeout(() => { if (!opened) { es.close(); startPolling(); } }, 4000);
      es.onopen = () => { opened = true; clearTimeout(giveUp); failures = 0; setState("live"); };
      es.onmessage = (e) => { try { take(JSON.parse(e.data)); } catch { /* a broken line: the next one carries on */ } };
      es.onerror = () => {
        if (es.readyState === 2) { clearTimeout(giveUp); startPolling(); return; } // closed for good (the server said no): no retry is coming
        failures += 1;
        if (failures >= 3) { clearTimeout(giveUp); es.close(); startPolling(); } else setState("connecting");
      };
    } else {
      startPolling();
    }
    return () => { stopped = true; clearTimeout(giveUp); es?.close(); if (poll) clearInterval(poll); };
  }, []);

  return { items, state };
}

function usePack(complaintId) {
  const [pack, setPack] = useState(null);
  useEffect(() => {
    setPack(null);
    if (!complaintId) return;
    let gone = false;
    fetch(`/api/complaints/${encodeURIComponent(complaintId)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!gone && d) setPack(d.pack); })
      .catch(() => {});
    return () => { gone = true; };
  }, [complaintId]);
  return pack;
}

function portalAsText(p) {
  const rows = (p.transactions || [])
    .map((t, i) => `${i + 1}. ${t.bank} | UTR ${t.transaction_id_utr || "-"} | ₹${t.amount} | ${t.date_time} | to ${t.paid_to || "-"}`)
    .join("\n");
  return `Category: ${p.category}\nSub-category: ${p.sub_category}\nIncident: ${p.incident_date_time}\n\nTransactions:\n${rows}\n\nSuspect details:\n${(p.suspect_details || []).join("\n")}\n\nDescription:\n${p.description}`;
}

function Bubble({ item }) {
  if (item.kind === "in") {
    return (
      <div className="wa__row wa__row--me">
        <div className="wa__bubble wa__bubble--me">
          {item.via === "voice" && <span className="wa__tag">🎤 Voice note · heard as</span>}
          {item.via === "forwarded" && <span className="wa__tag">↪ Forwarded</span>}
          {item.via === "button" && <span className="wa__tag">Tapped</span>}
          <p>{item.text}</p>
          <span className="wa__time">{item.at.slice(0, 5)} ✓✓</span>
        </div>
      </div>
    );
  }
  return (
    <div className="wa__row">
      <div className={`wa__bubble ${item.delivered === false ? "wa__bubble--failed" : ""}`}>
        {item.delivered === false && <span className="wa__tag wa__tag--failed">Not delivered to the phone</span>}
        <p>{item.text}</p>
        <span className="wa__time">{item.at.slice(0, 5)}</span>
        {item.buttons?.length > 0 && (
          <div className="wa__buttons">{item.buttons.map((b) => <span key={b} className="wa__btn">{b}</span>)}</div>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, wide }) {
  const filled = value !== null && value !== undefined && value !== "";
  return (
    <div className={`live-field ${filled ? "live-field--on" : ""} ${wide ? "live-field--wide" : ""}`}>
      <dt>{label}</dt>
      <dd key={filled ? String(value) : "empty"}>{filled ? value : "waiting…"}</dd>
    </div>
  );
}

function CaseBoard({ snap }) {
  const pack = usePack(snap?.complaint_id);
  const [tab, setTab] = useState(0);
  const packRef = useRef(null);
  useEffect(() => {
    if (pack) packRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [pack]);
  const at = snap ? stepIndex(snap.stage) : -1;
  const c = snap?.case;
  const pays = c?.payments?.filter((p) => p.amount) || [];
  const total = pays.reduce((s, p) => s + p.amount, 0);
  const tabs = pack
    ? [
        ["1930 call script", pack.call_script],
        ["Portal text", portalAsText(pack.portal)],
        ["Bank email", `Subject: ${pack.bank_email.subject}\n\n${pack.bank_email.body}`],
        ["Checklist", pack.checklist.map((x, i) => `${i + 1}. ${x}`).join("\n")],
      ]
    : [];

  return (
    <section className="live-case" aria-labelledby="live-case-title">
      <h2 id="live-case-title">Complaint taking shape</h2>
      <ol className="live-steps">
        {STEPS.map((s, i) => (
          <li key={s.key} className={i < at || (i === at && s.key === "done") ? "done" : i === at ? "on" : ""}>{s.label}</li>
        ))}
      </ol>
      {!c ? (
        <p className="muted">The details appear here as the person tells the story.</p>
      ) : (
        <dl className="live-fields">
          <Field label="Fraud type" value={c.fraud_label} />
          <Field label="Bank" value={c.bank} />
          <Field label="Pretended to be" value={c.pretended_to_be} />
          <Field label={pays.length > 1 ? `Total (${pays.length} payments)` : "Amount"} value={total ? rupees(total) : null} />
          {(pays.length ? pays : [{}]).map((p, i) => (
            <Field key={i} wide label={pays.length > 1 ? `Payment ${i + 1}` : "Payment"}
              value={p.amount ? [rupees(p.amount), p.time && `at ${p.time}`, p.date && p.date !== "today" ? p.date : null, p.utr ? `UTR ${p.utr}` : "UTR not yet"].filter(Boolean).join(" · ") : null} />
          ))}
          <Field label="Fraudster's number" value={c.fraudster_phones?.join(", ") || null} />
          <Field label="Fraudster's UPI" value={c.fraudster_upi?.join(", ") || null} />
          <Field label="Checked by the person" value={c.confirmed ? "Yes ✓" : null} />
        </dl>
      )}
      {snap?.complaint_id && (
        <div className="live-pack" ref={packRef}>
          <p className="live-pack__head">Complaint pack ready <span className="pack__id">{snap.complaint_id}</span></p>
          {pack ? (
            <>
              <div className="tabs" role="tablist">
                {tabs.map(([name], i) => (
                  <button key={name} role="tab" aria-selected={tab === i} className={`tab ${tab === i ? "tab--on" : ""}`} onClick={() => setTab(i)}>{name}</button>
                ))}
              </div>
              <pre className="live-pack__text" role="tabpanel">{tabs[tab]?.[1]}</pre>
            </>
          ) : (
            <p className="muted">Opening the pack…</p>
          )}
        </div>
      )}
    </section>
  );
}

const STATE_TEXT = {
  connecting: "Connecting…", live: "Live", polling: "Live (checking every second)",
  offline: "Can't reach the server", blocked: "Live view is off on the public link. Open it on the laptop running Thagi Report, or set LIVE_VIEW_PUBLIC=1",
};

export default function LiveView() {
  const { items, state } = useLiveFeed();
  const chats = useMemo(() => [...new Set(items.filter((i) => i.kind !== "cleared").map((i) => i.chat))], [items]);
  const [picked, setPicked] = useState(null);
  const lastActive = [...items].reverse().find((i) => i.kind !== "cleared")?.chat;
  const chat = picked && chats.includes(picked) ? picked : lastActive;
  const mine = items.filter((i) => i.chat === chat);
  const messages = mine.filter((i) => i.kind === "in" || i.kind === "out");
  const snap = [...mine].reverse().find((i) => i.kind === "case");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "end" });
  }, [messages.length]);

  async function clearScreen() {
    setPicked(null);
    await fetch("/api/whatsapp/live/clear", { method: "POST" }).catch(() => {});
  }

  return (
    <main className="live">
      <div className="live__top">
        <div>
          <h1>Live WhatsApp</h1>
          <p className="muted">Chat with the Thagi Report number on your phone. Every message shows here as it happens.</p>
        </div>
        <div className="live__controls">
          <span className={`live-dot live-dot--${state}`} role="status">{STATE_TEXT[state]}</span>
          <button type="button" className="btn btn--line btn--small" onClick={clearScreen}>Clear screen</button>
        </div>
      </div>
      {chats.length > 1 && (
        <div className="live-chats" role="group" aria-label="Choose a chat">
          {chats.map((c) => (
            <button key={c} type="button" className="btn btn--line btn--small" aria-pressed={c === chat} onClick={() => setPicked(c)}>{c}</button>
          ))}
        </div>
      )}
      <div className="live__grid">
        <section className="wa" aria-label="WhatsApp chat">
          <header className="wa__head">
            <span className="wa__avatar" aria-hidden="true">TR</span>
            <div>
              <strong>Thagi Report</strong>
              <span>{chat ? `chat with ${chat}` : "waiting for a message"}</span>
            </div>
          </header>
          <div className="wa__body" aria-live="polite">
            {messages.length === 0 ? (
              <p className="wa__empty">Send “hi” to the Thagi Report number on WhatsApp. The chat appears here.</p>
            ) : (
              messages.map((m) => <Bubble key={m.seq} item={m} />)
            )}
            <div ref={endRef} />
          </div>
        </section>
        <CaseBoard snap={snap} />
      </div>
    </main>
  );
}
