/* Sutradhar overlay: a glass orb that floats over any page and reads it aloud, on the page itself.
 *
 * Rules this file keeps (DESIGN_CONSTITUTION_CORE, ENGINEERING_CORE):
 * - One state object S and one render() that is safe to call any time: same S, same screen (Law 3).
 * - Every async step carries a generation number; work from an old page never touches the new one.
 * - Every failure ends in plain words (what happened, why, what next), never silence or a raw code.
 * - The words spoken and lit are the page's own; nothing here invents content.
 * - Loops are bounded; storage and audio features are optional and fail soft.
 * - Works in three homes: our sample sites ("demo"), the reader page ("reader"), and the Chrome
 *   extension ("extension", which supplies globalThis.SutradharHost before this file runs). */

if (window.__sutradharOverlay) return;            // mount once per page
window.__sutradharOverlay = true;

// ===================================================================== config & adapters
const HOST = globalThis.SutradharHost || null;
const SCRIPT = document.currentScript;
const MODE = HOST ? "extension" : ((SCRIPT && SCRIPT.dataset.mode) || "demo");
const SAMPLE = (SCRIPT && SCRIPT.dataset.sample) || "";
const API_BASE = HOST ? "" : "";
const MAP_TIMEOUT_MS = 45000, TTS_TIMEOUT_MS = 60000, PREFETCH = 2;
const SPEEDS = [1, 1.15, 1.3, 0.85];
const BCP = { en: "en-IN", hi: "hi-IN", mr: "mr-IN", other: "" };
const ANCHOR = "data-sutradhar-id";
const DIM = "data-sutradhar-dim";
const NOW = "data-sutradhar-now";
const KEY_PREFS = "sutradhar:v1:prefs";
const KEY_POS = "sutradhar:v1:pos";
const KEY_CONTINUE = "sutradhar:v1:continue";
const MOTION_OK = () => !matchMedia("(prefers-reduced-motion: reduce)").matches;
const COARSE = () => matchMedia("(pointer: coarse)").matches;

class ApiError extends Error {
  constructor(code, message, retryable) { super(message); this.code = code; this.retryable = !!retryable; }
}

/** Same-origin API (demo and reader pages). The extension supplies its own through SutradharHost. */
async function fetchApi(path, body, timeoutMs, wantAudio) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch(API_BASE + path, {
      method: body ? "POST" : "GET", signal: ctl.signal,
      headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw e.name === "AbortError" ? new ApiError("TIMEOUT", "That took too long.", true)
      : new ApiError(navigator.onLine === false ? "OFFLINE" : "NETWORK", "Couldn't reach Sutradhar.", true);
  } finally { clearTimeout(timer); }
  if (!res.ok) {
    let err = null;
    try { err = (await res.json()).error; } catch (_) { /* not JSON */ }
    throw new ApiError((err && err.code) || `HTTP_${res.status}`, (err && err.message) || "Something went wrong on our side.",
      err ? err.retryable : res.status >= 500);
  }
  if (!wantAudio) return res.json();
  const blob = await res.blob();
  return { url: URL.createObjectURL(blob), model: res.headers.get("X-Sutradhar-Model") || "" };
}

async function api(path, body, timeoutMs) {
  if (!HOST) return fetchApi(path, body, timeoutMs, false);
  const r = await HOST.api(path, body, { timeoutMs });
  if (!r || !r.ok) throw new ApiError((r && r.code) || "NETWORK", (r && r.message) || "Couldn't reach Sutradhar.", r ? r.retryable : true);
  return r.json;
}

async function apiAudio(text, lang) {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      if (!HOST) return await fetchApi("/api/tts", { text, lang }, TTS_TIMEOUT_MS, true);
      const r = await HOST.api("/api/tts", { text, lang }, { timeoutMs: TTS_TIMEOUT_MS, audio: true });
      if (!r || !r.ok) throw new ApiError((r && r.code) || "NETWORK", (r && r.message) || "Couldn't reach Sutradhar.", r ? r.retryable : true);
      const bytes = Uint8Array.from(atob(r.b64), (c) => c.charCodeAt(0));
      return { url: URL.createObjectURL(new Blob([bytes], { type: r.type || "audio/mpeg" })), model: r.model || "" };
    } catch (e) {
      const again = attempt === 0 && (e.code === "NETWORK" || e.code === "TIMEOUT" || String(e.code).startsWith("HTTP_5"));
      if (!again) throw e;
      await new Promise((r) => setTimeout(r, 700));
    }
  }
  throw new ApiError("TTS_UNAVAILABLE", "The voice isn't answering.", true);
}

const store = HOST && HOST.store ? HOST.store : {
  async get(key) { try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : null; } catch (_) { return null; } },
  async set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* private mode or full: fine */ } },
};
const session = {
  get(key) { try { const v = sessionStorage.getItem(key); return v ? JSON.parse(v) : null; } catch (_) { return null; } },
  set(key, value) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* fine */ } },
  del(key) { try { sessionStorage.removeItem(key); } catch (_) { /* fine */ } },
};

// ===================================================================== words (UI follows the page's language where it speaks to the reader)
const WORDS = {
  en: {
    read: "Read it", summary: "Summary", onepart: "One part", cook: "Cook along", notnow: "Not now",
    min: (n) => `About ${n} min`, skip: (n) => `Skipping ${n} bits like menus, ads and comments.`,
    part: (i, n) => `Part ${i} of ${n}`, step: (i, n) => `Step ${i} of ${n}`, ingredients: "Ingredients",
    finished: "Finished", end: "That's the end of this page.", turning: "Turning to the next page…",
    smart: "Smart", basic: "Basic", tap: "Tap me. I'll read this page to you.", understanding: "Understanding the page…",
  },
  hi: {
    read: "पढ़िए", summary: "सारांश", onepart: "एक हिस्सा", cook: "साथ में पकाएँ", notnow: "अभी नहीं",
    min: (n) => `लगभग ${n} मिनट`, skip: (n) => `मेनू, विज्ञापन और टिप्पणियों जैसे ${n} हिस्से छोड़ रहा हूँ।`,
    part: (i, n) => `भाग ${i} / ${n}`, step: (i, n) => `स्टेप ${i} / ${n}`, ingredients: "सामग्री",
    finished: "पूरा हुआ", end: "यह पन्ना पूरा हुआ।", turning: "अगला पन्ना खोल रहा हूँ…",
    smart: "स्मार्ट", basic: "बेसिक", tap: "मुझे छुइए, मैं यह पन्ना पढ़कर सुनाऊँगा।", understanding: "पन्ना समझ रहा हूँ…",
  },
  mr: {
    read: "वाचा", summary: "सारांश", onepart: "एक भाग", cook: "सोबत स्वयंपाक", notnow: "आत्ता नको",
    min: (n) => `सुमारे ${n} मिनिटे`, skip: (n) => `मेनू, जाहिराती आणि प्रतिक्रिया असे ${n} भाग वगळत आहे.`,
    part: (i, n) => `भाग ${i} / ${n}`, step: (i, n) => `पायरी ${i} / ${n}`, ingredients: "साहित्य",
    finished: "पूर्ण झाले", end: "हे पान पूर्ण झाले.", turning: "पुढचे पान उघडत आहे…",
    smart: "स्मार्ट", basic: "बेसिक", tap: "मला स्पर्श करा, मी हे पान वाचून दाखवतो.", understanding: "पान समजून घेत आहे…",
  },
};
const LANG_NAME = { en: "English", hi: "हिन्दी", mr: "मराठी", other: "Other language" };
const pageLang = () => (S.plan && WORDS[S.plan.lang] ? S.plan.lang : (WORDS[(document.documentElement.lang || "").slice(0, 2)] ? document.documentElement.lang.slice(0, 2) : "en"));
const W = () => WORDS[pageLang()];

// ===================================================================== text helpers (mirror the server's segmenter)
const norm = (t) => t.replace(/​/g, "").replace(/ /g, " ").replace(/\s+/g, " ").trim();
function splitSentences(text) {
  const out = [];
  let buf = "";
  for (const piece of text.split(/(?<=[.!?।॥])\s+/)) {   // same boundary rule as segmenter._SENTENCE_END
    buf = buf ? `${buf} ${piece}` : piece;
    if (buf.length >= 12 || !piece) { out.push(buf); buf = ""; }  // keep tiny fragments ("Dr.") with the next
  }
  if (buf) { if (out.length) out[out.length - 1] += ` ${buf}`; else out.push(buf); }
  return out.filter((s) => s.trim());
}
const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "CANVAS", "IFRAME", "OBJECT", "EMBED", "VIDEO",
  "AUDIO", "IMG", "PICTURE", "SOURCE", "INPUT", "TEXTAREA", "SELECT", "OPTION", "BUTTON", "HEAD", "META", "LINK", "MAP", "MATH", "DIALOG"]);
const BRACKET = /^\[[^\]]{0,24}\]$/;
function skippable(el) {
  if (SKIP_TAGS.has(el.tagName.toUpperCase())) return true;
  if (el.hasAttribute("hidden") || el.getAttribute("aria-hidden") === "true") return true;
  const st = el.getAttribute("style") || "";
  if (/display\s*:\s*none|visibility\s*:\s*hidden/i.test(st)) return true;
  if ((el.tagName === "A" || el.tagName === "SUP") && BRACKET.test(norm(el.textContent || ""))) return true;
  return el === hostEl || el === stripHost;
}

/** A normalised copy of an element's readable text, with a map back to (text node, offset). */
const textIndexCache = new WeakMap();
function textIndex(root) {
  const cached = textIndexCache.get(root);
  if (cached) return cached;
  let text = "";
  const map = [];
  let space = true;
  const stack = [root];
  let budget = 50000;                                   // bounded walk
  while (stack.length && budget-- > 0) {
    const node = stack.pop();
    if (node.nodeType === Node.TEXT_NODE) {
      const v = node.nodeValue || "";
      for (let i = 0; i < v.length; i++) {
        const c = v[i];
        if (c === "​") continue;
        if (/\s| /.test(c)) { if (!space) { text += " "; map.push([node, i]); space = true; } }
        else { text += c; map.push([node, i]); space = false; }
      }
      continue;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || (node !== root && skippable(node))) continue;
    if (node.tagName === "BR" && !space) { text += " "; map.push([node, 0]); space = true; continue; }
    for (let i = node.childNodes.length - 1; i >= 0; i--) stack.push(node.childNodes[i]);
  }
  const idx = { text, map };
  textIndexCache.set(root, idx);
  return idx;
}

function rangeFor(el, sentence) {
  const r = document.createRange();
  try {
    const idx = textIndex(el);
    const s = norm(sentence);
    let at = idx.text.indexOf(s);
    let len = s.length;
    if (at < 0 && s.length > 40) { at = idx.text.indexOf(s.slice(0, 40)); len = Math.min(s.length, idx.text.length - Math.max(at, 0)); }
    if (at < 0 || !len) { r.selectNodeContents(el); return r; }
    const a = idx.map[at], b = idx.map[Math.min(at + len - 1, idx.map.length - 1)];
    if (a[0].nodeType === Node.TEXT_NODE) r.setStart(a[0], a[1]); else r.setStartBefore(a[0]);
    if (b[0].nodeType === Node.TEXT_NODE) r.setEnd(b[0], b[1] + 1); else r.setEndAfter(b[0]);
    return r;
  } catch (_) {
    r.selectNodeContents(el);
    return r;
  }
}

function findAnchor(id) {
  if (!id || !/^[A-Za-z0-9_\-]{1,16}$/.test(id)) return null;
  return document.querySelector(`[${ANCHOR}="${id}"]`);
}

// ===================================================================== plan: what to read, in order, with sentences and weights
function buildPlan(result) {
  const blocks = (result.blocks || []).map((b) => {
    const sents = [];
    let from = 0, total = 0;
    (b.parts || []).forEach((p, pi) => {
      const pieces = p.tag === "h" ? [p.text] : splitSentences(p.text);
      pieces.forEach((t, si) => {
        const at = b.speak.indexOf(t.slice(0, Math.min(24, t.length)), from);
        const start = at >= 0 ? at : from;
        from = start + t.length;
        const w = t.length + 12 + (si === 0 && pi > 0 ? 16 : 0) + (p.tag === "h" ? 10 : 0);
        sents.push({ text: t, part: pi, anchor: p.anchor || "", start, end: start + t.length, w, at: total });
        total += w;
      });
    });
    return { speak: b.speak, parts: b.parts || [], sents, total: Math.max(1, total) };
  });
  return { result, lang: result.language || "en", blocks, next: result.next || null, cook: result.cook || null,
           sections: result.sections || [], confirm: result.confirm_line || "", minutes: result.minutes || 1 };
}

// ===================================================================== state
const S = {
  phase: "rest",          // rest | understanding | asking | reading | turning | cook
  panel: null,            // null | confirm | summary | onepart | menu | problem | cook
  panelKey: "",
  plan: null, full: null, focus: null, stopAt: null, req: null,
  idx: 0, sent: -1, playing: false, ended: false,
  voice: "ai", voiceLabel: "", speed: 0, auto: true, dim: true, follow: true, offFollow: false,
  toast: null, problem: null, summary: null, summaryBusy: false, partBusy: false,
  hint: false, firstRun: false, mic: false, listening: false, heard: "",
  side: "right", yFrac: 0, dragging: false, look: "minimal", tone: "light", stripTone: "dark",
  cook: null, gen: 0, live: "", kbd: false,
};

// ===================================================================== DOM: one host, one shadow root, built once
const hostEl = document.createElement("sutradhar-overlay");
hostEl.setAttribute("aria-live", "off");
const shadow = hostEl.attachShadow({ mode: "open" });
let stripHost = null;
let stripEl = null;
function adoptStyles(root, cssText) {
  try {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(cssText);
    root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
  } catch (_) {
    const st = document.createElement("style");
    st.textContent = cssText;
    (root instanceof Document ? root.head || root.documentElement : root).appendChild(st);
  }
}
adoptStyles(shadow, SD_CSS);

const ICON = {
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect fill="currentColor" x="6" y="5" width="4.5" height="14" rx="1.2"/><rect fill="currentColor" x="13.5" y="5" width="4.5" height="14" rx="1.2"/></svg>',
  prev: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 5h2v14H6zM19 6.2v11.6a1 1 0 0 1-1.5.86L9.6 13.7a1 1 0 0 1 0-1.72l7.9-5.64A1 1 0 0 1 19 6.2z"/></svg>',
  next: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M16 5h2v14h-2zM5 6.2v11.6a1 1 0 0 0 1.5.86l7.9-5.04a1 1 0 0 0 0-1.72L6.5 5.34A1 1 0 0 0 5 6.2z"/></svg>',
  more: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle fill="currentColor" cx="5" cy="12" r="2"/><circle fill="currentColor" cx="12" cy="12" r="2"/><circle fill="currentColor" cx="19" cy="12" r="2"/></svg>',
  close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" d="M6 6l12 12M18 6L6 18"/></svg>',
  mic: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  again: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4.5h4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};
const BEAD = (cls) => `<svg class="bead ${cls || ""}" viewBox="0 0 24 24" aria-hidden="true"><path class="thread" d="M2 12 Q 7 9.8 12 12 T 22 12"/><circle class="ball" cx="12" cy="12" r="3.6"/></svg>`;

function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "html") n.innerHTML = v;              // only ever our own static icon markup
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : String(v));
  }
  for (const k of kids.flat()) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(String(k)));
  return n;
}

const live = h("div", { class: "sr", role: "status", "aria-live": "polite" });
const dock = h("div", { class: "dock", "data-side": "right" });
const hintEl = h("div", { class: "hint-bubble glass strong", hidden: true });
const cardEl = h("section", { class: "card glass strong", hidden: true, role: "dialog", "aria-modal": "false" });
const toastEl = h("div", { class: "toast glass strong", hidden: true, role: "status" });
const backChip = h("button", { class: "btn back-chip glass", type: "button", hidden: true, onclick: () => { S.follow = true; S.offFollow = false; markSentence(true); render(); } }, "Back to the line");
const orbBtn = h("button", { class: "orb-btn", type: "button", html: BEAD() + '<span class="halo"></span><span class="badge" hidden></span>' });
const captionEl = h("div", { class: "caption", "aria-hidden": "true" });
const prevBtn = h("button", { class: "ib", type: "button", "aria-label": "Previous part", html: ICON.prev });
const playBtn = h("button", { class: "ib primary", type: "button", "aria-label": "Pause", html: ICON.pause });
const nextBtn = h("button", { class: "ib", type: "button", "aria-label": "Next part", html: ICON.next });
const moreBtn = h("button", { class: "ib", type: "button", "aria-label": "More options", "aria-haspopup": "true", html: ICON.more });
const controls = h("div", { class: "controls" }, prevBtn, playBtn, nextBtn, moreBtn);
const bar = h("div", { class: "bar glass", "data-shape": "orb", "data-phase": "rest" }, orbBtn, captionEl, controls);
dock.append(hintEl, cardEl, toastEl, backChip, bar);
shadow.append(live, dock);

// Liquid glass lens: a displacement map that bends the page at the glass edges (Chrome only;
// other browsers ignore it and show plain clear glass). Two shapes: the round orb and the wide pill.
function lensMap(bandX, bandY) {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100' preserveAspectRatio='none'><defs>`
    + `<linearGradient id='x' x1='0' x2='1'><stop offset='0' stop-color='#ff0000'/><stop offset='${bandX}' stop-color='#800000'/><stop offset='${1 - bandX}' stop-color='#800000'/><stop offset='1' stop-color='#000000'/></linearGradient>`
    + `<linearGradient id='y' x1='0' x2='0' y1='0' y2='1'><stop offset='0' stop-color='#00ff00'/><stop offset='${bandY}' stop-color='#008000'/><stop offset='${1 - bandY}' stop-color='#008000'/><stop offset='1' stop-color='#000000'/></linearGradient>`
    + `</defs><rect width='100' height='100' fill='url(#x)'/><rect width='100' height='100' fill='url(#y)' style='mix-blend-mode:screen'/></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
function lensFilter(id, map, scale) {
  const NS = "http://www.w3.org/2000/svg";
  const f = document.createElementNS(NS, "filter");
  for (const [k, v] of Object.entries({ id, x: "0", y: "0", width: "1", height: "1", primitiveUnits: "objectBoundingBox", "color-interpolation-filters": "sRGB" })) f.setAttribute(k, v);
  const img = document.createElementNS(NS, "feImage");
  for (const [k, v] of Object.entries({ href: map, x: "0", y: "0", width: "1", height: "1", preserveAspectRatio: "none", result: "map" })) img.setAttribute(k, v);
  const disp = document.createElementNS(NS, "feDisplacementMap");
  for (const [k, v] of Object.entries({ in: "SourceGraphic", in2: "map", scale: String(scale), xChannelSelector: "R", yChannelSelector: "G" })) disp.setAttribute(k, v);
  f.append(img, disp);
  return f;
}
const lensSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
lensSvg.setAttribute("class", "lens-defs");
lensSvg.setAttribute("aria-hidden", "true");
lensSvg.append(lensFilter("sutradhar-lens", lensMap(0.26, 0.26), 0.14), lensFilter("sutradhar-lens-wide", lensMap(0.07, 0.3), 0.07));
shadow.append(lensSvg);

/** Is the page right behind a point light or dark? Reads the nearest solid background colour. */
function toneAt(x, y) {
  let els = [];
  try { els = document.elementsFromPoint(x, y); } catch (_) { els = []; }
  for (const el of els) {
    if (el === hostEl || el === stripHost) continue;
    let n = el, guard = 0;
    while (n && n.nodeType === 1 && guard++ < 40) {
      const m = /rgba?\(([^)]+)\)/.exec(getComputedStyle(n).backgroundColor || "");
      if (m) {
        const [r, g, b, a = 1] = m[1].split(",").map((v) => parseFloat(v));
        if (a > 0.5) return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > 0.5 ? "light" : "dark";
      }
      n = n.parentElement;
    }
    break;
  }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
let toneQueued = false;
function updateTone() {
  if (S.look !== "liquid" || toneQueued) return;
  toneQueued = true;
  requestAnimationFrame(() => {
    toneQueued = false;
    const r = bar.getBoundingClientRect();
    const t = r.width ? toneAt(r.left + r.width / 2, r.top + r.height / 2) : "light";
    const st = stripHost ? toneAt(window.innerWidth / 2, 22) : S.stripTone;
    if (t !== S.tone || st !== S.stripTone) { S.tone = t; S.stripTone = st; render(); }
  });
}
function setLook(look) {
  S.look = look === "liquid" ? "liquid" : "minimal";
  savePrefs();
  render();
  updateTone();
  announce(S.look === "liquid" ? "Liquid glass" : "Minimal glass");
}
const threadPath = () => orbBtn.querySelector(".thread");

// ===================================================================== page marks (in the page itself, namespaced)
let pageSheetAdded = false;
function ensurePageStyles() {
  if (pageSheetAdded) return;
  pageSheetAdded = true;
  adoptStyles(document, SD_PAGE_CSS);
}
const canHighlight = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight !== "undefined";
let nowEl = null;
function clearMarks() {
  if (canHighlight) CSS.highlights.delete("sutradhar-now");
  if (nowEl) { nowEl.removeAttribute(NOW); nowEl = null; }
}
function undim() {
  for (const el of document.querySelectorAll(`[${DIM}]`)) el.removeAttribute(DIM);
}
/** Dim everything that is not being read: the clutter recedes and the story stays lit. */
function dimClutter() {
  undim();
  if (!S.dim || !S.plan) return;
  ensurePageStyles();
  const chosen = new Set();
  for (const b of S.plan.blocks) for (const p of b.parts) { const el = findAnchor(p.anchor); if (el) chosen.add(el); }
  if (!chosen.size || !document.body) return;
  const keep = new Set();
  for (const el of chosen) { let p = el.parentElement; let guard = 0; while (p && p !== document.body && guard++ < 400) { keep.add(p); p = p.parentElement; } }
  const stack = [document.body];
  let budget = 20000;
  while (stack.length && budget-- > 0) {
    const node = stack.pop();
    for (const ch of node.children) {
      if (ch === hostEl || ch === stripHost || /^(SCRIPT|STYLE|LINK|META|NOSCRIPT|TEMPLATE)$/.test(ch.tagName)) continue;
      if (chosen.has(ch)) continue;
      if (keep.has(ch)) { stack.push(ch); continue; }
      ch.setAttribute(DIM, "");
    }
  }
}

let lastScrollAt = 0;
/** Light the sentence being read and keep it in the calm upper part of the screen. */
function markSentence(forceScroll) {
  const b = S.plan && S.plan.blocks[S.idx];
  const s = b && b.sents[Math.max(0, S.sent)];
  if (!s) { clearMarks(); return; }
  ensurePageStyles();
  const el = findAnchor(s.anchor);
  if (!el) { clearMarks(); return; }
  if (nowEl !== el) { if (nowEl) nowEl.removeAttribute(NOW); nowEl = el; el.setAttribute(NOW, canHighlight ? "" : "box"); }
  const range = rangeFor(el, s.text);
  if (canHighlight) CSS.highlights.set("sutradhar-now", new Highlight(range));
  if (!S.follow && !forceScroll) return;
  const rect = range.getBoundingClientRect();
  if (!rect || (!rect.width && !rect.height)) return;
  const vh = window.innerHeight;
  const top = vh * 0.16, bottom = Math.min(vh * 0.62, dockTop() - 24);
  let need = forceScroll || rect.top < top || rect.bottom > bottom;
  if (!need) {
    // Look one sentence ahead: if it would start under the pill, move now, so no line is ever lit out of sight.
    const nx = nextRect();
    if (nx && nx.bottom > bottom && nx.top - rect.top < vh * 0.5) need = true;
  }
  if (need) {
    lastScrollAt = Date.now();
    window.scrollBy({ top: rect.top - vh * 0.22, behavior: MOTION_OK() ? "smooth" : "auto" });
  }
}

/** The top of whatever Sutradhar shows at the bottom of the screen (pill, notice, back chip). */
function dockTop() {
  let t = window.innerHeight;
  for (const el of [bar, toastEl, backChip]) {
    if (el.hidden) continue;
    const r = el.getBoundingClientRect();
    if (r.height) t = Math.min(t, r.top);
  }
  return t;
}

/** Where the next sentence to be lit sits on screen (same paragraph, or the next block's first). */
function nextRect() {
  const b = S.plan && S.plan.blocks[S.idx];
  if (!b) return null;
  let s = b.sents[Math.max(0, S.sent) + 1];
  if (!s) { const nb = S.plan.blocks[S.idx + 1]; s = nb && nb.sents[0]; }
  const el = s && findAnchor(s.anchor);
  if (!el) return null;
  const r = rangeFor(el, s.text).getBoundingClientRect();
  return r && (r.width || r.height) ? r : null;
}

function userScrolled() {
  if (S.phase !== "reading" || !S.playing || Date.now() - lastScrollAt < 700) return;
  if (S.follow) { S.follow = false; S.offFollow = true; render(); }
}

// ===================================================================== audio
const audio = new Audio();
audio.preload = "auto";
let clips = new Map();
let unlocked = false;
let actx = null, analyser = null, levels = null;
function unlockAudio() {
  if (unlocked) return;
  unlocked = true;
  if (!audio.getAttribute("src")) {
    audio.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
    audio.play().then(() => { if (audio.src.startsWith("data:")) { audio.pause(); audio.removeAttribute("src"); } }, () => {});
  }
  // Real voice levels drive the thread on desktop. On phones the audio stays a plain media element,
  // so it keeps playing with the screen locked.
  if (COARSE() || !MOTION_OK() || actx) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    ctx.resume().then(() => {
      if (ctx.state !== "running") return;
      const src = ctx.createMediaElementSource(audio);
      analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      levels = new Uint8Array(analyser.fftSize);
      src.connect(analyser);
      analyser.connect(ctx.destination);
      actx = ctx;
    }, () => {});
  } catch (_) { actx = null; }
}
function stopSound() {
  audio.pause();
  audio.removeAttribute("src");
  audio.dataset.kind = "";
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}
function dropClips() {
  for (const p of clips.values()) p.then((c) => URL.revokeObjectURL(c.url), () => {});
  clips = new Map();
}
function clip(i) {
  const key = `${S.gen}:${i}`;
  if (!clips.has(key)) {
    const p = apiAudio(S.plan.blocks[i].speak, S.plan.lang);
    p.catch(() => {});
    clips.set(key, p);
  }
  return clips.get(key);
}
function prefetch(from) {
  if (S.voice !== "ai" || !S.plan) return;
  for (let j = from; j < Math.min(S.plan.blocks.length, from + PREFETCH); j++) clip(j);
}
function voiceLabel(model) {
  if (!model) return "";
  return model.startsWith("chirp") ? "Google Chirp voice" : "Gemini voice";
}

function pickVoice(lang) {
  if (!("speechSynthesis" in window)) return null;
  const voices = speechSynthesis.getVoices();
  const want = BCP[lang] || "";
  const base = want.split("-")[0];
  return voices.find((v) => v.lang === want) || voices.find((v) => base && v.lang.startsWith(base))
    || (lang === "mr" ? voices.find((v) => v.lang.startsWith("hi")) : null) || null;
}
const hasBrowserVoice = () => "speechSynthesis" in window;

/** Speak one piece with the browser's own voice. Resolves true when it finished. */
function browserSpeak(text, lang, onChar) {
  return new Promise((resolve) => {
    if (!hasBrowserVoice()) { resolve(false); return; }
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const v = pickVoice(lang);
    if (v) u.voice = v;
    u.lang = (v && v.lang) || BCP[lang] || "";
    u.rate = SPEEDS[S.speed];
    const started = Date.now();
    let ticker = null;
    if (onChar) {
      u.onboundary = (ev) => { if (typeof ev.charIndex === "number") onChar(ev.charIndex, true); };
      ticker = setInterval(() => onChar(Math.round(((Date.now() - started) / 1000) * 14 * SPEEDS[S.speed]), false), 250);
    }
    const done = (ok) => { clearInterval(ticker); resolve(ok); };
    u.onend = () => done(true);
    u.onerror = (ev) => done(ev.error === "interrupted" || ev.error === "canceled" ? null : false);
    speechSynthesis.speak(u);
  });
}

// ===================================================================== reading
async function playBlock(i) {
  const g = S.gen;
  S.idx = i; S.sent = 0; S.ended = false;
  render();
  markSentence(true);
  updateMedia();
  if (S.voice === "browser") { readBrowser(i, g); return; }
  try {
    const c = await clip(i);
    if (g !== S.gen || S.idx !== i || !S.playing) return;
    S.voiceLabel = voiceLabel(c.model);
    audio.src = c.url; audio.dataset.kind = "block"; audio.dataset.idx = String(i);
    audio.playbackRate = SPEEDS[S.speed];
    await audio.play();
    prefetch(i + 1);
    render();
  } catch (e) {
    if (g !== S.gen || S.idx !== i) return;
    if (e.name === "NotAllowedError") { S.playing = false; notify("info", "Tap play to start listening."); return; }
    if (e.name === "AbortError") return;
    toBrowserVoice(e);
    if (S.voice === "browser") readBrowser(i, g);
  }
}

function toBrowserVoice(e) {
  if (!hasBrowserVoice()) {
    S.playing = false;
    showProblem("I can't speak in this browser", "The storyteller voice isn't answering and this browser has no built-in voice. Try Chrome, or come back in a minute.", [{ label: "OK", fn: closeProblem }]);
    return;
  }
  S.voice = "browser";
  notify("info", `${e && e.code === "DAILY_CAP" ? e.message + " " : "The storyteller voice isn't answering, so "}I'm reading with your browser's voice for now.`);
}

async function readBrowser(i, g) {
  const b = S.plan.blocks[i];
  const ok = await browserSpeak(b.speak, S.plan.lang, (ch) => {
    if (g !== S.gen || S.idx !== i) return;
    let k = 0;
    while (k + 1 < b.sents.length && b.sents[k + 1].start <= ch) k++;
    if (k !== S.sent) { S.sent = k; markSentence(false); renderCaption(); }
  });
  if (g !== S.gen || S.idx !== i || !S.playing) return;
  if (ok === false) { S.playing = false; notify("error", "The browser voice stopped unexpectedly. Tap play to try again."); return; }
  if (ok) advance();
}

function onTime() {
  if (audio.dataset.kind !== "block" || !S.plan || !audio.duration || !isFinite(audio.duration)) return;
  const b = S.plan.blocks[S.idx];
  if (!b) return;
  const lead = 0.15 * SPEEDS[S.speed];
  const target = Math.min(1, (audio.currentTime + lead) / audio.duration) * b.total;
  let k = 0;
  while (k + 1 < b.sents.length && b.sents[k + 1].at <= target) k++;
  if (k !== S.sent) { S.sent = k; markSentence(false); renderCaption(); }
}

function advance() {
  if (!S.plan) return;
  const n = S.plan.blocks.length;
  if (S.idx + 1 < n && !(S.stopAt != null && S.idx + 1 >= S.stopAt)) { playBlock(S.idx + 1); return; }
  S.playing = false; S.ended = true;
  clearMarks();
  announce(W().finished);
  if (S.stopAt == null && !S.focus && S.plan.next && S.auto && MODE !== "reader") { turnPage(); return; }
  render();
}

function startReading(i, stopAt) {
  S.stopAt = stopAt == null ? null : stopAt;
  S.phase = "reading"; S.panel = null; S.playing = true; S.ended = false; S.follow = true; S.offFollow = false;
  stopSound();
  playBlock(i);
}
function play() {
  if (!S.plan || S.phase !== "reading") return;
  S.playing = true;
  if (S.ended) { playBlock(S.ended && S.idx + 1 >= S.plan.blocks.length ? 0 : S.idx); return; }
  if (S.voice === "ai" && audio.dataset.kind === "block" && audio.dataset.idx === String(S.idx) && audio.getAttribute("src")) {
    audio.playbackRate = SPEEDS[S.speed];
    audio.play().catch(() => playBlock(S.idx));
    render(); updateMedia();
  } else playBlock(S.idx);
}
function pause() {
  S.playing = false;
  audio.pause();
  if (hasBrowserVoice()) speechSynthesis.cancel();
  announce("Paused");
  render(); updateMedia();
}
function jump(i) {
  if (!S.plan || i < 0 || i >= S.plan.blocks.length) return;
  S.phase = "reading"; S.playing = true; S.follow = true; S.offFollow = false;
  stopSound();
  playBlock(i);
}

// ===================================================================== understanding a page
function sourceRequest() {
  if (HOST) return HOST.source();
  if (MODE === "demo" && SAMPLE) return { source: "sample", sample: SAMPLE };
  if (MODE === "reader" && window.SutradharReader) return window.SutradharReader.request();
  return null;
}

async function understand(opts = {}) {
  const g = ++S.gen;
  stopSound(); dropClips(); clearMarks(); undim();
  S.plan = null; S.full = null; S.focus = null; S.stopAt = null; S.summary = null; S.problem = null;
  S.phase = "understanding"; S.panel = null; S.hint = false; S.toast = null; S.voice = "ai";
  render();
  announce(W().understanding);
  let req;
  try { req = await sourceRequest(); } catch (_) { req = null; }
  if (!req) {
    S.phase = "rest";
    showProblem("Nothing to read here", "I can't read this kind of page, such as the browser's own pages or an empty tab. Open an article or a story and tap me again.", [{ label: "OK", fn: closeProblem }]);
    return;
  }
  let result;
  try {
    result = await api("/api/map", req, MAP_TIMEOUT_MS);
  } catch (e) {
    if (g !== S.gen) return;
    S.phase = "rest";
    problemFor(e, () => understand(opts));
    return;
  }
  if (g !== S.gen) return;
  const plan = buildPlan(result);
  if (plan.blocks.length && MODE === "reader" && window.SutradharReader) window.SutradharReader.render(plan);
  if (!plan.blocks.length) {
    S.phase = "rest";
    showProblem("Nothing to read here", "This page seems to be mostly pictures, video or a login form. Try a page with an article or a story.", [{ label: "OK", fn: closeProblem }]);
    return;
  }
  S.plan = plan; S.req = req; S.idx = 0; S.sent = -1;
  if (result.notice) notify("info", result.notice);
  dimClutter();
  if (opts.auto) { startReading(0); return; }
  S.phase = "asking"; S.panel = "confirm"; S.panelKey = "";
  render();
  focusFirst();
  announce(plan.confirm);
  prefetch(0);
  speakLine(plan.confirm, plan.lang, "confirm");
}

/** Speak a short line (the question, a summary, a cook step). Falls back to the browser voice. */
async function speakLine(text, lang, kind) {
  const g = S.gen;
  stopSound();
  try {
    if (S.voice !== "ai") throw new ApiError("BROWSER", "browser voice");
    const c = await apiAudio(text, lang);
    if (g !== S.gen) { URL.revokeObjectURL(c.url); return false; }
    S.voiceLabel = voiceLabel(c.model);
    audio.src = c.url; audio.dataset.kind = kind; audio.playbackRate = kind === "confirm" ? 1 : SPEEDS[S.speed];
    await audio.play();
    return await new Promise((resolve) => {
      const end = () => { audio.removeEventListener("ended", end); resolve(true); };
      audio.addEventListener("ended", end);
    });
  } catch (e) {
    if (g !== S.gen) return false;
    if (e.name === "NotAllowedError") return false;                    // the words are on screen
    if (e.code !== "BROWSER" && S.voice === "ai" && hasBrowserVoice()) {
      S.voice = "browser";
      notify("info", "The storyteller voice isn't answering, so I'm using your browser's voice for now.");
    }
    return !!(await browserSpeak(text, lang));
  }
}

function problemFor(e, retry) {
  const code = e && e.code;
  if (code === "OFFLINE" || (code === "NETWORK" && navigator.onLine === false)) {
    showProblem("You're offline", "I need the internet to understand this page. Check your connection, then try again.", [{ label: "Try again", fn: retry, primary: true }, { label: "Close", fn: closeProblem }], "offline");
  } else if (code === "TIMEOUT") {
    showProblem("That took too long", "The page is large or the server is busy. Try again in a moment.", [{ label: "Try again", fn: retry, primary: true }, { label: "Close", fn: closeProblem }]);
  } else if (code === "PAGE_EMPTY") {
    showProblem("Nothing to read here", "This page seems to be mostly pictures, video or a login form. Try a page with an article or a story.", [{ label: "OK", fn: closeProblem }]);
  } else if (code === "RATE_LIMITED" || code === "DAILY_CAP") {
    showProblem("Taking a short break", e.message, [{ label: "OK", fn: closeProblem }]);
  } else if (code && code.startsWith("FETCH")) {
    showProblem("I couldn't open that page", e.message, [{ label: "OK", fn: closeProblem }]);
  } else if (code === "NETWORK") {
    showProblem("Couldn't reach Sutradhar", "The connection to Sutradhar failed. Check your internet, then try again.", [{ label: "Try again", fn: retry, primary: true }, { label: "Close", fn: closeProblem }], "offline");
  } else {
    showProblem("Something went wrong on our side", `${e && e.message ? e.message + " " : ""}Please try again.`, [{ label: "Try again", fn: retry, primary: true }, { label: "Close", fn: closeProblem }]);
  }
}
function showProblem(title, text, actions, kind) {
  S.problem = { title, text, actions, kind: kind || "error" };
  S.panel = "problem"; S.panelKey = "";
  announce(`${title}. ${text}`);
  render();
  focusFirst();
}
function closeProblem() { S.problem = null; S.panel = null; render(); orbBtn.focus({ preventScroll: true }); }

function stopAll() {
  S.gen++;
  stopSound(); dropClips(); clearMarks(); undim(); stopListening(); stopCookTimer(); keepAwake(false);
  S.phase = "rest"; S.panel = null; S.plan = null; S.full = null; S.focus = null; S.cook = null; S.playing = false;
  S.ended = false; S.toast = null; S.summary = null; S.offFollow = false;
  render();
  updateMedia();
  orbBtn.focus({ preventScroll: true });
}

// ===================================================================== turning pages
function turnPage() {
  const n = S.plan && S.plan.next;
  if (!n) return;
  S.phase = "turning"; S.panel = null;
  render();
  announce(W().turning);
  session.set(KEY_CONTINUE, { at: Date.now() });
  setTimeout(() => {
    if (S.phase !== "turning") return;
    if (HOST && HOST.next) { HOST.next(n.url); return; }
    if (MODE === "demo" && n.sample) location.assign(`/site/${encodeURIComponent(n.sample)}`);
    else if (n.url && /^https?:\/\//.test(n.url)) location.assign(n.url);
  }, 900);
}

// ===================================================================== summary and one part
async function showSummary() {
  const g = S.gen;
  stopSound();
  S.phase = "asking"; S.panel = "summary"; S.panelKey = ""; S.summary = null; S.summaryBusy = true;
  render();
  try {
    S.summary = await api("/api/summary", { page: S.req }, MAP_TIMEOUT_MS);
  } catch (e) {
    if (g !== S.gen) return;
    S.summaryBusy = false; S.panel = "confirm"; S.panelKey = "";
    notify("info", e.message || "A summary isn't available right now. You can still listen to the whole page.");
    render();
    return;
  }
  if (g !== S.gen) return;
  S.summaryBusy = false; S.panelKey = "";
  render();
  focusFirst();
  speakLine(S.summary.summary, S.summary.language || S.plan.lang, "summary");
}

async function askPart(ask) {
  const g = S.gen;
  const q = norm(ask || "").slice(0, 200);
  if (!q) return;
  stopSound();
  S.partBusy = true; S.panelKey = ""; render();
  let res;
  try {
    res = await api("/api/focus", { page: S.req, ask: q }, MAP_TIMEOUT_MS);
  } catch (e) {
    if (g !== S.gen) return;
    S.partBusy = false; S.panelKey = ""; notify("error", e.message); render();
    return;
  }
  if (g !== S.gen) return;
  S.partBusy = false;
  if (!res.focus || !res.focus.found) {
    S.panelKey = "";
    notify("info", (res.focus && res.focus.message) || "I couldn't find that on this page. You can listen to all of it instead.");
    render();
    return;
  }
  const plan = buildPlan(res);
  plan.next = null;
  if (MODE === "reader" && window.SutradharReader && window.SutradharReader.remap) window.SutradharReader.remap(plan);
  S.full = S.full || S.plan; S.plan = plan; S.focus = res.focus; dropClips();
  startReading(0);
}

function playSection(k) {
  const secs = S.plan.sections;
  const from = secs[k].block;
  const to = k + 1 < secs.length ? secs[k + 1].block : S.plan.blocks.length;
  S.focus = { note: secs[k].title };
  startReading(from, to);
}

function readEverything() {
  if (S.full) { S.plan = S.full; S.full = null; dropClips(); dimClutter(); }
  S.focus = null; S.stopAt = null;
  startReading(0);
}

// ===================================================================== cook-along
const K_TEXT = {
  en: { need: "Here's what you'll need:", up: (t, c) => `${t} ${t.startsWith("1 ") ? "is" : "are"} up.${c ? ` Check: ${c}.` : ""}`,
        started: (t) => `I've started a ${t} timer.`, last: "That was the last step.", left: (t) => `${t} left.`, none: "No timer is running.",
        added: "Added one more minute.", min: (n) => `${n} minute${n === 1 ? "" : "s"}`, sec: (n) => `${n} second${n === 1 ? "" : "s"}`,
        ready: "Say “next” when you're ready.", waiting: "Waiting. Say “next” or “repeat” when you're ready.", more: "Say “one more minute” to add time, or “next” to go on." },
  hi: { need: "आपको यह चाहिए:", up: (t, c) => `${t} पूरे हुए।${c ? ` देखिए: ${c}।` : ""}`, started: (t) => `मैंने ${t} का टाइमर लगा दिया है।`,
        last: "यह आख़िरी स्टेप था।", left: (t) => `${t} बाकी हैं।`, none: "कोई टाइमर नहीं चल रहा।", added: "एक मिनट और जोड़ दिया।",
        min: (n) => `${n} मिनट`, sec: (n) => `${n} सेकंड`, ready: "तैयार हों तो “आगे” कहिए।", waiting: "रुका हूँ। “आगे” या “फिर से” कहिए।", more: "“एक मिनट और” या “आगे” कहिए।" },
  mr: { need: "तुम्हाला हे लागेल:", up: (t, c) => `${t} पूर्ण झाली.${c ? ` पहा: ${c}.` : ""}`, started: (t) => `मी ${t}चा टायमर लावला आहे.`,
        last: "ही शेवटची पायरी होती.", left: (t) => `${t} उरली आहेत.`, none: "कोणताही टायमर चालू नाही.", added: "आणखी एक मिनिट वाढवला.",
        min: (n) => `${n} मिनिटे`, sec: (n) => `${n} सेकंद`, ready: "तयार झालात की “पुढे” म्हणा.", waiting: "थांबलो आहे. “पुढे” किंवा “पुन्हा” म्हणा.", more: "“आणखी एक मिनिट” किंवा “पुढे” म्हणा." },
};
const kt = () => K_TEXT[S.plan && K_TEXT[S.plan.lang] ? S.plan.lang : "en"];
function spoken(secs) {
  const m = Math.floor(secs / 60), s = secs % 60, t = kt();
  return [m ? t.min(m) : "", s ? t.sec(s) : ""].filter(Boolean).join(" ") || t.sec(0);
}

function startCook() {
  const p = S.plan;
  if (!p || !p.cook || !p.cook.steps || !p.cook.steps.length) return;
  stopSound();
  const items = [];
  if (p.cook.ingredients && p.cook.ingredients.length) {
    items.push({ text: `${kt().need} ${p.cook.ingredients.join(", ")}.`.slice(0, 1400), seconds: 0, check: "", ing: true,
                 anchor: (p.cook.ingredient_anchors || [])[0] || "" });
  }
  for (const st of p.cook.steps) items.push({ text: st.text, seconds: st.seconds || 0, check: st.check || "", anchor: st.anchor || "" });
  S.cook = { i: 0, items, paused: false, speaking: false, timer: null, status: "" };
  S.phase = "cook"; S.panel = "cook"; S.panelKey = "";
  keepAwake(true);
  render();
  if (S.mic || hasRecognition()) startListening();
  cookSpeak();
}

function markCookStep() {
  const c = S.cook;
  if (!c) return;
  const it = c.items[c.i];
  const els = (it.ing ? (S.plan.cook.ingredient_anchors || []) : [it.anchor]).map(findAnchor).filter(Boolean);
  clearMarks();
  if (!els.length) return;
  ensurePageStyles();
  const el = els[0];
  nowEl = el; el.setAttribute(NOW, "");
  const ranges = els.map((x) => rangeFor(x, it.ing ? norm(x.textContent || "") : it.text));
  const r = ranges[0];
  if (canHighlight) CSS.highlights.set("sutradhar-now", new Highlight(...ranges));
  const rect = r.getBoundingClientRect();
  if (rect.top < window.innerHeight * 0.12 || rect.bottom > window.innerHeight * 0.55) {
    lastScrollAt = Date.now();
    window.scrollBy({ top: rect.top - window.innerHeight * 0.2, behavior: MOTION_OK() ? "smooth" : "auto" });
  }
}

async function cookSpeak() {
  const c = S.cook;
  if (!c) return;
  const item = c.items[c.i];
  c.paused = false; c.speaking = true; c.status = "";
  render(); markCookStep();
  await speakLine(item.text, S.plan.lang, "say");
  if (S.cook !== c || c.paused) return;
  c.speaking = false;
  if (item.seconds > 0 && !(c.timer && c.timer.step === c.i)) {
    startCookTimer(item.seconds, item.check, c.i);
    c.speaking = true; render();
    await speakLine(kt().started(spoken(item.seconds)), S.plan.lang, "say");
    if (S.cook !== c) return;
    c.speaking = false;
  }
  c.status = c.i + 1 < c.items.length ? kt().ready : kt().last;
  render();
}

let cookTick = null;
function startCookTimer(seconds, check, step) {
  const c = S.cook;
  c.timer = { end: Date.now() + seconds * 1000, total: seconds, check, step, done: false };
  clearInterval(cookTick);
  cookTick = setInterval(tickCook, 250);
  tickCook();
}
function stopCookTimer() { clearInterval(cookTick); cookTick = null; }
function tickCook() {
  const c = S.cook;
  if (!c || !c.timer) { stopCookTimer(); return; }
  const left = Math.max(0, Math.round((c.timer.end - Date.now()) / 1000));
  c.timer.left = left;
  renderTimer();
  if (left === 0 && !c.timer.done) {
    c.timer.done = true;
    stopCookTimer();
    render();
    timeUp(c.timer);
  }
}
async function timeUp(t) {
  chime();
  const c = S.cook;
  if (!c) return;
  c.speaking = true; render();
  await speakLine(kt().up(spoken(t.total), t.check), S.plan.lang, "say");
  if (S.cook === c) { c.speaking = false; c.status = kt().more; render(); }
}
function chime() {
  try {
    const ctx = actx || new (window.AudioContext || window.webkitAudioContext)();
    [0, 0.35, 0.7].forEach((at) => {
      const o = ctx.createOscillator(), gn = ctx.createGain();
      o.frequency.value = 880;
      gn.gain.setValueAtTime(0.18, ctx.currentTime + at);
      gn.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + at + 0.25);
      o.connect(gn).connect(ctx.destination); o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + 0.26);
    });
  } catch (_) { /* no sound device: the words still say time is up */ }
}

function cookCommand(cmd) {
  const c = S.cook;
  if (!c) return;
  const stop = () => { stopSound(); };
  if (cmd === "next") {
    stop();
    if (c.i + 1 < c.items.length) { c.i += 1; cookSpeak(); } else { c.status = kt().last; speakLine(kt().last, S.plan.lang, "say"); }
  } else if (cmd === "back") { stop(); if (c.i > 0) c.i -= 1; cookSpeak(); }
  else if (cmd === "repeat") { stop(); cookSpeak(); }
  else if (cmd === "wait") { stop(); c.paused = true; c.speaking = false; c.status = kt().waiting; }
  else if (cmd === "time") {
    stop();
    const left = c.timer && !c.timer.done ? Math.max(0, Math.round((c.timer.end - Date.now()) / 1000)) : 0;
    speakLine(left ? kt().left(spoken(left)) : kt().none, S.plan.lang, "say");
  } else if (cmd === "more") {
    stop();
    if (c.timer) {
      const base = c.timer.done ? Date.now() : c.timer.end;
      c.timer = { ...c.timer, end: base + 60000, total: c.timer.done ? 60 : c.timer.total + 60, done: false };
      clearInterval(cookTick); cookTick = setInterval(tickCook, 250);
    } else startCookTimer(60, "", c.i);
    speakLine(kt().added, S.plan.lang, "say");
  }
  render();
}
function exitCook() {
  stopListening(); stopSound(); stopCookTimer(); keepAwake(false); clearMarks();
  S.cook = null; S.phase = "asking"; S.panel = "confirm"; S.panelKey = "";
  render();
}

let wakeLock = null;
async function keepAwake(on) {
  try {
    if (on && "wakeLock" in navigator && !wakeLock) { wakeLock = await navigator.wakeLock.request("screen"); wakeLock.addEventListener("release", () => { wakeLock = null; }); }
    if (!on && wakeLock) { await wakeLock.release(); wakeLock = null; }
  } catch (_) { /* the screen may sleep; cooking still works */ }
}

// ===================================================================== voice commands (browser speech recognition, matched here by simple word rules)
const COMMANDS = [
  ["more", /(one more minute|another minute|add (a|one) minute|ek minute aur|एक मिनट और|आणखी एक मिनिट)/],
  ["time", /(time left|how long|how much time|kitna time|कितना समय|कितना टाइम|किती वेळ)/],
  ["wait", /\b(wait|stop|pause|hold on|ruko)\b|रुको|रुकिए|थांब/],
  ["back", /\b(go back|back|previous)\b|पीछे|पिछला|मागे|मागील/],
  ["repeat", /\b(repeat|again|say that again|phir se)\b|फिर से|दोबारा|पुन्हा/],
  ["summary", /\b(summary|summarise|summarize)\b|सारांश/],
  ["no", /^(no|not now|nahin|nahi|नहीं|नको|नाही)$/],
  ["yes", /^(yes|yeah|read|read it|go ahead|sure|haan|ha|हाँ|हां|हो|वाचा|पढ़ो|पढ़िए)$/],
  ["next", /\b(next|done|go on|continue|ready|okay|ok)\b|aage|agla|आगे|अगला|हो गया|पुढे|पुढचं|झालं/],
];
const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
const hasRecognition = () => !!Rec;
let rec = null, recRestarts = 0, recWindow = 0;
function matchCommand(heard) {
  const t = heard.toLowerCase().trim().replace(/[.!?।]+$/, "");
  for (const [cmd, re] of COMMANDS) if (re.test(t)) return cmd;
  return null;
}
function startListening() {
  if (!Rec || !S.plan) return;
  if (rec) { try { rec.abort(); } catch (_) { /* stopped */ } }
  rec = new Rec();
  rec.lang = BCP[S.plan.lang] || "en-IN";
  rec.continuous = true;
  rec.interimResults = false;
  rec.onresult = (ev) => {
    const r = ev.results[ev.results.length - 1];
    const heard = (r && r[0] ? r[0].transcript : "").trim();
    if (!heard) return;
    S.heard = heard.slice(0, 60);
    const cmd = matchCommand(heard);
    const words = heard.split(/\s+/).length;
    // Echo guard: the microphone also hears the narrator. Only short commands count while it speaks.
    const speaking = !audio.paused || (hasBrowserVoice() && speechSynthesis.speaking);
    const echo = speaking && words > 4;
    if (echo) { render(); return; }
    onVoice(cmd, heard);
  };
  rec.onerror = (ev) => {
    if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
      S.listening = false; S.mic = false;
      notify("info", "The microphone is blocked, so voice commands are off. Use the buttons, or allow the microphone in the address bar.");
    }
  };
  rec.onend = () => {
    if (!S.listening) return;
    const now = Date.now();
    if (now - recWindow > 60000) { recWindow = now; recRestarts = 0; }
    if (++recRestarts > 20) { S.listening = false; render(); return; }     // bounded restarts
    setTimeout(() => { try { if (S.listening && rec) rec.start(); } catch (_) { /* busy */ } }, 300);
  };
  try { rec.start(); S.listening = true; S.mic = true; savePrefs(); } catch (_) { S.listening = false; }
  render();
}
function stopListening() {
  S.listening = false;
  if (rec) { try { rec.abort(); } catch (_) { /* stopped */ } rec = null; }
}
function onVoice(cmd, heard) {
  if (S.phase === "cook") {
    const c2 = cmd === "yes" ? "next" : cmd;
    if (c2 && c2 !== "no" && c2 !== "summary") cookCommand(c2); else render();
    return;
  }
  if (S.phase === "asking" && S.panel === "confirm") {
    if (cmd === "yes" || cmd === "next") startReading(0);
    else if (cmd === "summary") showSummary();
    else if (cmd === "no" || cmd === "wait") stopAll();
    else if (heard.split(/\s+/).length >= 2) askPart(heard);
    return;
  }
  if (S.phase === "reading") {
    if (cmd === "wait") pause();
    else if (cmd === "next") (S.playing ? jump(S.idx + 1) : play());
    else if (cmd === "back") jump(S.idx - 1);
    else if (cmd === "repeat") jump(S.idx);
    else if (cmd === "yes") play();
  }
}

// ===================================================================== notices
let toastTimer = null;
function notify(kind, text, action) {
  S.toast = { kind, text, action: action || null };
  announce(text);
  clearTimeout(toastTimer);
  if (kind !== "error") toastTimer = setTimeout(() => { S.toast = null; render(); }, 9000);
  render();
}
function announce(text) { live.textContent = ""; setTimeout(() => { live.textContent = text; }, 30); }

// ===================================================================== lock-screen and media keys
function updateMedia() {
  if (!("mediaSession" in navigator)) return;
  try {
    if (!S.plan || S.phase !== "reading") { navigator.mediaSession.playbackState = "none"; return; }
    navigator.mediaSession.metadata = new MediaMetadata({ title: S.plan.result.topic || S.plan.result.title || "Sutradhar", artist: "Sutradhar", album: LANG_NAME[S.plan.lang] || "" });
    navigator.mediaSession.playbackState = S.playing ? "playing" : "paused";
  } catch (_) { /* optional */ }
}

// ===================================================================== render (idempotent: builds panels only when their key changes)
function focusFirst() {
  if (COARSE() && !S.kbd) return;                    // touch: never jump the page to a button
  requestAnimationFrame(() => { const b = cardEl.querySelector(".btn.primary, .btn, .chip-btn, .field"); if (b) b.focus({ preventScroll: true }); });
}

function dockBottom() {
  const vh = window.innerHeight;
  const barH = bar.offsetHeight || 56;
  const edge = 16;
  const max = Math.max(edge, vh - barH - edge - (stripHost ? 52 : 8));
  return Math.round(edge + S.yFrac * (max - edge));
}

function render() {
  const w = W();
  const reading = S.phase === "reading" || S.phase === "turning" || S.phase === "cook";
  dock.dataset.side = S.side;
  dock.dataset.reading = String(reading);
  dock.dataset.look = S.look;
  dock.dataset.tone = S.tone;
  if (stripEl) {
    stripEl.dataset.look = S.look;
    stripEl.dataset.tone = S.stripTone;
    for (const b of stripEl.querySelectorAll(".look-switch button")) b.setAttribute("aria-pressed", String(b.dataset.look === S.look));
  }
  dock.classList.toggle("dragging", S.dragging);
  dock.style.setProperty("--dock-bottom", `${dockBottom()}px`);

  bar.dataset.shape = reading ? "pill" : "orb";
  bar.dataset.phase = S.phase;
  const badge = orbBtn.querySelector(".badge");
  const bad = S.problem && S.panel === "problem";
  badge.hidden = !bad;
  if (bad) { badge.dataset.kind = S.problem.kind === "offline" ? "info" : "error"; badge.textContent = "!"; }
  orbBtn.setAttribute("aria-label",
    S.phase === "understanding" ? "Sutradhar is understanding the page"
      : reading ? "Sutradhar. Drag to move" : "Sutradhar: read this page aloud (Alt+Shift+S)");
  orbBtn.setAttribute("aria-expanded", String(!!S.panel));
  orbBtn.title = reading ? "" : "Sutradhar: read this page aloud. Press and hold (or right-click) for options";

  captionEl.hidden = !reading;
  controls.hidden = !reading;
  if (reading) renderCaption();
  const n = S.plan ? S.plan.blocks.length : 0;
  if (S.phase === "cook") {
    const waiting = !!(S.cook && S.cook.paused);
    playBtn.innerHTML = waiting ? ICON.play : ICON.pause;
    playBtn.setAttribute("aria-label", waiting ? "Continue: repeat this step" : "Wait");
  } else {
    playBtn.innerHTML = S.playing ? ICON.pause : (S.ended ? ICON.again : ICON.play);
    playBtn.setAttribute("aria-label", S.playing ? "Pause" : (S.ended ? "Read again" : "Play"));
  }
  prevBtn.disabled = S.phase !== "reading" || S.idx <= 0;
  nextBtn.disabled = S.phase !== "reading" || (S.idx >= n - 1 && !(S.ended && S.plan && S.plan.next));
  nextBtn.setAttribute("aria-label", S.ended && S.plan && S.plan.next ? "Next page" : "Next part");
  playBtn.disabled = S.phase === "turning";
  if (S.phase === "cook") { prevBtn.disabled = !S.cook || S.cook.i === 0; nextBtn.disabled = !S.cook || S.cook.i + 1 >= S.cook.items.length; }
  moreBtn.setAttribute("aria-expanded", String(S.panel === "menu"));

  // first-run hint, or what the orb is doing right now
  const busy = S.phase === "understanding";
  hintEl.hidden = !(busy || (S.hint && S.phase === "rest" && !S.panel));
  const hintKey = busy ? `busy|${pageLang()}` : `hint|${pageLang()}`;
  if (!hintEl.hidden && hintEl.dataset.key !== hintKey) {
    hintEl.dataset.key = hintKey;
    hintEl.replaceChildren(...(busy
      ? [h("span", { class: "spinner", "aria-hidden": "true" }), h("span", { lang: pageLang() }, w.understanding)]
      : [h("span", { lang: pageLang() }, w.tap),
         h("button", { class: "ib", type: "button", "aria-label": "Dismiss", html: ICON.close, onclick: () => { S.hint = false; savePrefs(); render(); } })]));
  }

  // toast
  toastEl.hidden = !S.toast || S.panel === "problem";
  if (S.toast) {
    const key = `${S.toast.kind}|${S.toast.text}`;
    if (toastEl.dataset.key !== key) {
      toastEl.dataset.key = key;
      toastEl.dataset.kind = S.toast.kind;
      toastEl.replaceChildren(
        h("span", { class: "ico", "aria-hidden": "true" }, S.toast.kind === "error" ? "!" : S.toast.kind === "ok" ? "✓" : "i"),
        h("span", { class: "msg" }, S.toast.text),
        h("button", { class: "ib", type: "button", "aria-label": "Dismiss", html: ICON.close, onclick: () => { S.toast = null; render(); } }));
    }
  }

  backChip.hidden = !(S.offFollow && S.phase === "reading" && S.playing);
  renderPanel();
  updateThread();
}

function renderCaption() {
  const w = W();
  const lang = S.plan ? (S.plan.lang === "other" ? "" : S.plan.lang) : "";
  let main = "", sub = "";
  if (S.phase === "turning") {
    const label = (S.plan && S.plan.next && S.plan.next.label) || "";
    main = w.turning; sub = label && !/^rel=/.test(label) ? label : w.finished;
  }
  else if (S.phase === "cook" && S.cook) {
    const c = S.cook, it = c.items[c.i];
    const steps = c.items.length - (c.items[0].ing ? 1 : 0);
    main = it.text;
    sub = it.ing ? w.ingredients : w.step(c.i + (c.items[0].ing ? 0 : 1), steps);
    if (c.timer && !c.timer.done) sub += ` · ${fmtTime(c.timer.left != null ? c.timer.left : c.timer.total)}`;
  } else if (S.plan) {
    const b = S.plan.blocks[S.idx];
    const s = b && b.sents[Math.max(0, S.sent)];
    main = S.ended ? (S.plan.next && S.auto ? w.turning : w.end) : (s ? s.text : "");
    const n = S.plan.blocks.length;
    sub = S.ended ? w.finished : w.part(S.idx + 1, n);
    if (S.focus) sub += ` · ${S.focus.note || ""}`;
    if (!S.playing && !S.ended) sub += " · Paused";
    if (S.voice === "browser") sub += " · Browser voice";
  }
  const key = `${main}|${sub}|${lang}`;
  if (captionEl.dataset.key === key) return;
  captionEl.dataset.key = key;
  captionEl.lang = lang;
  captionEl.replaceChildren(h("span", { class: "sub" }, sub), h("span", { class: "text" }, main));
}

function fmtTime(sec) { return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }
function renderTimer() {
  const c = S.cook;
  const t = cardEl.querySelector(".timer");
  if (!c || !c.timer || !t) { if (S.phase === "cook") renderCaption(); return; }
  const left = c.timer.left != null ? c.timer.left : c.timer.total;
  t.querySelector(".time").textContent = fmtTime(left);
  t.querySelector(".fill").style.width = `${Math.round((1 - left / c.timer.total) * 100)}%`;
  t.dataset.done = String(!!c.timer.done);
  renderCaption();
}

function panelKey() {
  const p = S.panel;
  if (!p) return "";
  if (p === "confirm") return `confirm|${S.gen}|${S.listening}|${S.voice}`;
  if (p === "summary") return `summary|${S.gen}|${S.summaryBusy}|${S.summary ? S.summary.summary.length : 0}`;
  if (p === "onepart") return `onepart|${S.gen}|${S.partBusy}|${S.listening}`;
  if (p === "menu") return `menu|${S.speed}|${S.dim}|${S.auto}|${S.listening}|${S.focus ? 1 : 0}|${S.phase}`;
  if (p === "problem") return `problem|${S.problem ? S.problem.title : ""}`;
  if (p === "cook") { const c = S.cook; return c ? `cook|${c.i}|${c.speaking}|${c.paused}|${c.status}|${!!c.timer}|${c.timer ? c.timer.done : ""}|${S.listening}|${S.heard}` : "cook"; }
  return p;
}

function renderPanel() {
  cardEl.hidden = !S.panel;
  if (!S.panel) { cardEl.dataset.key = ""; return; }
  const key = panelKey();
  if (cardEl.dataset.key === key) { if (S.panel === "cook") renderTimer(); return; }
  cardEl.dataset.key = key;
  const kids = (PANELS[S.panel] ? PANELS[S.panel]() : []).filter((k) => k != null && k !== false);
  cardEl.replaceChildren(...kids);
  const title = cardEl.querySelector("h2");
  if (title) { title.id = "sd-card-title"; cardEl.setAttribute("aria-labelledby", "sd-card-title"); }
  if (S.panel === "cook") renderTimer();
}

const PANELS = {
  confirm() {
    const p = S.plan, w = W();
    if (!p) return [];
    const lang = p.lang === "other" ? "" : p.lang;
    const smart = p.result.mode === "smart";
    const chips = h("div", { class: "chips" },
      h("span", { class: "chip" }, LANG_NAME[p.lang] || LANG_NAME.other),
      h("span", { class: "chip", lang }, w.min(p.minutes)),
      h("span", { class: smart ? "chip smart" : "chip", title: smart ? "Gemini picked the real content and skipped the rest" : "Simple rules picked the content (Gemini not used)" }, smart ? w.smart : w.basic));
    const choices = h("div", { class: "choices" },
      h("button", { class: "btn primary", type: "button", lang, onclick: () => startReading(0), html: ICON.play }, w.read),
      h("button", { class: "btn", type: "button", lang, onclick: showSummary }, w.summary),
      h("button", { class: "btn", type: "button", lang, onclick: () => { S.panel = "onepart"; S.panelKey = ""; render(); focusFirst(); } }, w.onepart),
      p.cook && p.cook.steps && p.cook.steps.length ? h("button", { class: "btn", type: "button", lang, onclick: startCook }, w.cook) : null);
    const skipped = p.result.skipped ? h("p", { class: "note", lang }, w.skip(p.result.skipped)) : null;
    const gist = smart && p.result.summary && norm(p.result.summary) !== norm(p.result.topic || "") ? h("p", { class: "lead", lang }, p.result.summary) : null;
    const foot = h("div", { class: "row end" },
      hasRecognition() ? micToggle("Answer by voice") : h("span"),
      h("button", { class: "btn quiet", type: "button", lang, onclick: stopAll }, w.notnow));
    return [chips, h("h2", { lang }, p.confirm), gist, skipped, choices, foot];
  },
  summary() {
    if (S.summaryBusy || !S.summary) {
      return [h("p", { class: "label" }, "Summary"), h("h2", null, "Writing a short summary…"), h("p", null, "Gemini is summarising the page in its own language.")];
    }
    const lang = S.summary.language && S.summary.language !== "other" ? S.summary.language : "";
    return [
      h("p", { class: "label" }, "Summary"),
      h("p", { class: "lead summary-text", lang }, S.summary.summary),
      h("p", { class: "note" }, S.summary.label || "Summary by Gemini, not the page's own words."),
      h("div", { class: "choices" },
        h("button", { class: "btn primary", type: "button", onclick: () => startReading(0), html: ICON.play }, "Read the whole page"),
        h("button", { class: "btn", type: "button", onclick: () => speakLine(S.summary.summary, S.summary.language || S.plan.lang, "summary"), html: ICON.again }, "Listen again"),
        h("button", { class: "btn quiet", type: "button", onclick: () => { stopSound(); S.panel = "confirm"; S.panelKey = ""; render(); } }, "Back")),
    ];
  },
  onepart() {
    const p = S.plan;
    const lang = p && p.lang !== "other" ? p.lang : "";
    const secs = (p && p.sections) || [];
    const field = h("input", { class: "field", type: "text", maxlength: "200", "aria-label": "What should I read?", placeholder: "e.g. just the ingredients", lang, disabled: S.partBusy || null });
    const form = h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); askPart(field.value); } },
      field, h("button", { class: "btn", type: "submit", disabled: S.partBusy || null }, S.partBusy ? "Finding…" : "Find"));
    return [
      h("p", { class: "label" }, "One part"),
      h("h2", null, "Which part should I read?"),
      secs.length ? h("div", { class: "row" }, ...secs.map((s, k) => h("button", { class: "chip-btn", type: "button", lang, title: s.title, onclick: () => playSection(k) }, s.title))) : null,
      h("p", null, secs.length ? "Or say or type what you want." : "Say or type what you want to hear."),
      form,
      h("div", { class: "row end" }, hasRecognition() ? micToggle("Say it") : h("span"),
        h("button", { class: "btn quiet", type: "button", onclick: () => { S.panel = "confirm"; S.panelKey = ""; render(); } }, "Back")),
    ];
  },
  menu() {
    const item = (label, val, fn) => h("button", { class: "item", type: "button", onclick: fn }, h("span", null, label), val != null ? h("span", { class: "val" }, val) : null);
    const items = [
      S.focus || S.stopAt != null ? item("Read the whole page", null, () => { S.panel = null; readEverything(); }) : null,
      S.plan && S.phase === "reading" ? item("Summary", null, () => { pause(); showSummary(); }) : null,
      S.plan && S.phase === "reading" ? item("One part", null, () => { pause(); S.phase = "asking"; S.panel = "onepart"; S.panelKey = ""; render(); focusFirst(); }) : null,
      S.phase === "rest" ? item("Read this page", null, () => { S.panel = null; understand(); }) : null,
      item("Look", S.look === "liquid" ? "Liquid glass" : "Minimal glass", () => setLook(S.look === "liquid" ? "minimal" : "liquid")),
      item("Speed", `${SPEEDS[S.speed]}×`, () => { S.speed = (S.speed + 1) % SPEEDS.length; audio.playbackRate = SPEEDS[S.speed]; if (S.voice === "browser" && S.playing) playBlock(S.idx); savePrefs(); render(); }),
      item("Dim the rest of the page", S.dim ? "On" : "Off", () => { S.dim = !S.dim; savePrefs(); if (S.dim) dimClutter(); else undim(); render(); }),
      S.plan && S.plan.next ? item("Turn pages by itself", S.auto ? "On" : "Off", () => { S.auto = !S.auto; savePrefs(); render(); }) : null,
      hasRecognition() && S.phase === "reading" ? item("Hands-free commands", S.listening ? "On" : "Off", () => { if (S.listening) { stopListening(); render(); } else startListening(); }) : null,
      h("hr"),
      HOST && HOST.hide ? item("Hide on this site", null, () => { stopAll(); HOST.hide("site"); }) : null,
      HOST && HOST.hide ? item("Hide for an hour", null, () => { stopAll(); HOST.hide("hour"); }) : null,
      S.phase !== "rest" ? item("Stop reading", null, stopAll) : null,
    ];
    return [h("div", { class: "menu", role: "menu" }, ...items.filter(Boolean))];
  },
  problem() {
    const pr = S.problem;
    if (!pr) return [];
    return [
      h("div", { class: "card-head" }, h("h2", null, pr.title),
        h("button", { class: "ib", type: "button", "aria-label": "Close", html: ICON.close, onclick: closeProblem })),
      h("p", null, pr.text),
      h("div", { class: "choices" }, ...pr.actions.map((a) => h("button", { class: a.primary ? "btn primary" : "btn", type: "button", onclick: () => { if (a.fn !== closeProblem) { S.problem = null; S.panel = null; } a.fn(); } }, a.label))),
    ];
  },
  cook() {
    const c = S.cook, w = W();
    if (!c) return [];
    const it = c.items[c.i];
    const lang = S.plan.lang === "other" ? "" : S.plan.lang;
    const steps = c.items.length - (c.items[0].ing ? 1 : 0);
    const timer = c.timer ? h("div", { class: "timer", "data-done": String(!!c.timer.done) },
      h("div", { class: "time", "aria-live": "off" }, fmtTime(c.timer.left != null ? c.timer.left : c.timer.total)),
      h("div", { class: "track" }, h("div", { class: "fill" })),
      h("p", { class: "note", lang }, c.timer.done ? "Time's up" : c.timer.check ? `Then check: ${c.timer.check}` : "Timer running")) : null;
    const btn = (label, cmd, extra) => h("button", { class: `btn${extra || ""}`, type: "button", onclick: () => cookCommand(cmd) }, label);
    return [
      h("div", { class: "card-head" },
        h("p", { class: "label", lang }, it.ing ? w.ingredients : w.step(c.i + (c.items[0].ing ? 0 : 1), steps)),
        h("button", { class: "ib", type: "button", "aria-label": "Leave cook-along", html: ICON.close, onclick: exitCook })),
      h("p", { class: "step", lang }, it.text),
      timer,
      h("div", { class: "cook-grid" },
        btn("Back", "back"), btn("Repeat", "repeat"), btn(c.paused ? "Waiting" : "Wait", "wait"),
        btn("+1 minute", "more"), btn("Time left", "time"), btn("Next", "next", " primary")),
      h("div", { class: "row end" },
        hasRecognition() ? h("span", { class: "listening", "data-on": String(S.listening) }, h("span", { class: "dot", "aria-hidden": "true" }), S.listening ? "Listening" : "Voice off") : h("span", { class: "note" }, "Voice commands need Chrome."),
        hasRecognition() ? micToggle(S.listening ? "Turn voice off" : "Turn voice on") : null),
      h("p", { class: "hint", lang }, c.speaking ? "Speaking…" : (c.status || kt().ready)),
      hasRecognition() ? h("p", { class: "hint" }, `Say: next · wait · repeat · back · time left · one more minute${S.heard ? `  (heard: “${S.heard}”)` : ""}`) : null,
    ];
  },
};

function micToggle(label) {
  return h("button", { class: "btn quiet", type: "button", "aria-pressed": String(S.listening), html: ICON.mic,
    onclick: () => { if (S.listening) { stopListening(); render(); } else startListening(); } }, S.listening && label === "Answer by voice" ? "Listening…" : label);
}

// the thread vibrates with the voice (real levels on desktop, a gentle wave on phones)
let raf = 0, phaseT = 0;
function updateThread() {
  const speaking = !audio.paused && !!audio.getAttribute("src") || (hasBrowserVoice() && speechSynthesis.speaking);
  if (speaking && MOTION_OK()) { if (!raf) raf = requestAnimationFrame(frame); }
  else { cancelAnimationFrame(raf); raf = 0; setThread(2.2); }
}
function frame(t) {
  raf = 0;
  const speaking = !audio.paused && !!audio.getAttribute("src") || (hasBrowserVoice() && speechSynthesis.speaking);
  if (!speaking || !MOTION_OK()) { setThread(2.2); return; }
  let level = 0.35 + 0.25 * Math.sin(t / 180) * Math.sin(t / 470);
  if (analyser && levels) {
    analyser.getByteTimeDomainData(levels);
    let sum = 0;
    for (let i = 0; i < levels.length; i++) { const v = (levels[i] - 128) / 128; sum += v * v; }
    level = Math.min(1, Math.sqrt(sum / levels.length) * 4);
  }
  phaseT += 0.35;
  setThread(2.2 + level * 4.2 * Math.sin(phaseT));
  raf = requestAnimationFrame(frame);
}
function setThread(a) {
  const p = threadPath();
  if (p) p.setAttribute("d", `M2 12 Q 7 ${(12 - a).toFixed(2)} 12 12 T 22 12`);
}

// ===================================================================== moving the orb: drag, dock to an edge, remember per site
let drag = null;
let pressTimer = null;
function onPointerDown(e) {
  if (e.button !== 0) return;
  drag = { id: e.pointerId, x0: e.clientX, y0: e.clientY, moved: false, b0: dockBottom() };
  clearTimeout(pressTimer);
  if (S.phase === "rest") pressTimer = setTimeout(() => { if (drag && !drag.moved) { drag = null; suppressClick = true; openMenu(); setTimeout(() => { suppressClick = false; }, 400); } }, 550);
}
function openMenu() {
  S.hint = false;
  S.panel = S.panel === "menu" ? null : "menu"; S.panelKey = "";
  render();
  if (S.panel === "menu") focusFirst();
}
function onPointerMove(e) {
  if (!drag || e.pointerId !== drag.id) return;
  const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
  if (!drag.moved && Math.hypot(dx, dy) < 8) return;
  clearTimeout(pressTimer);
  if (!drag.moved) { drag.moved = true; S.dragging = true; try { orbBtn.setPointerCapture(e.pointerId); } catch (_) { /* fine */ } }
  const vh = window.innerHeight, edge = 16;
  const max = Math.max(edge, vh - (bar.offsetHeight || 56) - edge - (stripHost ? 52 : 8));
  const bottom = Math.min(max, Math.max(edge, drag.b0 - dy));
  S.yFrac = max > edge ? (bottom - edge) / (max - edge) : 0;
  S.side = e.clientX < window.innerWidth / 2 ? "left" : "right";
  render();
}
function onPointerUp(e) {
  clearTimeout(pressTimer);
  if (!drag || e.pointerId !== drag.id) return;
  const moved = drag.moved;
  drag = null;
  if (moved) { S.dragging = false; savePosition(); render(); updateTone(); e.preventDefault(); suppressClick = true; setTimeout(() => { suppressClick = false; }, 0); }
}
let suppressClick = false;

async function savePosition() {
  const all = (await store.get(KEY_POS)) || {};
  all[location.host || "local"] = { side: S.side, y: Math.round(S.yFrac * 1000) / 1000 };
  const keys = Object.keys(all);
  if (keys.length > 200) delete all[keys[0]];                // bounded
  await store.set(KEY_POS, all);
}
async function savePrefs() {
  await store.set(KEY_PREFS, { dim: S.dim, speed: S.speed, auto: S.auto, mic: S.mic, look: S.look, seenHint: !S.hint || S.firstRunDone });
}

// ===================================================================== events
function onOrb() {
  if (suppressClick) return;
  unlockAudio();
  S.hint = false; S.firstRunDone = true; savePrefs();
  if (S.phase === "rest") {
    if (S.panel === "problem") { closeProblem(); return; }
    understand();
  } else if (S.phase === "understanding") { /* still working; the glow says so */ }
  else if (S.phase === "asking") { S.panel = S.panel ? null : (S.summary ? "summary" : "confirm"); S.panelKey = ""; render(); }
  else if (S.phase === "reading") { S.playing ? pause() : play(); }
  else if (S.phase === "cook") { S.panel = S.panel === "cook" ? null : "cook"; S.panelKey = ""; render(); }
}

function bind() {
  orbBtn.addEventListener("click", onOrb);
  orbBtn.addEventListener("contextmenu", (e) => { if (S.phase === "rest") { e.preventDefault(); openMenu(); } });
  let toneTimer = null;
  window.addEventListener("scroll", () => { if (S.look !== "liquid") return; clearTimeout(toneTimer); toneTimer = setTimeout(updateTone, 120); }, { passive: true });
  orbBtn.addEventListener("pointerdown", onPointerDown);
  window.addEventListener("pointermove", onPointerMove, { passive: true });
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerUp);
  playBtn.addEventListener("click", () => {
    unlockAudio();
    if (S.phase === "cook") { cookCommand(S.cook && S.cook.paused ? "repeat" : "wait"); return; }
    if (S.ended) { startReading(0); return; }
    S.playing ? pause() : play();
  });
  prevBtn.addEventListener("click", () => (S.phase === "cook" ? cookCommand("back") : jump(S.idx - 1)));
  nextBtn.addEventListener("click", () => {
    if (S.phase === "cook") { cookCommand("next"); return; }
    if (S.ended && S.plan && S.plan.next) { turnPage(); return; }
    jump(S.idx + 1);
  });
  moreBtn.addEventListener("click", () => { S.panel = S.panel === "menu" ? (S.phase === "cook" ? "cook" : null) : "menu"; S.panelKey = ""; render(); if (S.panel === "menu") focusFirst(); });

  audio.addEventListener("timeupdate", onTime);
  audio.addEventListener("play", () => { updateThread(); render(); });
  audio.addEventListener("pause", updateThread);
  audio.addEventListener("ended", () => { updateThread(); if (audio.dataset.kind === "block" && S.playing) advance(); });
  audio.addEventListener("error", () => {
    if (audio.dataset.kind !== "block" || !S.playing) return;
    toBrowserVoice(null);
    if (S.voice === "browser") readBrowser(S.idx, S.gen);
  });

  for (const ev of ["wheel", "touchmove"]) window.addEventListener(ev, userScrolled, { passive: true });
  window.addEventListener("keydown", (e) => {
    S.kbd = true;
    if (e.altKey && e.shiftKey && (e.code === "KeyS" || e.key === "S" || e.key === "s")) {
      e.preventDefault(); unlockAudio();
      if (S.phase === "rest") understand(); else if (S.phase === "reading") (S.playing ? pause() : play()); else onOrb();
      return;
    }
    if (e.key === "Escape") {
      if (S.panel === "menu") { S.panel = S.phase === "cook" ? "cook" : null; S.panelKey = ""; render(); moreBtn.focus(); return; }
      if (S.panel && S.panel !== "cook") { if (S.panel === "problem") closeProblem(); else { S.panel = null; render(); orbBtn.focus({ preventScroll: true }); } return; }
      if (S.hint) { S.hint = false; savePrefs(); render(); }
      return;
    }
    if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", " ", "Home", "End"].includes(e.key) && !e.composedPath().includes(hostEl)) userScrolled();
    const origin = e.composedPath()[0];
    if (e.composedPath().includes(hostEl) && S.phase === "reading" && (e.key === "ArrowRight" || e.key === "ArrowLeft") && !(origin && origin.tagName === "INPUT")) {
      e.preventDefault(); jump(S.idx + (e.key === "ArrowRight" ? 1 : -1));
    }
  }, true);
  window.addEventListener("pointerdown", () => { S.kbd = false; unlockAudio(); }, { capture: true, passive: true });
  window.addEventListener("resize", () => render(), { passive: true });
  window.addEventListener("online", () => { if (S.problem && S.problem.kind === "offline") notify("ok", "You're back online. Tap the orb to try again."); });
  window.addEventListener("pagehide", () => { stopSound(); undim(); clearMarks(); });
  // clicking outside the overlay closes an open menu
  document.addEventListener("click", (e) => { if (S.panel === "menu" && !e.composedPath().includes(hostEl)) { S.panel = S.phase === "cook" ? "cook" : null; render(); } });

  if ("mediaSession" in navigator) {
    const set = (a, fn) => { try { navigator.mediaSession.setActionHandler(a, fn); } catch (_) { /* unsupported */ } };
    set("play", play); set("pause", pause);
    set("previoustrack", () => jump(S.idx - 1)); set("nexttrack", () => jump(S.idx + 1));
  }
  if (hasBrowserVoice()) speechSynthesis.onvoiceschanged = () => {};
}

// ===================================================================== demo strip (sample sites only)
const SITES = [
  ["news-en", "News"], ["story-1", "Story"], ["recipe-en", "Recipe"], ["article-hi", "हिन्दी"],
  ["article-mr", "मराठी"], ["forum-en", "Forum"], ["reference-en", "Encyclopedia"],
];
function mountStrip() {
  stripHost = document.createElement("sutradhar-strip");
  const root = stripHost.attachShadow({ mode: "open" });
  adoptStyles(root, SD_CSS);
  const current = SAMPLE.startsWith("story-") ? "story-1" : SAMPLE;
  const links = SITES.map(([id, label]) => h("a", { href: `/site/${id}`, "aria-current": id === current ? "page" : null, lang: /[^\x00-\x7F]/.test(label) ? (id.endsWith("hi") ? "hi" : "mr") : null }, label));
  const select = h("select", { class: "field", "aria-label": "Choose a sample site", onchange: (e) => location.assign(e.target.value) },
    ...SITES.map(([id, label]) => h("option", { value: id === "read" ? "/read" : `/site/${id}`, selected: id === current || null }, label)),
    h("option", { value: "/read" }, "Your own link or text"), h("option", { value: "/about" }, "About Sutradhar"));
  const lookSwitch = h("div", { class: "look-switch", role: "group", "aria-label": "Look of the orb" },
    h("button", { type: "button", "data-look": "minimal", "aria-pressed": "true", onclick: () => setLook("minimal") }, "Minimal"),
    h("button", { type: "button", "data-look": "liquid", "aria-pressed": "false", onclick: () => setLook("liquid") }, "Liquid"));
  const strip = h("nav", { class: "strip glass strong", "aria-label": "Sutradhar demo" },
    h("a", { class: "brand", href: "/about", html: BEAD() }, h("span", null, "Sutradhar")),
    h("span", { class: "where" }, "A sample site. Tap the orb to hear it."),
    h("div", { class: "sites" }, ...links, h("a", { href: "/read" }, "Your link"), h("a", { href: "/about" }, "About")),
    select, lookSwitch);
  stripEl = strip;
  root.append(strip);
  document.documentElement.append(stripHost);
  try { document.body.style.setProperty("padding-top", "44px"); } catch (_) { /* fine */ }
}

// ===================================================================== start
async function mount() {
  if (!document.body) { document.addEventListener("DOMContentLoaded", mount, { once: true }); return; }
  const prefs = (await store.get(KEY_PREFS)) || {};
  S.dim = prefs.dim !== false; S.speed = Number.isInteger(prefs.speed) && prefs.speed >= 0 && prefs.speed < SPEEDS.length ? prefs.speed : 0;
  S.auto = prefs.auto !== false; S.mic = !!prefs.mic; S.look = prefs.look === "liquid" ? "liquid" : "minimal";
  const pos = ((await store.get(KEY_POS)) || {})[location.host || "local"];
  if (pos && (pos.side === "left" || pos.side === "right")) { S.side = pos.side; S.yFrac = Math.min(1, Math.max(0, Number(pos.y) || 0)); }
  if (MODE === "demo") mountStrip();
  document.documentElement.append(hostEl);
  bind();
  const cont = session.get(KEY_CONTINUE);
  session.del(KEY_CONTINUE);
  S.hint = !prefs.seenHint && !(cont && Date.now() - cont.at < 90000) && MODE !== "reader";
  render();
  updateTone();
  if (cont && Date.now() - cont.at < 90000) { understand({ auto: true }); return; }
  if (MODE === "reader" && window.SutradharReader && window.SutradharReader.autostart) understand();
}

window.Sutradhar = { version: SD_TOKENS.version, understand: () => understand(), stop: stopAll,
  _state: () => ({ phase: S.phase, panel: S.panel, idx: S.idx, sent: S.sent, playing: S.playing, ended: S.ended, voice: S.voice,
                   blocks: S.plan ? S.plan.blocks.length : 0, side: S.side, toast: S.toast && S.toast.text, follow: S.follow }) };
mount();
