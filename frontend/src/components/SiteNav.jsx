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
  { key: "home", href: "/", label: "Home", icon: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z" },
  { key: "app", href: "/report", label: "Complaint", icon: "M9 2.5h6v12H9zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4" },
  { key: "phone", href: "/phone", label: "Keypad phone", icon: "M7 2h10v20H7zM10 18h4M10 6h4M10 9.5h.01M14 9.5h.01M10 13h.01M14 13h.01" },
  { key: "live", href: "/live", label: "Live WhatsApp", icon: "M4 20l1.5-4A8 8 0 1 1 9 19z", wide: true },
];

// The same doors on every page. On a phone they become an app's tab bar at the bottom (Live WhatsApp is a
// big-screen view, so phones leave it out).
export default function SiteNav({ current, onPick }) {
  return (
    <nav className="sitenav" aria-label="Switch view">
      <ul>
        {LINKS.map((l) => (
          <li key={l.key} className={l.wide ? "sitenav__wide" : undefined}>
            <a href={l.href} aria-current={current === l.key ? "page" : undefined}
              onClick={onPick ? (e) => { e.preventDefault(); onPick(l.key); } : undefined}>
              <svg className="sitenav__icon" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                <path d={l.icon} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <span>{l.label}</span>
            </a>
          </li>
        ))}
      </ul>
      <TextSizeButton />
    </nav>
  );
}
