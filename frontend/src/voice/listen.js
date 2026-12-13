// Hands-free listening with the browser's own speech recognition (Chrome, Edge, Android).
// Used only when the person turns on hands-free mode; typing and any dictation tool keep working.

export function canListen() {
  return typeof window !== "undefined" && !!(window.SpeechRecognition || window.webkitSpeechRecognition);
}

let current = null;

export function listenOnce(lang = "hi", { onStart } = {}) {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Rec) return Promise.resolve(null);
  stopListening();
  return new Promise((resolve) => {
    const rec = new Rec();
    current = rec;
    rec.lang = { en: "en-IN", hi: "hi-IN", bn: "bn-IN", mr: "mr-IN", ta: "ta-IN", kn: "kn-IN" }[lang] || "hi-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    let said = null;
    rec.onstart = () => onStart?.();
    rec.onresult = (e) => {
      said = Array.from(e.results).map((r) => r[0].transcript).join(" ").trim();
    };
    rec.onerror = () => {};
    rec.onend = () => {
      if (current === rec) current = null;
      resolve(said);
    };
    try {
      rec.start();
    } catch {
      resolve(null);
    }
  });
}

export function stopListening() {
  try {
    current?.abort();
  } catch {
    /* already stopped */
  }
  current = null;
}
