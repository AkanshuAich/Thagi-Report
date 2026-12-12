import { useEffect, useState } from "react";

// Bigger text for people who find small print hard. Remembered on this phone.
export function useBigText() {
  const [big, setBig] = useState(() => {
    try {
      return localStorage.getItem("thagi-big-text") === "1";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    document.documentElement.dataset.size = big ? "big" : "normal";
    try {
      localStorage.setItem("thagi-big-text", big ? "1" : "0");
    } catch {
      /* private window */
    }
  }, [big]);
  return [big, setBig];
}

export function TextSizeButton() {
  const [big, setBig] = useBigText();
  return (
    <button type="button" className="btn btn--line btn--small textsize" aria-pressed={big} onClick={() => setBig(!big)}
      title={big ? "Normal text" : "Bada text"} aria-label={big ? "Normal text size" : "Bigger text"}>
      <span aria-hidden="true">A</span><span aria-hidden="true" className="textsize__big">A</span>
    </button>
  );
}

const LINKS = [
  { key: "app", href: "/", label: "Complaint" },
  { key: "phone", href: "/phone", label: "Keypad phone" },
  { key: "live", href: "/live", label: "Live WhatsApp" },
];

// The same three doors on every page: the app, the keypad line and the live WhatsApp chat.
export default function SiteNav({ current, onPick }) {
  return (
    <nav className="sitenav" aria-label="Switch view">
      <ul>
        {LINKS.map((l) => (
          <li key={l.key}>
            <a href={l.href} aria-current={current === l.key ? "page" : undefined}
              onClick={onPick ? (e) => { e.preventDefault(); onPick(l.key); } : undefined}>{l.label}</a>
          </li>
        ))}
      </ul>
      <TextSizeButton />
    </nav>
  );
}
