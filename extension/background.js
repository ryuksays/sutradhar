/* Sutradhar extension: background service worker.
 * - Carries the orb's API calls to the Sutradhar server (the page itself never talks to it, so page rules don't block it).
 * - Toolbar button: shows the orb on this page (also on tabs opened before install) and starts it.
 * - Right-click on selected text: the orb reads just the selection.
 * Nothing is sent until the person taps; on private pages the page side never sends anything. */
"use strict";

const BASE = "https://sutradhar-r4hz5pd4ra-el.a.run.app";
const PATHS = new Set(["/api/map", "/api/tts", "/api/summary", "/api/focus"]);
const MAX_BODY = 1600000;                 // the server takes up to 1.5 MB of page
const MAX_TIMEOUT_MS = 90000;

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "read-selection", title: "Read selection with Sutradhar", contexts: ["selection"] });
});

async function callApi(msg) {
  const body = JSON.stringify(msg.body || {});
  if (body.length > MAX_BODY) return { ok: false, code: "TOO_LARGE", message: "This page is too large to read in one go. Select a part, then tap the orb.", retryable: false };
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), Math.min(Math.max(Number(msg.timeoutMs) || 30000, 1000), MAX_TIMEOUT_MS));
  let res;
  try {
    res = await fetch(BASE + msg.path, { method: "POST", headers: { "Content-Type": "application/json" }, body, signal: ctl.signal });
  } catch (e) {
    return e && e.name === "AbortError"
      ? { ok: false, code: "TIMEOUT", message: "That took too long.", retryable: true }
      : { ok: false, code: navigator.onLine === false ? "OFFLINE" : "NETWORK", message: "Couldn't reach Sutradhar.", retryable: true };
  } finally { clearTimeout(timer); }
  if (!res.ok) {
    let err = null;
    try { err = (await res.json()).error; } catch (_) { /* not JSON */ }
    return { ok: false, code: (err && err.code) || `HTTP_${res.status}`, message: (err && err.message) || "Something went wrong on our side.",
             retryable: err ? !!err.retryable : res.status >= 500 };
  }
  if (!msg.audio) return { ok: true, json: await res.json() };
  const bytes = new Uint8Array(await res.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return { ok: true, b64: btoa(bin), type: res.headers.get("content-type") || "audio/mpeg", model: res.headers.get("X-Sutradhar-Model") || "" };
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg || msg.type !== "api" || sender.id !== chrome.runtime.id || !PATHS.has(msg.path)) return false;
  callApi(msg).then(reply, () => reply({ ok: false, code: "NETWORK", message: "Couldn't reach Sutradhar.", retryable: true }));
  return true;                            // answers later
});

/** Make sure the page side is there (tabs opened before install have none), then show the orb. */
async function show(tab, read) {
  if (!tab || typeof tab.id !== "number") return false;
  let ready = false;
  try { ready = !!(await chrome.tabs.sendMessage(tab.id, { type: "ping" })); } catch (_) { ready = false; }
  if (!ready) {
    try {
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["host.js", "sutradhar.js"] });
    } catch (_) {
      // Chrome's own pages and the Web Store can't be read by any extension: say so on the button.
      await chrome.action.setBadgeText({ tabId: tab.id, text: "!" });
      await chrome.action.setTitle({ tabId: tab.id, title: "Sutradhar can't read this kind of page (for example Chrome's own pages). Try a normal website." });
      return false;
    }
  }
  try { await chrome.tabs.sendMessage(tab.id, { type: "show", read: !!read }); return true; } catch (_) { return false; }
}

chrome.action.onClicked.addListener((tab) => { show(tab, true); });
chrome.contextMenus.onClicked.addListener((info, tab) => { if (info.menuItemId === "read-selection") show(tab, true); });
