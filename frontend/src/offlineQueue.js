// Keeps the story (text or recorded audio) on the phone when there is no internet,
// and hands it back when the connection returns. Uses IndexedDB because audio can be large.
const DB = "thagi-report";
const STORE = "pending";

function open() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx(mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const result = fn(t.objectStore(STORE));
    t.oncomplete = () => resolve(result?.result ?? result);
    t.onerror = () => reject(t.error);
  });
}

export async function queueRequest(path, body) {
  try {
    await tx("readwrite", (s) => s.add({ path, body, at: Date.now() }));
  } catch {
    /* private mode: nothing we can do, the UI still shows the message */
  }
}

export async function takePending() {
  try {
    const items = await tx("readonly", (s) => s.getAll());
    await tx("readwrite", (s) => s.clear());
    return items || [];
  } catch {
    return [];
  }
}

export async function pendingCount() {
  try {
    return (await tx("readonly", (s) => s.count())) || 0;
  } catch {
    return 0;
  }
}
