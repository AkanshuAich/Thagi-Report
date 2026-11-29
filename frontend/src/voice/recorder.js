// Microphone helper: measures loudness for the listening rings, and (when the
// Wispr Flow API key is set on the server) records 16 kHz mono WAV for /api/transcribe.

export async function openMic({ onLevel, record = false }) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 512;
  source.connect(analyser);

  const chunks = [];
  let processor = null;
  if (record) {
    processor = ctx.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (e) => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    source.connect(processor);
    processor.connect(ctx.destination);
  }

  const buf = new Uint8Array(analyser.fftSize);
  let raf = 0;
  let noisyFrames = 0;
  let frames = 0;
  const tick = () => {
    analyser.getByteTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += ((v - 128) / 128) ** 2;
    const level = Math.sqrt(sum / buf.length);
    frames += 1;
    if (level > 0.25) noisyFrames += 1;
    onLevel?.(level);
    raf = requestAnimationFrame(tick);
  };
  tick();

  return {
    // share of time the room was very loud: used to warn about background noise
    noiseRatio: () => (frames ? noisyFrames / frames : 0),
    async stop() {
      cancelAnimationFrame(raf);
      stream.getTracks().forEach((t) => t.stop());
      processor?.disconnect();
      const rate = ctx.sampleRate;
      await ctx.close();
      if (!record) return null;
      return encodeWav16k(chunks, rate);
    },
  };
}

function encodeWav16k(chunks, inputRate) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const joined = new Float32Array(total);
  let off = 0;
  for (const c of chunks) {
    joined.set(c, off);
    off += c.length;
  }
  const ratio = inputRate / 16000;
  const outLen = Math.floor(joined.length / ratio);
  const pcm = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const s = Math.max(-1, Math.min(1, joined[Math.floor(i * ratio)]));
    pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  const header = new ArrayBuffer(44);
  const v = new DataView(header);
  const w = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  w(0, "RIFF");
  v.setUint32(4, 36 + pcm.byteLength, true);
  w(8, "WAVE");
  w(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true);
  v.setUint32(28, 32000, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  w(36, "data");
  v.setUint32(40, pcm.byteLength, true);
  const bytes = new Uint8Array(44 + pcm.byteLength);
  bytes.set(new Uint8Array(header), 0);
  bytes.set(new Uint8Array(pcm.buffer), 44);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
