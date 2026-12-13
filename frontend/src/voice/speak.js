// Spoken replies using the browser's own text-to-speech (no key needed).
let muted = false;

export function setMuted(v) {
  muted = v;
  if (v) window.speechSynthesis?.cancel();
}

// each language's own voice first; if the phone has none, the nearest one we can say it in
const WANT = {
  en: ["en-IN", "en-GB", "en-US"], hi: ["hi-IN", "en-IN"], bn: ["bn-IN", "bn-BD"], mr: ["mr-IN", "hi-IN"],
  ta: ["ta-IN", "ta-LK"], kn: ["kn-IN"],
};

function pickVoice(lang) {
  const voices = window.speechSynthesis?.getVoices() || [];
  const want = WANT[lang] || WANT.hi;
  for (const code of want) {
    const v = voices.find((x) => x.lang?.replace("_", "-") === code);
    if (v) return v;
  }
  return null;
}

export function speak(text, lang = "hi") {
  if (muted || !text || !window.speechSynthesis) return Promise.resolve();
  window.speechSynthesis.cancel();
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text.replace(/₹/g, "rupees "));
    const voice = pickVoice(lang);
    if (voice) u.voice = voice;
    u.lang = voice?.lang || (WANT[lang] || WANT.hi)[0];
    u.rate = 0.95;
    // some browsers never fire onend: give up after a generous estimate of the speaking time
    const guard = setTimeout(resolve, 2500 + text.length * 90);
    const done = () => {
      clearTimeout(guard);
      resolve();
    };
    u.onend = done;
    u.onerror = done;
    window.speechSynthesis.speak(u);
  });
}

export function stopSpeaking() {
  window.speechSynthesis?.cancel();
}

// some browsers load voices late
if (typeof window !== "undefined" && window.speechSynthesis) {
  window.speechSynthesis.onvoiceschanged = () => {};
  // iPhone and iPad only let a page speak once speech has been started by a tap. Our replies are spoken after
  // the server answers (not inside the tap), so iOS stays silent. Saying nothing, silently, on the first tap
  // unlocks speech for the rest of the visit.
  const unlock = () => {
    try {
      const u = new SpeechSynthesisUtterance(" ");
      u.volume = 0;
      window.speechSynthesis.speak(u);
      window.speechSynthesis.resume();
    } catch {
      /* nothing to unlock on this browser */
    }
    ["touchend", "click", "keydown"].forEach((e) => document.removeEventListener(e, unlock, true));
  };
  ["touchend", "click", "keydown"].forEach((e) => document.addEventListener(e, unlock, true));
}
