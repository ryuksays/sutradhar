/* Sutradhar extension: background service worker.
 * Toolbar click -> capture this page (cleaned on the device) -> open the side panel to read it.
 * Right-click on selected text -> read just the selection.
 * Nothing is captured until the user clicks; nothing is stored beyond this browser session. */
"use strict";

const MAX_HTML = 1400000; // stay under the server's 1.5 MB limit

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "read-selection", title: "Read selection with Sutradhar", contexts: ["selection"] });
});

// Runs inside the page. Clones the document and removes everything that is never read or private.
function capturePage() {
  const doc = document.documentElement.cloneNode(true);
  doc.querySelectorAll("form").forEach((f) => { if (f.querySelector("input[type=password i]")) f.remove(); }); // login forms: never sent
  doc.querySelectorAll("script, style, noscript, template, svg, canvas, iframe, object, embed, video, audio, img, picture, input, textarea, select, option, button")
    .forEach((n) => n.remove());
  let html = "<!doctype html>" + doc.outerHTML;
  return { html, url: location.href, title: document.title, text: (document.body && document.body.innerText || "").slice(0, 60000) };
}

async function openWith(tab, request) {
  await chrome.storage.session.set({ request: { ...request, tabId: tab.id, at: Date.now() } });
  await chrome.sidePanel.open({ tabId: tab.id });
}

chrome.action.onClicked.addListener(async (tab) => {
  // Open first (needs the click's user gesture), then capture.
  await chrome.sidePanel.open({ tabId: tab.id });
  try {
    const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: capturePage });
    const page = res && res.result;
    if (!page) throw new Error("empty");
    const body = page.html.length <= MAX_HTML
      ? { source: "html", html: page.html, page_url: page.url.startsWith("http") ? page.url : undefined }
      : { source: "text", text: page.text };
    await chrome.storage.session.set({ request: { body, title: page.title, tabId: tab.id, at: Date.now() } });
  } catch (e) {
    await chrome.storage.session.set({ request: { error: "Sutradhar can't read this kind of page (for example Chrome's own pages or the Web Store). Try a normal website.", tabId: tab.id, at: Date.now() } });
  }
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "read-selection" || !tab) return;
  const text = (info.selectionText || "").trim().slice(0, 60000);
  await openWith(tab, { body: { source: "text", text }, title: "Selected text" });
});

// Message from the side panel: capture the tab again after "Next page" navigates it.
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg && msg.type === "capture" && Number.isInteger(msg.tabId)) {
    chrome.scripting.executeScript({ target: { tabId: msg.tabId }, func: capturePage })
      .then(([res]) => reply({ ok: true, page: res && res.result }))
      .catch(() => reply({ ok: false }));
    return true; // async reply
  }
  return false;
});
