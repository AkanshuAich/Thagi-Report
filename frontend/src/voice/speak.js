// Spoken replies using the browser's own text-to-speech (no key needed).
let muted = false;

export function setMuted(v) {
  muted = v;
  if (v) window.speechSynthesis?.cancel();
}

function pickVoice(lang) {
  const voices = window.speechSynthesis?.getVoices() || [];
  const want = lang === "en" ? ["en-IN", "en-GB", "en-US"] : ["hi-IN", "en-IN"];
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
    u.lang = voice?.lang || (lang === "en" ? "en-IN" : "hi-IN");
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
}
