import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import PhoneDemo from "./PhoneDemo.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    {window.location.pathname.startsWith("/phone") ? <PhoneDemo /> : <App />}
  </React.StrictMode>
);

// Lets Android install the app and list it in the Share menu (share an SMS straight into Thagi Report)
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
