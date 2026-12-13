import { useEffect, useState } from "react";
import { loadFlow } from "./flowStore.js";
import { LANGUAGES, UI } from "./content.js";

// The name and the promise, in each language people learn to read and speak in. They take turns on their own;
// tapping a language starts the complaint in it.
const HERO = [
  { code: "hi", name: "ठगी रिपोर्ट", line: "बोल दो, कंप्लेंट तैयार।" },
  { code: "bn", name: "ঠগি রিপোর্ট", line: "বলে দিন, অভিযোগ তৈরি।" },
  { code: "ta", name: "தகி ரிப்போர்ட்", line: "சொல்லுங்கள், புகார் தயார்." },
  { code: "mr", name: "ठगी रिपोर्ट", line: "बोला, तक्रार तयार." },
  { code: "kn", name: "ಠಗಿ ರಿಪೋರ್ಟ್", line: "ಹೇಳಿ, ದೂರು ಸಿದ್ಧ." },
  { code: "en", name: "Thagi Report", line: "Just speak. Your complaint is ready." },
];
const STILL = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function Seal() {
  return (
    <div className="home__seal" aria-hidden="true">
      <svg className="home__ring" viewBox="0 0 200 200">
        <defs><path id="home-ring" d="M100,100 m-82,0 a82,82 0 1,1 164,0 a82,82 0 1,1 -164,0" /></defs>
        <text><textPath href="#home-ring" textLength="510" lengthAdjust="spacing">BOLIYE ✦ HUM SUN RAHE HAIN ✦ BOLIYE ✦</textPath></text>
      </svg>
      <span className="home__core">
        <svg viewBox="0 0 24 24" width="54" height="54">
          <rect x="9" y="2.5" width="6" height="12" rx="3" fill="currentColor" />
          <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      </span>
    </div>
  );
}

export default function Home({ lang, onStart }) {
  const ui = (UI[lang] || UI.hi).home;
  const [i, setI] = useState(0);
  const [paused, setPaused] = useState(false);
  const [resume] = useState(() => {
    const saved = loadFlow();
    return Boolean(saved?.kase);
  });

  useEffect(() => {
    if (paused || STILL) return undefined;
    const id = setInterval(() => setI((n) => (n + 1) % HERO.length), 2600);
    return () => clearInterval(id);
  }, [paused]);

  const shown = HERO[i];
  return (
    <main className="home">
      <section className="home__hero" aria-labelledby="home-name">
        <div className="home__text">
          <h1 id="home-name" className="home__name" aria-label="Thagi Report">
            <span key={`n${i}`} className="home__swap" lang={shown.code}>{shown.name}</span>
          </h1>
          <p className="home__line" aria-live="off">
            <span key={`l${i}`} className="home__swap home__swap--late" lang={shown.code}>{shown.line}</span>
          </p>
          <p className="home__lead">{ui.lead}</p>

          <div className="home__cta">
            <button type="button" className="btn btn--ink home__start" onClick={() => onStart()}>
              {resume ? ui.resume : ui.start}
            </button>
            <a className="btn btn--alert home__call" href="tel:1930">{ui.call}</a>
          </div>

          <div className="home__langs" role="group" aria-label={ui.pick}
            onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
            <span className="home__pick">{ui.pick}</span>
            {LANGUAGES.map(([code, name]) => (
              <button key={code} type="button" lang={code}
                className={`home__chip ${HERO[i].code === code ? "is-on" : ""}`}
                onClick={() => onStart(code)}>{name}</button>
            ))}
          </div>
        </div>
        <Seal />
      </section>

      <section className="home__caps" aria-labelledby="home-caps">
        <h2 id="home-caps">{ui.capsTitle}</h2>
        <ul>
          {ui.caps.map(([icon, title, body]) => (
            <li key={title}>
              <span className="home__icon" aria-hidden="true">{icon}</span>
              <div>
                <h3>{title}</h3>
                <p>{body}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <p className="home__trust">{ui.trust}</p>
    </main>
  );
}
