// Spoken replies using the browser's own text-to-speech (no key needed).
let muted = false;

export function setMuted(v) {
  muted = v;
  if (v) window.speechSynthesis?.cancel();
}

// each language's own voice only. Reading Bengali, Tamil, Kannada or Marathi text with an English voice gives
// an English accent that is hard to follow, so we never fall back to English for those.
const WANT = {
  en: ["en-IN", "en-GB", "en-US", "en"], hi: ["hi-IN", "hi"], bn: ["bn-IN", "bn-BD", "bn"], mr: ["mr-IN", "mr", "hi-IN", "hi"],
  ta: ["ta-IN", "ta-LK", "ta"], kn: ["kn-IN", "kn"],
};
const RUPEE = { hi: "रुपये ", mr: "रुपये ", bn: "টাকা ", ta: "ரூபாய் ", kn: "ರೂಪಾಯಿ ", en: "rupees " };
const NAME = { hi: "Hindi", bn: "Bengali", mr: "Marathi", ta: "Tamil", kn: "Kannada", en: "English" };

// the language the text is actually written in: a Bengali reply asked to be read as "hi" still gets a Bengali voice,
// and English portal text inside a Bengali chat gets an Indian English voice
export function langOf(text, fallback = "hi") {
  if (/[ঀ-৿]/.test(text)) return "bn";
  if (/[஀-௿]/.test(text)) return "ta";
  if (/[ಀ-೿]/.test(text)) return "kn";
  if (/[ऀ-ॿ]/.test(text)) return fallback === "mr" ? "mr" : "hi";
  if (["bn", "ta", "kn", "mr"].includes(fallback)) return "en"; // Latin text in a regional chat is English
  return fallback;
}

const norm = (c) => (c || "").replace("_", "-").toLowerCase();
// better-sounding voices first: online / natural / Google voices
const rank = (v) => (/natural|online|neural|google/i.test(v.name) ? 0 : 1) + (v.localService ? 0.5 : 0);

function pickVoice(lang) {
  const voices = window.speechSynthesis?.getVoices() || [];
  for (const code of WANT[lang] || WANT.hi) {
    const c = norm(code);
    const hits = voices.filter((x) => (c.includes("-") ? norm(x.lang) === c : norm(x.lang).split("-")[0] === c));
    if (hits.length) return hits.sort((a, b) => rank(a) - rank(b))[0];
  }
  return null;
}

// voices often arrive a moment after the page loads; wait for them once instead of speaking with the default voice
let ready = null;
function voicesReady() {
  if (ready) return ready;
  ready = new Promise((resolve) => {
    const s = window.speechSynthesis;
    if (!s || s.getVoices().length) return resolve();
    const t = setTimeout(resolve, 1500);
    s.addEventListener?.("voiceschanged", () => {
      clearTimeout(t);
      resolve();
    }, { once: true });
  });
  return ready;
}

let warned = {};
function warnMissing(lang) {
  if (warned[lang] || typeof document === "undefined") return;
  warned[lang] = true;
  const el = document.createElement("div");
  el.setAttribute("role", "status");
  el.textContent = `This device has no ${NAME[lang]} voice, so replies are shown but not read aloud. ` +
    `Open the app in Microsoft Edge, or add the ${NAME[lang]} voice in your phone's text-to-speech settings.`;
  el.style.cssText = "position:fixed;left:50%;bottom:96px;transform:translateX(-50%);max-width:92vw;z-index:9999;" +
    "background:#121211;color:#FFFFEB;padding:12px 16px;border-radius:12px;font:15px/1.4 system-ui,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.25)";
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 9000);
}

export async function speak(text, lang = "hi") {
  if (muted || !text || !window.speechSynthesis) return;
  window.speechSynthesis.cancel();
  await voicesReady();
  const want = langOf(text, lang);
  const voice = pickVoice(want);
  if (!voice && want !== "en" && !(want === "hi" && !/[\u0900-\u097F]/.test(text))) {
    warnMissing(want); // no voice for this language: stay silent rather than read it in an English accent
    return;
  }
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text.replace(/₹/g, RUPEE[want] || "rupees "));
    if (voice) u.voice = voice;
    u.lang = voice?.lang || (WANT[want] || WANT.hi)[0];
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
  window.speechSynthesis.getVoices();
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
