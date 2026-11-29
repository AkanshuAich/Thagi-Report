import { useEffect, useState } from "react";
import { api } from "../api.js";
import { FRAUD_NAMES } from "../content.js";

export default function History({ ui, onOpen, refreshKey }) {
  const [items, setItems] = useState([]);
  useEffect(() => {
    api.complaints().then((d) => setItems(d.items || [])).catch(() => setItems([]));
  }, [refreshKey]);

  return (
    <details className="history">
      <summary>{ui.history} ({items.length})</summary>
      {items.length === 0 ? (
        <p className="muted">{ui.noHistory}</p>
      ) : (
        <ul>
          {items.map((c) => (
            <li key={c.id}>
              <button type="button" className="history__item" onClick={() => onOpen(c.id)}>
                <span className="history__id">{c.id}</span>
                <span>{FRAUD_NAMES[c.fraud_type] || "Fraud"}</span>
                <span className="history__amt">₹{Number(c.total || 0).toLocaleString("en-IN")}</span>
                <span className="muted">{c.created_at?.replace("T", " ")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
