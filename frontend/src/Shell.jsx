import { useEffect, useState } from "react";
import App from "./App.jsx";
import Home from "./Home.jsx";
import { loadFlow } from "./flowStore.js";
import PhoneDemo from "./PhoneDemo.jsx";
import LiveView from "./LiveView.jsx";
import SiteNav from "./components/SiteNav.jsx";
import { stopSpeaking } from "./voice/speak.js";

// One page with four views under the same bar: the home page, the complaint app, the keypad phone and the live
// WhatsApp mirror. Switching never reloads, and each view keeps its place, so a demo can jump between them and back.
const viewOf = (path) =>
  path.startsWith("/phone") ? "phone"
    : path.startsWith("/live") || path.startsWith("/chat") ? "live"          // old /chat links open the live chat
      : path.startsWith("/report") || path.startsWith("/share") ? "app"     // /share: an SMS shared from Messages
        : "home";
const PATHS = { home: "/", app: "/report", phone: "/phone", live: "/live" };

export default function Shell() {
  const [view, setView] = useState(() => viewOf(window.location.pathname));
  const [startLang, setStartLang] = useState(null);                       // a language picked on the home page
  const homeLang = loadFlow()?.lang || "hi";
  const [opened, setOpened] = useState(() => ({ [viewOf(window.location.pathname)]: true }));

  function go(next) {
    if (next === view) return;
    stopSpeaking();
    window.history.pushState({}, "", PATHS[next]);
    setView(next);
    setOpened((o) => ({ ...o, [next]: true }));
    window.scrollTo(0, 0);
  }

  useEffect(() => {
    const onPop = () => {
      const v = viewOf(window.location.pathname);
      setView(v);
      setOpened((o) => ({ ...o, [v]: true }));
    };
    // links inside the views (/, /report, /phone, /live) switch views too, without a reload
    const onClick = (e) => {
      const a = e.target.closest?.("a[href]");
      if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin || !["/", "/report", "/phone", "/live"].includes(url.pathname)) return;
      e.preventDefault();
      go(viewOf(url.pathname));
    };
    window.addEventListener("popstate", onPop);
    document.addEventListener("click", onClick);
    return () => {
      window.removeEventListener("popstate", onPop);
      document.removeEventListener("click", onClick);
    };
  });

  return (
    <>
      <header className="shellbar">
        <SiteNav current={view} onPick={go} />
      </header>
      {view === "home" && (
        <Home lang={homeLang} onStart={(code) => { if (code) setStartLang({ code, at: Date.now() }); go("app"); }} />
      )}
      {opened.app && <div hidden={view !== "app"}><App startLang={startLang} /></div>}
      {opened.phone && <div hidden={view !== "phone"}><PhoneDemo /></div>}
      {opened.live && <div hidden={view !== "live"}><LiveView /></div>}
    </>
  );
}
