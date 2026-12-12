/* Sutradhar extension: the page side.
 * Runs just before the overlay (sutradhar.js) in the same isolated world and hands it globalThis.SutradharHost:
 * API calls through the background worker, extension storage, hide rules, private-site rules and the page snapshot.
 * The orb shows on every page but nothing is read or sent until the person taps it.
 * On private pages (chats, mail, banking, any page with a sign-in box on screen) nothing is ever sent: the overlay
 * reads only the selected text, with the device's own voice. */
"use strict";
(() => {
  if (globalThis.SutradharHost) return;                       // injected twice: the first copy wins

  const ATTR = "data-sutradhar-id";
  const MAX_TAGGED = 20000, MAX_HTML = 1400000, MAX_TEXT = 60000, MAX_HIDE_RULES = 500;
  // Same block elements the server treats as blocks (backend/app/segmenter.py BLOCK_TAGS).
  const BLOCKS = "p,h1,h2,h3,h4,h5,h6,li,blockquote,pre,figcaption,dd,dt,td,th,caption,summary,div,section,article,main,"
    + "header,footer,nav,aside,ul,ol,table,tr,figure,details,address,dl";
  const DROP = "script,style,noscript,template,svg,canvas,iframe,object,embed,video,audio,img,picture,input,textarea,"
    + "select,option,button,link,meta,sutradhar-overlay";
  const HIDE_KEY = "sutradhar:hide";
  const HOSTNAME = location.hostname.toLowerCase();

  // Private: never sent anywhere. Hosts, then paths on social sites where only the messages are private.
  const PRIVATE_HOSTS = [
    /(^|\.)web\.whatsapp\.com$/, /(^|\.)mail\.google\.com$/, /(^|\.)outlook\.(live|office|office365)\.com$/,
    /(^|\.)mail\.yahoo\.com$/, /(^|\.)mail\.proton\.me$/, /(^|\.)web\.telegram\.org$/, /(^|\.)messenger\.com$/,
    /(^|\.)accounts\.google\.com$/, /(^|\.)myaccount\.google\.com$/, /(^|\.)pay\.google\.com$/, /(^|\.)paypal\.com$/,
    /(^|\.)paytm\.com$/, /(^|\.)phonepe\.com$/, /bank/, /netbanking/, /(^|\.)onlinesbi\.sbi$/, /(^|\.)sbi\.co\.in$/,
    /(^|\.)icicidirect\.com$/, /(^|\.)kotak\.com$/, /(^|\.)hdfcsec\.com$/, /(^|\.)zerodha\.com$/, /(^|\.)groww\.in$/,
    /(^|\.)upstox\.com$/, /(^|\.)docs\.google\.com$/, /(^|\.)drive\.google\.com$/, /(^|\.)teams\.microsoft\.com$/,
    /(^|\.)slack\.com$/, /(^|\.)discord\.com$/,
    /*TEST-PRIVATE*/
  ];
  const PRIVATE_PATHS = [
    [/(^|\.)facebook\.com$/, /^\/messages/], [/(^|\.)instagram\.com$/, /^\/direct/],
    [/(^|\.)linkedin\.com$/, /^\/messaging/], [/(^|\.)(x|twitter)\.com$/, /^\/(messages|i\/chat)/],
  ];
  function isPrivate() {
    if (PRIVATE_HOSTS.some((re) => re.test(HOSTNAME))) return true;
    if (PRIVATE_PATHS.some(([h, p]) => h.test(HOSTNAME) && p.test(location.pathname))) return true;
    // A sign-in page: a password box on screen and little else to read. (An article with a small sign-in box in
    // the corner is still read; that box is never sent, because forms with passwords are cut from the snapshot.)
    const pw = document.querySelector('input[type="password" i]');
    if (!pw || (pw.checkVisibility && !pw.checkVisibility())) return false;
    return ((document.body && document.body.innerText) || "").trim().length < 2000;
  }

  // Number the page's blocks so the server's answer can point back at the real lines (idempotent per page).
  let counter = 0;
  function tagBlocks() {
    const els = document.body ? document.body.querySelectorAll(BLOCKS) : [];
    const n = Math.min(els.length, MAX_TAGGED);
    for (let i = 0; i < n; i++) {
      const el = els[i];
      if (!el.hasAttribute(ATTR)) el.setAttribute(ATTR, "x" + (++counter).toString(36));
    }
    return { els, n };
  }

  // A cleaned copy of the page: no scripts, media, forms with passwords, or anything hidden on screen.
  function snapshot() {
    if (!document.body) return null;
    const { els, n } = tagBlocks();
    const hidden = new Set();
    for (let i = 0; i < n; i++) {
      const el = els[i];
      if (el.checkVisibility && !el.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true })) hidden.add(el.getAttribute(ATTR));
    }
    const doc = document.documentElement.cloneNode(true);
    doc.querySelectorAll("form").forEach((f) => { if (f.querySelector('input[type="password" i]')) f.remove(); });
    doc.querySelectorAll(DROP).forEach((x) => x.remove());
    if (hidden.size) doc.querySelectorAll(`[${ATTR}]`).forEach((x) => { if (hidden.has(x.getAttribute(ATTR))) x.remove(); });
    const html = "<!doctype html>" + doc.outerHTML;
    const pageUrl = /^https?:/.test(location.href) ? location.href : undefined;
    if (html.length <= MAX_HTML) return { source: "html", html, page_url: pageUrl };
    const text = (document.body.innerText || "").trim().slice(0, MAX_TEXT);
    return text ? { source: "text", text } : null;
  }

  async function call(msg) {
    try {
      const r = await chrome.runtime.sendMessage(msg);
      return r || { ok: false, code: "NETWORK", message: "Couldn't reach Sutradhar.", retryable: true };
    } catch (_) {
      return { ok: false, code: "RELOAD", message: "Sutradhar was just updated. Reload this page to use it again.", retryable: false };
    }
  }

  const store = {
    async get(key) { try { const o = await chrome.storage.local.get(key); return o[key] ?? null; } catch (_) { return null; } },
    async set(key, value) { try { await chrome.storage.local.set({ [key]: value }); } catch (_) { /* storage full: fine */ } },
  };
  async function hiddenHere() {
    const m = (await store.get(HIDE_KEY)) || {};
    const until = m[HOSTNAME];
    return until === -1 || (typeof until === "number" && until > Date.now());
  }
  const overlayEl = () => document.querySelector("sutradhar-overlay");

  // A tap can clear the selection (phones do), so private reading may use one made in the last 15 seconds.
  // It stays in this script's memory only.
  let lastSel = "", lastSelAt = 0;
  document.addEventListener("selectionchange", () => {
    const t = String(getSelection() || "").trim();
    if (t) { lastSel = t.slice(0, MAX_TEXT); lastSelAt = Date.now(); }
  }, { passive: true });
  const liveSelection = () => String(getSelection() || "").trim().slice(0, MAX_TEXT);

  let mountFn = null, mounted = false;
  function mountOnce() { if (!mounted && mountFn) { mounted = true; mountFn(); } }

  const Host = {
    api: (path, body, opts) => call({ type: "api", path, body, timeoutMs: opts && opts.timeoutMs, audio: !!(opts && opts.audio) }),
    store,
    isPrivate,
    selection: () => liveSelection() || (Date.now() - lastSelAt < 15000 ? lastSel : ""),
    /** What to send when the orb is tapped: a live selection of 20+ characters, else the cleaned page. */
    async source() {
      const sel = liveSelection();
      if (sel.length >= 20) return { source: "text", text: sel };
      return snapshot();
    },
    async hide(kind) {
      const m = (await store.get(HIDE_KEY)) || {};
      m[HOSTNAME] = kind === "site" ? -1 : Date.now() + 3600000;
      const keys = Object.keys(m);
      if (keys.length > MAX_HIDE_RULES) delete m[keys[0]];           // bounded
      await store.set(HIDE_KEY, m);
      const el = overlayEl();
      if (el) el.hidden = true;
    },
    /** The overlay hands over its mount; it runs unless this site is hidden, or the page already has Sutradhar. */
    gate(mount) {
      mountFn = mount;
      if (overlayEl()) { mounted = true; return; }                     // our own demo sites carry the orb already
      hiddenHere().then((h) => { if (!h) mountOnce(); }, () => mountOnce());
    },
    trigger: null,                                                     // set by the overlay: a tap on the orb
  };
  globalThis.SutradharHost = Host;

  // From the toolbar button or the right-click menu: show the orb (un-hiding this site) and, if asked, start.
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || sender.id !== chrome.runtime.id) return false;
    if (msg.type === "ping") { reply({ ok: true }); return false; }
    if (msg.type !== "show") return false;
    (async () => {
      const m = (await store.get(HIDE_KEY)) || {};
      if (HOSTNAME in m) { delete m[HOSTNAME]; await store.set(HIDE_KEY, m); }
      mountOnce();
      const el = overlayEl();
      if (el) el.hidden = false;
      if (msg.read && Host.trigger) Host.trigger();
      reply({ ok: true });
    })();
    return true;
  });
})();
