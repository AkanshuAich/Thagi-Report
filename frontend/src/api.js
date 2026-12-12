// Small API client. If the network is down, the request is queued and sent later.
import { queueRequest } from "./offlineQueue.js";

export class OfflineError extends Error {}

async function post(path, body, { queueIfOffline = false } = {}) {
  if (!navigator.onLine && queueIfOffline) {
    await queueRequest(path, body);
    throw new OfflineError("offline");
  }
  let res;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (err) {
    if (queueIfOffline) {
      await queueRequest(path, body);
      throw new OfflineError("offline");
    }
    throw err;
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok && res.status !== 503) throw new Error(data.detail || `Request failed (${res.status})`);
  return { status: res.status, ...data };
}

export const api = {
  health: () => fetch("/api/health").then((r) => r.json()),
  vocabulary: () => fetch("/api/vocabulary").then((r) => r.json()),
  analyze: (text, kase, source, ui_lang) => post("/api/analyze", { text, case: kase, source, ui_lang }, { queueIfOffline: true }),
  confirm: (kase) => post("/api/confirm", { case: kase }),
  correct: (kase, text) => post("/api/correct", { case: kase, text }),
  answer: (kase, field, text) => post("/api/answer", { case: kase, field, text }),
  sms: (kase, sms, force = false) => post("/api/sms", { case: kase, sms, force }),
  smsMatch: (kase, text, from_number, spoken = false) => post("/api/sms/match", { case: kase, text, from_number, spoken }),
  smsUtr: (kase, text) => post("/api/sms/utr", { case: kase, text }),
  smsConfirm: (kase, choices) => post("/api/sms/confirm", { case: kase, choices }),
  smsInbound: (from, body) => post("/api/sms/inbound", { From: from, Body: body }),
  phoneReply: (kase, complaint_id) => post("/api/phone/reply", { case: kase, complaint_id }),
  intent: (text) => post("/api/intent", { text }),
  complaint: (kase) => post("/api/complaint", { case: kase }),
  transcribe: (audio_b64, language) => post("/api/transcribe", { audio_b64, language }, { queueIfOffline: true }),
  complaints: () => fetch("/api/complaints").then((r) => r.json()),
  complaintDetail: (id) => fetch(`/api/complaints/${id}`).then((r) => r.json()),
  chat: (chatId, text, forwarded = false) => post("/api/chat", { chat_id: chatId, text, forwarded }),
  chatReset: (chatId) => post("/api/chat/reset", { chat_id: chatId, text: "" }),
  scamCheck: (text, language) => post("/api/scam-check", { text, language }),
  portalSteps: (id) => fetch(`/api/complaints/${id}/portal`).then((r) => r.json()),
  intakeUrl: (id) => `/api/complaints/${id}/intake.json`,
  channels: (lang) => fetch(`/api/channels?lang=${lang}`).then((r) => r.json()),
  send: (id, channel) => post(`/api/complaints/${id}/send`, { channel, consent: true }),
};
