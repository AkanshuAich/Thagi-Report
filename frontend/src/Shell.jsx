import { useEffect, useState } from "react";
import App from "./App.jsx";
import PhoneDemo from "./PhoneDemo.jsx";
import LiveView from "./LiveView.jsx";
import SiteNav from "./components/SiteNav.jsx";
import { stopSpeaking } from "./voice/speak.js";

// One page with three views under the same bar: the complaint app, the keypad phone and the live WhatsApp mirror.
// Switching never reloads, and each view keeps its place, so a demo can jump between them and come back.
const viewOf = (path) =>
  path.startsWith("/phone") ? "phone" : path.startsWith("/live") || path.startsWith("/chat") ? "live" : "app"; // old /chat links open the live chat
const PATHS = { app: "/", phone: "/phone", live: "/live" };

export default function Shell() {
  const [view, setView] = useState(() => viewOf(window.location.pathname));
  const [opened, setOpened] = useState(() => ({ [viewOf(window.location.pathname)]: true }));

  function go(next) {
    if (next === view) return;
    stopSpeaking();
    window.history.pushState({}, "", PATHS[next] + (next === "app" ? window.location.search : ""));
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
    // links inside the views (/, /phone, /live) switch views too, without a reload
    const onClick = (e) => {
      const a = e.target.closest?.("a[href]");
      if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin || !["/", "/phone", "/live"].includes(url.pathname)) return;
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
      {opened.app && <div hidden={view !== "app"}><App /></div>}
      {opened.phone && <div hidden={view !== "phone"}><PhoneDemo /></div>}
      {opened.live && <div hidden={view !== "live"}><LiveView /></div>}
    </>
  );
}
