// Minimal service worker so the app can be installed on Android and appear in the Share menu.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
