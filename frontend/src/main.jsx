import React from "react";
import { createRoot } from "react-dom/client";
import Shell from "./Shell.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Shell />
  </React.StrictMode>
);

// Lets Android install the app and list it in the Share menu (share an SMS straight into Thagi Report)
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
