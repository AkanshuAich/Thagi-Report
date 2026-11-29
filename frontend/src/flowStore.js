// Keeps the complaint in progress on this phone for a few hours, so the person can
// switch to the Messages app, share an SMS back, and continue where they were.
// Browser storage can be missing (private mode), so every call is wrapped.
const KEY = "thagi-flow";
const MAX_AGE_MS = 3 * 60 * 60 * 1000;

export function saveFlow(state) {
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...state, at: Date.now() }));
  } catch {
    /* storage unavailable: the app still works, it just won't resume */
  }
}

export function loadFlow() {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (Date.now() - (data.at || 0) > MAX_AGE_MS) {
      localStorage.removeItem(KEY);
      return null;
    }
    return data;
  } catch {
    return null;
  }
}

export function clearFlow() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* nothing to clear */
  }
}

// Android "Share" from the Messages app opens /share?text=… (see manifest.webmanifest).
export function takeSharedText() {
  try {
    const url = new URL(window.location.href);
    const text = [url.searchParams.get("text"), url.searchParams.get("title")].filter(Boolean).join("\n");
    if (url.pathname === "/share" || text) {
      window.history.replaceState(null, "", "/");
    }
    return text.trim();
  } catch {
    return "";
  }
}
