import { useState } from "react";
import { speak } from "../voice/speak.js";
import CallHelper from "./CallHelper.jsx";
import PortalSteps from "./PortalSteps.jsx";
import SendDirect from "./SendDirect.jsx";

function CopyButton({ text, ui }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn btn--line"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          // clipboard blocked (some phones and in-app browsers): download it as a text file instead
          const a = document.createElement("a");
          a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
          a.download = "thagi-report.txt";
          a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 2000);
        }
      }}
    >
      {done ? ui.copied : ui.copy}
    </button>
  );
}

function portalAsText(p) {
  const rows = p.transactions
    .map((t, i) => `${i + 1}. ${t.bank} | UTR ${t.transaction_id_utr || "-"} | ₹${t.amount} | ${t.date_time} | to ${t.paid_to || "-"}`)
    .join("\n");
  return `Category: ${p.category}\nSub-category: ${p.sub_category}\nIncident date/time: ${p.incident_date_time}\n\nTransactions:\n${rows}\n\nSuspect details:\n${p.suspect_details.join("\n")}\n\nDescription:\n${p.description}`;
}

// The four outputs, ready to use straight away.
export default function ComplaintPack({ pack, id, ui, lang }) {
  const [tab, setTab] = useState(0);
  const [ticked, setTicked] = useState({});
  const [helper, setHelper] = useState(null); // "call" | "portal" | null
  const p = pack.portal;
  const shareText = `Thagi Report ${id}\n\n${pack.call_script}`;

  return (
    <section className="pack" aria-labelledby="pack-title">
      <div className="pack__head">
        <h2 id="pack-title">{ui.readyTitle}</h2>
        <p className="pack__id">{id}</p>
      </div>
      <a className="btn btn--alert btn--wide" href="tel:1930">{ui.call1930}</a>
      <p className="safety-line">{ui.safety}</p>

      <div className="tabs" role="tablist">
        {ui.tabs.map((name, i) => (
          <button key={name} role="tab" aria-selected={tab === i} className={`tab ${tab === i ? "tab--on" : ""}`} onClick={() => { setTab(i); setHelper(null); }}>
            {name}
          </button>
        ))}
      </div>

      {tab === 0 && (
        <div className="panel" role="tabpanel">
          {helper === "call" ? (
            <CallHelper script={pack.call_script} ui={ui} lang={lang} onClose={() => setHelper(null)} />
          ) : (
            <button type="button" className="btn btn--ok btn--wide" onClick={() => setHelper("call")}>{ui.callHelper}</button>
          )}
          <pre className="script">{pack.call_script}</pre>
          <div className="row">
            <button type="button" className="btn btn--ink" onClick={() => speak(pack.call_script, lang)}>{ui.readAloud}</button>
            <CopyButton text={pack.call_script} ui={ui} />
            <a className="btn btn--line" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${encodeURIComponent(shareText)}`}>{ui.share}</a>
          </div>
        </div>
      )}

      {tab === 1 && (
        <div className="panel" role="tabpanel">
          {helper === "portal" ? (
            <PortalSteps id={id} ui={ui} lang={lang} onClose={() => setHelper(null)} />
          ) : (
            <button type="button" className="btn btn--ok btn--wide" onClick={() => setHelper("portal")}>{ui.portalHelper}</button>
          )}
          <dl className="fields">
            <dt>Category</dt><dd>{p.category}</dd>
            <dt>Sub-category</dt><dd>{p.sub_category}</dd>
            <dt>Incident date / time</dt><dd>{p.incident_date_time || "-"}</dd>
            <dt>Transactions</dt>
            <dd>
              <table className="txn-table">
                <thead><tr><th>Bank</th><th>UTR</th><th>Amount</th><th>When</th></tr></thead>
                <tbody>
                  {p.transactions.map((t, i) => (
                    <tr key={i}><td>{t.bank}</td><td>{t.transaction_id_utr || "-"}</td><td>₹{Number(t.amount).toLocaleString("en-IN")}</td><td>{t.date_time}</td></tr>
                  ))}
                </tbody>
              </table>
            </dd>
            <dt>Suspect details</dt><dd>{p.suspect_details.join("; ")}</dd>
            <dt>Description</dt><dd className="desc">{p.description}</dd>
          </dl>
          <div className="row">
            <CopyButton text={portalAsText(p)} ui={ui} />
            <a className="btn btn--line" target="_blank" rel="noreferrer" href="https://cybercrime.gov.in">{ui.openPortal}</a>
          </div>
          {id && <SendDirect id={id} ui={ui} lang={lang} />}
        </div>
      )}

      {tab === 2 && (
        <div className="panel" role="tabpanel">
          {pack.bank_email.phone && (
            <p className="bank-desk">
              {ui.bankDesk} <a href={`tel:${pack.bank_email.phone.replace(/\s/g, "")}`}><b>{pack.bank_email.phone}</b></a>
              {pack.bank_email.to && <> · {pack.bank_email.to}</>}
            </p>
          )}
          <p className="subject">{pack.bank_email.subject}</p>
          <pre className="script script--plain">{pack.bank_email.body}</pre>
          <div className="row">
            <CopyButton text={`${pack.bank_email.subject}\n\n${pack.bank_email.body}`} ui={ui} />
            <a className="btn btn--line" href={`mailto:${pack.bank_email.to || ""}?subject=${encodeURIComponent(pack.bank_email.subject)}&body=${encodeURIComponent(pack.bank_email.body)}`}>Email</a>
          </div>
        </div>
      )}

      {tab === 3 && (
        <ol className="panel checklist" role="tabpanel">
          {pack.checklist.map((item, i) => (
            <li key={i}>
              <label>
                <input type="checkbox" checked={!!ticked[i]} onChange={() => setTicked({ ...ticked, [i]: !ticked[i] })} />
                <span>{item}</span>
              </label>
            </li>
          ))}
        </ol>
      )}

      {/* What PDF / print shows: all four outputs, plain black on white. Hidden on screen. */}
      <div className="print-sheet">
        <h1>Thagi Report · {id}</h1>
        <h2>{ui.tabs[0]}</h2>
        <pre>{pack.call_script}</pre>
        <h2>{ui.tabs[1]}</h2>
        <pre>{portalAsText(p)}</pre>
        <h2>{ui.tabs[2]}</h2>
        <p>{pack.bank_email.to ? `To: ${pack.bank_email.to}` : ""}{pack.bank_email.phone ? `  ·  ${pack.bank_email.phone}` : ""}</p>
        <p><b>{pack.bank_email.subject}</b></p>
        <pre>{pack.bank_email.body}</pre>
        <h2>{ui.tabs[3]}</h2>
        <ol>{pack.checklist.map((item, i) => <li key={i}>☐ {item}</li>)}</ol>
      </div>

      <button type="button" className="btn btn--line print-hide" onClick={() => window.print()}>{ui.print}</button>
    </section>
  );
}
