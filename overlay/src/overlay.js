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
const SPEEDS = [0.75, 0.9, 1, 1.15, 1.3, 1.5, 1.75, 2];
const SPEED_WORDS = {
  0.75: "0.75x, much slower",
  0.9: "0.9x, a little slower",
  1: "1x, normal",
  1.15: "1.15x, a little faster",
  1.3: "1.3x, faster",
  1.5: "1.5x, brisk",
  1.75: "1.75x, fast",
  2: "2x, twice as fast",
};
const DEFAULT_GUIDE_SPEEDS = { cook: 2, workout: 2, breathing: 2, meditation: 2, sleep: 1, steps: 2 };
const DEFAULT_AMBIENCE = { reading: "off", cook: "off", steps: "off", workout: "off", breathing: "rain", meditation: "rain", sleep: "rain" };
const AMBIENCE_GUIDE_MODES = new Set(["workout", "breathing", "meditation", "sleep"]);
const BCP = { en: "en-IN", hi: "hi-IN", mr: "mr-IN", other: "" };
const ANCHOR = "data-sutradhar-id";
const DIM = "data-sutradhar-dim";
const NOW = "data-sutradhar-now";
const KEY_PREFS = "sutradhar:v1:prefs";
const KEY_POS = "sutradhar:v1:pos";
const KEY_CONTINUE = "sutradhar:v1:continue";
const KEY_BOOKMARKS = "sutradhar:v1:bookmarks";
const KEY_ROUTINES = "sutradhar:v1:routines";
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
  return { url: URL.createObjectURL(blob), blob, model: res.headers.get("X-Sutradhar-Model") || "", cache: res.headers.get("X-Sutradhar-Cache") || "" };
}

// Private pages (extension): nothing is ever sent, whatever path asks. Checked at every call.
const privatePage = () => !!(HOST && HOST.isPrivate && HOST.isPrivate());
async function api(path, body, timeoutMs) {
  if (privatePage()) throw new ApiError("PRIVATE", "On private pages nothing is sent.", false);
  if (!HOST) return fetchApi(path, body, timeoutMs, false);
  const r = await HOST.api(path, body, { timeoutMs });
  if (!r || !r.ok) throw new ApiError((r && r.code) || "NETWORK", (r && r.message) || "Couldn't reach Sutradhar.", r ? r.retryable : true);
  return r.json;
}

async function apiAudio(text, lang) {
  if (privatePage()) throw new ApiError("PRIVATE", "On private pages nothing is sent.", false);
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      if (!HOST) return await fetchApi("/api/tts", { text, lang }, TTS_TIMEOUT_MS, true);
      const r = await HOST.api("/api/tts", { text, lang }, { timeoutMs: TTS_TIMEOUT_MS, audio: true });
      if (!r || !r.ok) throw new ApiError((r && r.code) || "NETWORK", (r && r.message) || "Couldn't reach Sutradhar.", r ? r.retryable : true);
      const bytes = Uint8Array.from(atob(r.b64), (c) => c.charCodeAt(0));
      const blob = new Blob([bytes], { type: r.type || "audio/mpeg" });
      return { url: URL.createObjectURL(blob), blob, model: r.model || "", cache: r.cache || "" };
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

// First-run tour (13 Dec): the orb must not look like part of the website or a sales chatbot. Three short cards, shown
// once (again only if browser data is cleared), the orb bounces on arrival, then only a quiet wiggle now and then.
const TOUR = {
  en: { steps: ["New here? I'm Sutradhar, a reader that floats over any page. I'm not part of this website. Tap me and I'll read this page aloud.",
                "I ask first: read it, a summary, just one part, or a guide for recipes, workouts and breathing.",
                "Drag me to either side. Long-press me for speed, looks and more. Say “next” or “wait” when your hands are busy."],
        next: "Next", done: "Got it", skip: "Skip", of: (i, n) => `${i} of ${n}` },
  hi: { steps: ["नमस्ते, मैं सूत्रधार हूँ, हर पन्ने पर तैरने वाला वाचक। मैं इस वेबसाइट का हिस्सा नहीं हूँ। मुझे छुइए, मैं यह पन्ना पढ़कर सुनाऊँगा।",
                "मैं पहले पूछता हूँ: पूरा पढ़ूँ, सारांश, सिर्फ़ एक हिस्सा, या रेसिपी, व्यायाम और साँस के लिए मार्गदर्शन।",
                "मुझे किसी भी तरफ़ खींचिए। गति, रूप और बाकी के लिए मुझे दबाकर रखिए। हाथ व्यस्त हों तो “आगे” या “रुको” कहिए।"],
        next: "आगे", done: "समझ गया", skip: "छोड़ें", of: (i, n) => `${n} में से ${i}` },
  mr: { steps: ["नमस्कार, मी सूत्रधार, कोणत्याही पानावर तरंगणारा वाचक. मी या वेबसाइटचा भाग नाही. मला स्पर्श करा, मी हे पान वाचून दाखवतो.",
                "मी आधी विचारतो: पूर्ण वाचू, सारांश, फक्त एक भाग, की पाककृती, व्यायाम आणि श्वासासाठी मार्गदर्शन.",
                "मला कोणत्याही बाजूला ओढा. वेग, रूप आणि इतरांसाठी मला दाबून ठेवा. हात कामात असतील तर “पुढे” किंवा “थांबा” म्हणा."],
        next: "पुढे", done: "समजले", skip: "वगळा", of: (i, n) => `${n} पैकी ${i}` },
};

// ===================================================================== words (UI follows the page's language where it speaks to the reader)
const WORDS = {
  en: {
    read: "Read it", summary: "Summary", onepart: "One part", cook: "Cook with me", notnow: "Not now",
    guide: { cook: "Cook with me", workout: "Work out with me", breathing: "Breathe with me", meditation: "Guide me", sleep: "Wind down with me", steps: "Step by step" },
    min: (n) => `About ${n} min`, skip: (n) => `Skipping ${n} bits like menus, ads and comments.`,
    part: (i, n) => `Part ${i} of ${n}`, step: (i, n) => `Step ${i} of ${n}`, ingredients: "Ingredients",
    finished: "Finished", end: "That's the end of this page.", turning: "Turning to the next page…",
    smart: "Smart", basic: "Basic", tap: "Tap me. I'll read this page to you.", understanding: "Understanding the page…",
  },
  hi: {
    read: "पढ़िए", summary: "सारांश", onepart: "एक हिस्सा", cook: "साथ में पकाएँ", notnow: "अभी नहीं",
    guide: { cook: "साथ में पकाएँ", workout: "साथ में व्यायाम", breathing: "साथ में साँस लें", meditation: "मार्गदर्शन करें", sleep: "सोने की तैयारी", steps: "एक-एक चरण" },
    min: (n) => `लगभग ${n} मिनट`, skip: (n) => `मेनू, विज्ञापन और टिप्पणियों जैसे ${n} हिस्से छोड़ रहा हूँ।`,
    part: (i, n) => `भाग ${i} / ${n}`, step: (i, n) => `चरण ${i} / ${n}`, ingredients: "सामग्री",
    finished: "पूरा हुआ", end: "यह पन्ना पूरा हुआ।", turning: "अगला पन्ना खोल रहा हूँ…",
    smart: "स्मार्ट", basic: "सरल", tap: "मुझे छुइए, मैं यह पन्ना पढ़कर सुनाऊँगा।", understanding: "पन्ना समझ रहा हूँ…",
  },
  mr: {
    read: "वाचा", summary: "सारांश", onepart: "एक भाग", cook: "सोबत स्वयंपाक", notnow: "आत्ता नको",
    guide: { cook: "सोबत स्वयंपाक", workout: "सोबत व्यायाम", breathing: "सोबत श्वास घ्या", meditation: "मार्गदर्शन करा", sleep: "झोपेची तयारी", steps: "एकेक पायरी" },
    min: (n) => `सुमारे ${n} मिनिटे`, skip: (n) => `मेनू, जाहिराती आणि प्रतिक्रिया असे ${n} भाग वगळत आहे.`,
    part: (i, n) => `भाग ${i} / ${n}`, step: (i, n) => `पायरी ${i} / ${n}`, ingredients: "साहित्य",
    finished: "पूर्ण झाले", end: "हे पान पूर्ण झाले.", turning: "पुढचे पान उघडत आहे…",
    smart: "स्मार्ट", basic: "सोपे", tap: "मला स्पर्श करा, मी हे पान वाचून दाखवतो.", understanding: "पान समजून घेत आहे…",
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
  voice: "ai", voiceLabel: "", privateReading: false, toldFallback: false, speed: 2, guideSpeeds: { ...DEFAULT_GUIDE_SPEEDS }, auto: true, dim: true, follow: true, offFollow: false, keepLocked: true, toldLockVoice: false, seenLockGuide: false, countAloud: true, soundsOn: true, sleepSound: "rain", sleepSoundVol: 0.4, ambienceByMode: { ...DEFAULT_AMBIENCE }, preset: "off", rawPlan: null,
  toast: null, problem: null, summary: null, summaryBusy: false, partBusy: false,
  hint: false, firstRun: false, moreHint: false, seenMoreHint: false, mic: false, listening: false, heard: "", heardLive: "", heardAt: 0, heardFinal: false, micState: "off", toldMicWhy: false,
  side: "right", yFrac: 0, dragging: false, look: "liquid", tone: "light", stripTone: "dark",
  cook: null, gen: 0, live: "", kbd: false, routines: [], bookmark: null,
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
  minimise: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M6 10l6 6 6-6"/></svg>',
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
const moreBtn = h("button", { class: "ib more-btn", type: "button", "aria-label": "More options", "aria-haspopup": "true", html: ICON.more }, h("span", { class: "more-lbl" }, "More"));
const controls = h("div", { class: "controls" }, prevBtn, playBtn, nextBtn, moreBtn);
const bar = h("div", { class: "bar glass", "data-shape": "orb", "data-phase": "rest" }, orbBtn, captionEl, controls);
const veil = h("div", { class: "veil", hidden: true, "aria-hidden": "true" });
dock.append(hintEl, cardEl, toastEl, backChip, bar);
shadow.append(live, veil, dock);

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

/** Walk real page background colours under (x, y) and pick light or dark tone by WCAG relative luminance. */
function relLum(r, g, b) {
  const ch = (v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}
function pageTone() {
  const layers = [];
  for (const el of [document.body, document.documentElement]) {
    if (!el) continue;
    const m = /rgba?\(([^)]+)\)/.exec(getComputedStyle(el).backgroundColor || "");
    if (!m) continue;
    const [r, g, b, a = 1] = m[1].split(",").map((v) => parseFloat(v));
    if (a > 0.02) { layers.push([r, g, b, Math.min(1, a)]); if (a >= 0.98) break; }
  }
  const baseDark = matchMedia("(prefers-color-scheme: dark)").matches;
  let r = baseDark ? 16 : 255, g = baseDark ? 18 : 255, b = baseDark ? 20 : 255;
  for (let i = layers.length - 1; i >= 0; i--) {
    const [lr, lg, lb, a] = layers[i];
    r = lr * a + r * (1 - a); g = lg * a + g * (1 - a); b = lb * a + b * (1 - a);
  }
  const L = relLum(r, g, b);
  return (L + 0.05) / 0.054 >= 1.05 / (L + 0.05) ? "light" : "dark";
}
let toneQueued = false;
function updateTone() {
  if ((S.look !== "liquid" && S.look !== "clear") || toneQueued) return;
  toneQueued = true;
  requestAnimationFrame(() => {
    toneQueued = false;
    // The tint follows the page's own background (body, then html), not whichever section happens to be under the pill:
    // sampling under the pill flipped the look light/dark while scrolling, which read as "the theme keeps changing".
    const t = pageTone();
    const st = t;
    if (t !== S.tone || st !== S.stripTone) { S.tone = t; S.stripTone = st; render(); }
  });
}
const LOOKS = ["minimal", "liquid", "clear"];
const LOOK_LABEL = { minimal: "Minimal glass", liquid: "Liquid glass", clear: "Clear" };
function setLook(look) {
  S.look = LOOKS.includes(look) ? look : "liquid";
  savePrefs();
  render();
  updateTone();
  announce(LOOK_LABEL[S.look] || "Minimal glass");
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

/** The top of whatever Sutradhar shows at the bottom of the screen (pill, notice, back chip, hint). */
function dockTop() {
  let t = window.innerHeight;
  for (const el of [bar, toastEl, backChip, hintEl]) {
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

function stopFollowing() {
  if (S.phase !== "reading" || !S.playing) return;
  if (S.follow) { S.follow = false; S.offFollow = true; render(); }
}
function userScrolled() {
  if (S.phase !== "reading" || !S.playing || Date.now() - lastScrollAt < 700) return;
  stopFollowing();
}

// ===================================================================== audio (one Speaker owns all vocal output)
const Speaker = (() => {
  const el = new Audio();
  el.preload = "auto";
  let seq = 0;                 // monotonic generation; bumped on every stop/pause/claim so stale async results drop
  let kind = "";               // "" | "block" | "confirm" | "summary" | "say" | "calm" | "cue"
  let cleanup = null;          // tears down pending listeners/timers for the active utterance

  function stop() {
    seq++;
    kind = "";
    if (cleanup) { const fn = cleanup; cleanup = null; fn(); }
    if (typeof AudioClock !== "undefined") AudioClock.stopActiveCues();
    if (typeof Ambience !== "undefined") Ambience.setDuck(false);
    try { el.pause(); } catch (_) { /* already stopped */ }
    el.removeAttribute("src");
    el.dataset.kind = "";
    el.dataset.idx = "";
    if ("speechSynthesis" in window) { try { speechSynthesis.cancel(); } catch (_) { /* unavailable */ } }
    updateThread();
    return seq;
  }

  function claim(nextKind) {
    const id = stop();
    kind = nextKind || "";
    return id;
  }

  function isCurrent(id) { return id === seq; }

  function playUrl(id, url, opts = {}) {
    if (!isCurrent(id)) return Promise.resolve({ ok: false, stale: true });
    if ("speechSynthesis" in window) { try { speechSynthesis.cancel(); } catch (_) { /* unavailable */ } }
    el.dataset.kind = opts.kind || kind || "";
    el.dataset.idx = opts.idx != null ? String(opts.idx) : "";
    el.volume = opts.volume != null ? Math.min(1, Math.max(0, opts.volume)) : 1;
    el.preservesPitch = true;
    el.mozPreservesPitch = true;
    el.webkitPreservesPitch = true;
    el.src = url;
    el.playbackRate = opts.rate || 1;
    return el.play().then(() => {
      if (!isCurrent(id)) return { ok: false, stale: true };
      if (!opts.waitEnd) return { ok: true, stale: false };
      return new Promise((resolve) => {
        let settled = false;
        const finish = (ok) => {
          if (settled) return;
          settled = true;
          el.removeEventListener("ended", onEnd);
          el.removeEventListener("error", onErr);
          if (cleanup === cancel) cleanup = null;
          if (isCurrent(id)) kind = "";
          resolve({ ok, stale: !isCurrent(id) });
        };
        const onEnd = () => finish(true);
        const onErr = () => finish(false);
        const cancel = () => finish(false);
        cleanup = cancel;
        el.addEventListener("ended", onEnd, { once: true });
        el.addEventListener("error", onErr, { once: true });
      });
    });
  }

  function speakBrowser(id, text, lang, opts = {}) {
    return new Promise((resolve) => {
      if (!isCurrent(id) || !hasBrowserVoice()) { resolve(false); return; }
      try { el.pause(); } catch (_) { /* already paused */ }
      el.removeAttribute("src");
      el.dataset.kind = "";
      try { speechSynthesis.cancel(); } catch (_) { /* unavailable */ }
      const u = new SpeechSynthesisUtterance(text);
      const v = pickVoice(lang);
      if (v) u.voice = v;
      u.lang = (v && v.lang) || BCP[lang] || "";
      u.rate = opts.rate || currentRate();
      u.volume = opts.volume != null ? Math.min(1, Math.max(0, opts.volume)) : 1;
      const started = Date.now();
      let ticker = null;
      let settled = false;
      const onChar = opts.onChar;
      if (onChar) {
        u.onboundary = (ev) => { if (isCurrent(id) && typeof ev.charIndex === "number") onChar(ev.charIndex, true); };
        ticker = setInterval(() => {
          if (!isCurrent(id)) { clearInterval(ticker); return; }
          onChar(Math.round(((Date.now() - started) / 1000) * 14 * u.rate), false);
        }, 250);
      }
      const done = (ok) => {
        if (settled) return;
        settled = true;
        clearInterval(ticker);
        if (cleanup === cancel) cleanup = null;
        if (isCurrent(id)) kind = "";
        if (typeof Ambience !== "undefined") Ambience.setDuck(false);
        updateThread();
        resolve(ok);
      };
      const cancel = () => done(null);
      cleanup = cancel;
      u.onend = () => done(true);
      u.onerror = (ev) => done(ev.error === "interrupted" || ev.error === "canceled" ? null : false);
      if (typeof Ambience !== "undefined") Ambience.setDuck(true);
      speechSynthesis.speak(u);
      updateThread();
    });
  }

  function pause() {
    seq++;
    if (cleanup) { const fn = cleanup; cleanup = null; fn(); }
    try { el.pause(); } catch (_) { /* already paused */ }
    if (hasBrowserVoice()) { try { speechSynthesis.cancel(); } catch (_) { /* unavailable */ } }
    updateThread();
  }

  function resumeAudio(rate) {
    if (!el.getAttribute("src")) return null;
    if (hasBrowserVoice()) { try { speechSynthesis.cancel(); } catch (_) { /* unavailable */ } }
    el.preservesPitch = true;
    el.playbackRate = rate;
    return el.play();
  }

  function isSpeaking() {
    return (!el.paused && !!el.getAttribute("src")) || (hasBrowserVoice() && speechSynthesis.speaking);
  }

  function isSpeakingLine() {
    return isSpeaking() && kind !== "cue" && kind !== "";
  }

  return { el, get seq() { return seq; }, stop, claim, isCurrent, playUrl, speakBrowser, pause, resumeAudio, isSpeaking, isSpeakingLine };
})();

const audio = Speaker.el;
let clips = new Map();
let unlocked = false;
let actx = null, analyser = null, levels = null;
function unlockAudio() {
  if (unlocked) return;
  unlocked = true;
  if (typeof AudioClock !== "undefined") AudioClock.ctx();
  if (!audio.getAttribute("src") && !Speaker.isSpeaking()) {
    audio.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
    audio.play().then(() => { if (audio.src.startsWith("data:")) { audio.pause(); audio.removeAttribute("src"); } }, () => {});
  }
  // Real voice levels drive the thread on desktop. On phones the audio stays a plain media element,
  // so it keeps playing with the screen locked.
  if (COARSE() || !MOTION_OK() || actx) return;
  // Made after the next paint, so the tap answers at once (creating an audio context can take ~100 ms on some machines).
  // The page already has the user's tap (sticky activation), so the context may still start; if not, the thread keeps
  // its plain animation.
  requestAnimationFrame(() => setTimeout(makeAnalyser, 0));
}
function makeAnalyser() {
  if (actx) return;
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
function stopSound() { Speaker.stop(); }
function dropClips() {
  for (const p of clips.values()) p.then((c) => URL.revokeObjectURL(c.url), () => {});
  clips = new Map();
}
function clip(i) {
  const key = `${S.gen}:${i}`;
  if (!clips.has(key)) {
    const p = apiAudio(S.plan.blocks[i].speak, S.plan.lang);
    p.catch(() => { if (clips.get(key) === p) clips.delete(key); });  // failed clip is not sticky; next try retries server
    clips.set(key, p);
  }
  return clips.get(key);
}
function prefetch(from) {
  if (!S.plan || privatePage() || S.privateReading) return;
  for (let j = from; j < Math.min(S.plan.blocks.length, from + PREFETCH); j++) clip(j);
}
function voiceLabel(model, cache) {
  if (!model) return "";
  if (model.startsWith("chirp")) return "Google Chirp voice";
  if (cache === "hit" || model === "gemini") return "Stored Gemini voice";
  return "Gemini voice";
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

const PRESETS = ["off", "night", "news"];
const PRESET_LABEL = { off: "Off", night: "Night", news: "News" };
const DATE_FRAG = /^(?:(?:\d{1,2}\s+)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2},?\s*\d{0,4}|\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{4}|(?:published|updated|posted|modified)\b.*|\d+\s*(?:min|minute)s?\s+read|(?:staff\s+reporter|special\s+correspondent|bureau|desk|agencies)|[०-९\d]{1,2}\s+(?:जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर|जानेवारी|फेब्रुवारी|एप्रिल|मे|जुलै|ऑगस्ट|सप्टेंबर|ऑक्टोबर|नोव्हेंबर|डिसेंबर)\s+[०-९\d]{4})$/i;
const DATELINE_PREFIX = /^[A-Z][A-Z\s,]{2,28}(?:,\s*[A-Za-z]{3,9}\s+\d{1,2})?\s*(?:—|–|-|:)\s+/;

function cleanNewsText(text) {
  let t = norm(text || "");
  if (!t) return "";
  t = t.replace(DATELINE_PREFIX, "");
  if (t.length <= 140 && /[·•|,—]/.test(t)) {
    const frags = t.split(/\s*(?:·|•|\||—|,)\s*/).filter(Boolean);
    const kept = frags.filter((f) => !DATE_FRAG.test(f.trim().replace(/[.:;]+$/, "")));
    if (kept.length !== frags.length) t = kept.join(", ");
  } else if (DATE_FRAG.test(t.replace(/[.:;]+$/, ""))) {
    return "";
  }
  return t.trim();
}

function buildNewsPlan(basePlan) {
  if (!basePlan || !basePlan.blocks || !basePlan.blocks.length) return basePlan;
  const headlines = [];
  const headlineSeen = new Set();
  const bodyBlocks = [];
  for (const b of basePlan.blocks) {
    const parts = [];
    for (const p of b.parts || []) {
      if (p.tag === "h") {
        const ht = norm(p.text);
        if (ht && !headlineSeen.has(ht)) { headlineSeen.add(ht); headlines.push({ tag: "h", text: ht, anchor: p.anchor || "" }); }
        parts.push(p);
      } else {
        const cleaned = cleanNewsText(p.text);
        if (cleaned) parts.push({ ...p, text: cleaned });
      }
    }
    if (parts.length) {
      const speak = parts.map((p) => p.text).join("\n\n");
      bodyBlocks.push({ parts, speak });
    }
  }
  const blocks = [];
  if (headlines.length >= 2) {
    const headSpeak = headlines.map((x) => (/[.!?।:]$/.test(x.text) ? x.text : `${x.text}.`)).join("\n\n");
    blocks.push({ parts: headlines, speak: headSpeak });
  }
  blocks.push(...bodyBlocks);
  return buildPlan({ ...basePlan.result, blocks });
}

function applyPresetToPlan() {
  if (!S.rawPlan) return;
  const nextPlan = S.preset === "news" ? buildNewsPlan(S.rawPlan) : S.rawPlan;
  if (nextPlan !== S.plan) {
    S.plan = nextPlan;
    S.idx = Math.min(S.idx, Math.max(0, S.plan.blocks.length - 1));
    dropClips();
  }
}

function readingVolume() { return S.preset === "night" ? 0.72 : 1; }
function syncWarmMark() {
  if (S.preset === "night" && S.phase !== "rest") document.documentElement.setAttribute("data-sutradhar-warm", "");
  else document.documentElement.removeAttribute("data-sutradhar-warm");
}
function setPreset(next) {
  S.preset = PRESETS.includes(next) ? next : "off";
  savePrefs();
  if (S.preset === "night" && S.plan) { ensurePageStyles(); dimClutter(); }
  syncWarmMark();
  applyPresetToPlan();
  if (S.phase === "reading" && S.playing) {
    audio.volume = readingVolume();
    audio.playbackRate = currentRate("reading");
    if (S.preset === "news" || S.preset === "off") playBlock(0);
  }
  announce(`Preset: ${PRESET_LABEL[S.preset]}`);
  render();
}

function activeSpeedMode() { return S.phase === "cook" && S.cook ? S.cook.kind : "reading"; }
function activeSpeedIdx(mode) {
  const m = mode || activeSpeedMode();
  if (m === "reading") {
    if (S.preset === "night") return 1;                      // Night preset: 0.9x without overwriting user's saved speed
    return Number.isInteger(S.speed) && S.speed >= 0 && S.speed < SPEEDS.length ? S.speed : 2;
  }
  const v = S.guideSpeeds && S.guideSpeeds[m];
  return Number.isInteger(v) && v >= 0 && v < SPEEDS.length ? v : (DEFAULT_GUIDE_SPEEDS[m] ?? 2);
}
function currentRate(mode) { return SPEEDS[activeSpeedIdx(mode)] || 1; }
function speedLabel(mode) { const r = currentRate(mode); return SPEED_WORDS[r] || `${r}x`; }
function stepSpeed(dir, mode) {
  const m = mode || activeSpeedMode();
  const next = Math.min(SPEEDS.length - 1, Math.max(0, activeSpeedIdx(m) + dir));
  if (m === "reading") S.speed = next;
  else S.guideSpeeds[m] = next;
  const rate = SPEEDS[next];
  audio.preservesPitch = true;
  audio.mozPreservesPitch = true;
  audio.webkitPreservesPitch = true;
  if (audio.getAttribute("src")) audio.playbackRate = rate;
  if (m === "reading" && S.voice === "browser" && S.playing) playBlock(S.idx);
  savePrefs();
  announce(SPEED_WORDS[rate] || `${rate}x`);
  render();
}

/** Speak one piece with the browser's own voice, through the single Speaker. Resolves true when finished. */
function browserSpeak(text, lang, onChar, spId) {
  const id = spId != null ? spId : Speaker.claim("browser");
  return Speaker.speakBrowser(id, text, lang, { onChar, rate: currentRate("reading"), volume: readingVolume() });
}

// ===================================================================== reading
async function playBlock(i) {
  const g = S.gen;
  const sp = Speaker.claim("block");
  S.idx = i; S.sent = 0; S.ended = false;
  render();
  markSentence(true);
  updateMedia();
  // Decide per part: only private pages stay on the device voice; otherwise always try the better server voice first.
  if (privatePage() || S.privateReading) { S.voice = "browser"; S.voiceLabel = "Browser voice"; render(); readBrowser(i, g, sp); return; }
  try {
    const c = await clip(i);
    if (g !== S.gen || !Speaker.isCurrent(sp) || S.idx !== i || !S.playing) return;
    S.voice = "ai";
    S.voiceLabel = voiceLabel(c.model, c.cache) || "Gemini voice";
    render();
    const res = await Speaker.playUrl(sp, c.url, { kind: "block", idx: i, rate: currentRate("reading"), volume: readingVolume() });
    if (res.stale || g !== S.gen || !Speaker.isCurrent(sp)) return;
    prefetch(i + 1);
    render();
  } catch (e) {
    if (g !== S.gen || !Speaker.isCurrent(sp) || S.idx !== i) return;
    if (e.name === "NotAllowedError") { S.playing = false; notify("info", "Tap play to start listening."); return; }
    if (e.name === "AbortError") return;
    toBrowserVoice(e);
    if (S.voice === "browser") readBrowser(i, g, sp);
  }
}

function toBrowserVoice(e) {
  if (!hasBrowserVoice()) {
    S.playing = false;
    showProblem("I can't speak in this browser", "The storyteller voice isn't answering and this browser has no built-in voice. Try Chrome, or come back in a minute.", [{ label: "OK", fn: closeProblem }]);
    return;
  }
  S.voice = "browser";
  S.voiceLabel = "Browser voice";
  if (!S.toldFallback) {
    S.toldFallback = true;
    notify("info", `${e && e.code === "DAILY_CAP" ? e.message + " " : "The storyteller voice isn't answering, so "}I'm reading with your browser's voice for now.`);
  }
  render();
}

async function readBrowser(i, g, sp) {
  const b = S.plan.blocks[i];
  const ok = await browserSpeak(b.speak, S.plan.lang, (ch) => {
    if (g !== S.gen || !Speaker.isCurrent(sp) || S.idx !== i) return;
    let k = 0;
    while (k + 1 < b.sents.length && b.sents[k + 1].start <= ch) k++;
    if (k !== S.sent) { S.sent = k; markSentence(false); renderCaption(); }
  }, sp);
  if (g !== S.gen || !Speaker.isCurrent(sp) || S.idx !== i || !S.playing) return;
  if (ok === false) { S.playing = false; notify("error", "The browser voice stopped unexpectedly. Tap play to try again."); return; }
  if (ok) advance();
}

function onTime() {
  if (audio.dataset.kind !== "block" || !S.plan || !audio.duration || !isFinite(audio.duration)) return;
  const b = S.plan.blocks[S.idx];
  if (!b) return;
  const lead = 0.15 * currentRate("reading");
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
  Ambience.stop();
  AudioClock.ensureBed(false);
  clearMarks();
  announce(W().finished);
  if (S.stopAt == null && !S.focus && S.plan.next && S.auto && MODE !== "reader") { turnPage(); return; }
  render();
}

let moreHintTimer = null;
function showMoreHintOnce() {
  if (S.seenMoreHint) return;
  S.seenMoreHint = true;
  S.moreHint = true;
  savePrefs();
  clearTimeout(moreHintTimer);
  moreHintTimer = setTimeout(() => { if (S.moreHint) { S.moreHint = false; render(); } }, 6500);
}
function clearMoreHint() {
  if (!S.moreHint) return;
  S.moreHint = false;
  clearTimeout(moreHintTimer);
}
function startReading(i, stopAt) {
  S.stopAt = stopAt == null ? null : stopAt;
  S.phase = "reading"; S.panel = null; S.playing = true; S.ended = false; S.follow = true; S.offFollow = false;
  showMoreHintOnce();
  stopSound();
  if (S.keepLocked) AudioClock.ensureBed(true);
  syncModeAmbience("reading", true);
  playBlock(i);
}
function play() {
  if (!S.plan || S.phase !== "reading") return;
  S.playing = true;
  if (S.keepLocked) AudioClock.ensureBed(true);
  syncModeAmbience("reading", true);
  if (S.ended) { playBlock(S.ended && S.idx + 1 >= S.plan.blocks.length ? 0 : S.idx); return; }
  if (S.voice === "ai" && audio.dataset.kind === "block" && audio.dataset.idx === String(S.idx) && audio.getAttribute("src")) {
    const p = Speaker.resumeAudio(currentRate("reading"));
    if (p) p.catch(() => playBlock(S.idx));
    render(); updateMedia();
  } else playBlock(S.idx);
}
function pause() {
  S.playing = false;
  Speaker.pause();
  Ambience.stop();
  AudioClock.ensureBed(false);
  announce("Paused");
  render(); updateMedia();
}
function jump(i) {
  if (!S.plan || i < 0 || i >= S.plan.blocks.length) return;
  S.phase = "reading"; S.playing = true; S.follow = true; S.offFollow = false;
  stopSound();
  playBlock(i);
}

// ===================================================================== private pages: the selection, the device's voice, nothing sent
function readLocally(g) {
  const text = (HOST.selection ? HOST.selection() : String(getSelection() || "")).trim();
  if (g !== S.gen) return;
  if (text.length < 2) {
    S.phase = "rest"; render();
    notify("info", "This is a private page, so I read only what you select, with this device's own voice. Nothing leaves your device. Select some text, then tap me.");
    return;
  }
  if (!hasBrowserVoice()) {
    S.phase = "rest";
    showProblem("No voice on this device", "This browser has no voice of its own, and private pages are never sent to our server. Try Chrome or Edge.", [{ label: "OK", fn: closeProblem }]);
    return;
  }
  const lang = /[\u0900-\u097F]/.test(text) ? (/ळ|आहे|नाही|आणि/.test(text) ? "mr" : "hi") : "en";
  const paras = text.split(/\n+/).map((t) => t.trim()).filter(Boolean).slice(0, 300);
  const result = { language: lang, blocks: paras.map((t) => ({ speak: t, parts: [{ text: t, anchor: "" }] })), next: null, cook: null,
                   sections: [], confirm_line: "", minutes: Math.max(1, Math.round(text.split(/\s+/).length / 150)), topic: "Selected text" };
  S.plan = buildPlan(result); S.full = null; S.req = null; S.idx = 0; S.sent = -1;
  S.privateReading = true; S.voice = "browser"; S.voiceLabel = "Browser voice";
  notify("info", "Private page: reading only your selection, with this device's voice. Nothing is sent.");
  startReading(0);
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
  S.phase = "understanding"; S.panel = null; S.hint = false; S.toast = null; S.voice = "ai"; S.voiceLabel = "";
  S.privateReading = false; S.toldFallback = false;
  render();
  announce(W().understanding);
  if (privatePage()) { readLocally(g); return; }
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
  S.plan = plan; S.rawPlan = plan; S.req = req; S.idx = 0; S.sent = -1;
  applyPresetToPlan();
  syncWarmMark();
  await loadPageBookmark();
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

/** Speak a short line (the question, a summary, a cook step). Owned by Speaker; decides per line and falls back to browser voice. */
async function speakLine(text, lang, kind, volume) {
  const g = S.gen;
  const sp = Speaker.claim(kind || "say");
  noteSaid(text);
  try {
    if (privatePage() || S.privateReading) throw new ApiError("BROWSER", "browser voice");
    const c = await apiAudio(text, lang);
    if (g !== S.gen || !Speaker.isCurrent(sp)) { URL.revokeObjectURL(c.url); return false; }
    S.voice = "ai";
    S.voiceLabel = voiceLabel(c.model, c.cache) || "Gemini voice";
    const mode = (kind === "say" || kind === "calm") && S.cook ? S.cook.kind : "reading";
    const rate = kind === "confirm" ? 1 : currentRate(mode);
    const res = await Speaker.playUrl(sp, c.url, { kind: kind || "say", rate, volume: volume != null ? volume : 1, waitEnd: true });
    URL.revokeObjectURL(c.url);
    return !!(res && res.ok && !res.stale);
  } catch (e) {
    if (g !== S.gen || !Speaker.isCurrent(sp)) return false;
    if (e.name === "NotAllowedError" || e.name === "AbortError") return false;  // the words are on screen
    if (e.code !== "BROWSER" && hasBrowserVoice()) {
      S.voice = "browser";
      S.voiceLabel = "Browser voice";
      if (!S.toldFallback) {
        S.toldFallback = true;
        notify("info", "The storyteller voice isn't answering, so I'm using your browser's voice for now.");
      }
    }
    if (!Speaker.isCurrent(sp)) return false;
    const mode = (kind === "say" || kind === "calm") && S.cook ? S.cook.kind : "reading";
    return !!(await Speaker.speakBrowser(sp, text, lang, { rate: kind === "confirm" ? 1 : currentRate(mode), volume: volume != null ? volume : 1 }));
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
  clearMoreHint();
  clearTimeout(summarySpeakTimer);
  stopSound(); AudioClock.cancelAll(); AudioClock.ensureBed(false); SleepSound.stop(); dropClips(); clearMarks(); undim(); stopListening(); stopCookTimer(); keepAwake(false);
  S.phase = "rest"; S.panel = null; S.plan = null; S.rawPlan = null; S.full = null; S.focus = null; S.cook = null; S.playing = false;
  syncWarmMark();
  S.ended = false; S.toast = null; S.summary = null; S.offFollow = false;
  render();
  updateMedia();
  orbBtn.focus({ preventScroll: true });
}

/** Find a previous-page link on the page itself (<link rel="prev"> or pagination Prev link). */
function prevPageUrl() {
  const rel = document.querySelector('link[rel="prev"][href]');
  if (rel) {
    try { const u = new URL(rel.getAttribute("href"), location.href); if (u.href !== location.href) return u.href; } catch (_) { /* invalid */ }
  }
  const cand = document.querySelectorAll('.pagination a[href], .pager a[href], nav a[href][rel="prev"]');
  for (const a of cand) {
    const txt = norm(a.textContent || "");
    if (!/^(?:‹|«|←)?\s*(?:prev(?:ious)?(?:\s+(?:page|part|chapter))?|पिछला(?:\s+(?:पृष्ठ|पेज|भाग))?|मागील(?:\s+(?:पान|भाग))?)\s*$/i.test(txt)) continue;
    const raw = a.getAttribute("href") || "";
    if (!raw || raw === "#") continue;
    try {
      const u = new URL(raw, location.href);
      if (u.href !== location.href && /^https?:$/.test(u.protocol)) return u.href;
    } catch (_) { /* invalid */ }
  }
  return "";
}
function goPrevPage() {
  const url = prevPageUrl();
  if (!url) return;
  stopSound();
  S.phase = "turning"; S.panel = null;
  render();
  session.set(KEY_CONTINUE, { at: Date.now() });
  setTimeout(() => {
    if (S.phase !== "turning") return;
    if (HOST && HOST.next) { HOST.next(url); return; }
    location.assign(url);
  }, 400);
}

// ===================================================================== bookmarks (saved on this device only)
const bookmarkKey = () => `${location.origin}${location.pathname}`;
async function loadPageBookmark() {
  const all = (await store.get(KEY_BOOKMARKS)) || {};
  const b = all[bookmarkKey()];
  S.bookmark = b && Number.isInteger(b.idx) && b.idx >= 0 ? b : null;
  return S.bookmark;
}
async function saveBookmark() {
  if (!S.plan) return;
  const all = (await store.get(KEY_BOOKMARKS)) || {};
  const entry = {
    idx: S.idx,
    total: S.plan.blocks.length,
    topic: S.plan.result.topic || S.plan.result.title || "",
    at: Date.now(),
  };
  all[bookmarkKey()] = entry;
  S.bookmark = entry;
  const keys = Object.keys(all);
  if (keys.length > 100) {
    keys.sort((a, b) => (all[a].at || 0) - (all[b].at || 0));
    delete all[keys[0]];
  }
  await store.set(KEY_BOOKMARKS, all);
  notify("ok", `Bookmarked part ${S.idx + 1} of ${S.plan.blocks.length} on this device.`);
  render();
}
async function clearBookmark() {
  const all = (await store.get(KEY_BOOKMARKS)) || {};
  delete all[bookmarkKey()];
  S.bookmark = null;
  await store.set(KEY_BOOKMARKS, all);
  notify("info", "Bookmark cleared for this page.");
  render();
}

// ===================================================================== turning pages
function turnPage() {
  const n = S.plan && S.plan.next;
  if (!n) return;
  stopSound();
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
function firstBodySentence(block) {
  if (!block) return "";
  for (const s of block.sents || []) {
    const p = block.parts && block.parts[s.part];
    if (p && p.tag === "h") continue;
    const t = norm(s.text);
    if (t.length >= 16) return t;
  }
  return "";
}
function quickSummary(plan) {
  if (!plan || !plan.blocks || !plan.blocks.length) return "";
  const out = [], seen = new Set();
  const push = (t) => { if (t && !seen.has(t)) { seen.add(t); out.push(t); } };
  if (plan.sections && plan.sections.length >= 2) {
    if (plan.sections[0].block > 0) push(firstBodySentence(plan.blocks[0]));
    for (const sec of plan.sections.slice(0, 6)) {
      const bi = sec.block;
      push(firstBodySentence(plan.blocks[bi]) || firstBodySentence(plan.blocks[bi + 1]));
    }
  } else {
    for (const b of plan.blocks.slice(0, 5)) push(firstBodySentence(b));
  }
  if (!out.length) {
    for (const b of plan.blocks.slice(0, 3)) push(norm(b.speak || "").slice(0, 200));
  }
  return out.join(" ").slice(0, 650);
}

let summarySpeakTimer = null;
async function showSummary() {
  const g = S.gen;
  stopSound();
  clearTimeout(summarySpeakTimer);
  const quick = quickSummary(S.plan) || (S.plan && S.plan.result && S.plan.result.summary) || (S.plan && S.plan.confirm) || "";
  const canAskAi = !privatePage() && !S.privateReading && !!S.req;
  S.phase = "asking"; S.panel = "summary"; S.panelKey = ""; S.summaryBusy = false;
  S.summary = {
    summary: quick,
    language: (S.plan && S.plan.lang) || "en",
    heading: "Quick summary (no AI)",
    label: "Quick summary (no AI) — first sentences from the page, in its own words.",
    ai: false,
    upgrading: canAskAi,
  };
  render();
  focusFirst();
  if (!canAskAi) {
    if (quick) speakLine(quick, S.summary.language, "summary");
    return;
  }
  let spokenQuick = false;
  summarySpeakTimer = setTimeout(() => {
    if (g !== S.gen || S.panel !== "summary" || !S.summary || S.summary.ai) return;
    spokenQuick = true;
    if (S.summary.summary) speakLine(S.summary.summary, S.summary.language, "summary");
  }, 300);
  try {
    const res = await api("/api/summary", { page: S.req }, MAP_TIMEOUT_MS);
    if (g !== S.gen || S.panel !== "summary") return;
    clearTimeout(summarySpeakTimer);
    S.summary = {
      summary: res.summary,
      language: res.language || (S.plan && S.plan.lang) || "en",
      heading: "Gemini's summary",
      label: "Gemini's summary — generated by Gemini, not the page's own words.",
      ai: true,
      upgrading: false,
    };
    S.panelKey = "";
    render();
    speakLine(S.summary.summary, S.summary.language, "summary");
  } catch (_) {
    if (g !== S.gen || S.panel !== "summary" || !S.summary) return;
    clearTimeout(summarySpeakTimer);
    S.summary = {
      ...S.summary,
      upgrading: false,
      label: "Quick summary (no AI) — first sentences from the page, in its own words. Gemini isn't answering right now.",
    };
    S.panelKey = "";
    render();
    if (!spokenQuick && S.summary.summary) speakLine(S.summary.summary, S.summary.language, "summary");
  }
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

// ===================================================================== guided mode (cook-along grown up)
// One sequencer runs every kind of guidance the engine finds: a recipe (cook), a workout, a breathing
// practice, a meditation, a sleep wind-down, or plain steps. The page's own words are spoken; timing
// comes from the page (reps, tempo, rest, breath counts, pauses). Where the page gives none, the
// defaults are shown as defaults and the person can change them; their choices are remembered.
// Internally the state keeps its first name, S.cook, and the phase "cook".
const K_TEXT = {
  en: { need: "Here's what you'll need:", up: (t, c) => `${t} ${t.startsWith("1 ") ? "is" : "are"} up.${c ? ` Check: ${c}.` : ""}`,
        started: (t) => `I've started a ${t} timer.`, last: "That was the last step.", startAsk: (t) => `This step takes ${t}. Say “start”, or tap Start timer, when it’s on the heat.`, startBtn: (t) => `Start ${t} timer`, recap: (n, k) => `That’s the whole recipe: ${n} steps${k ? `, ${k} timer${k > 1 ? "s" : ""}` : ""}. Enjoy your meal.`, left: (t) => `${t} left.`, none: "No timer is running.",
        added: "Added one more minute.", min: (n) => `${n} minute${n === 1 ? "" : "s"}`, sec: (n) => `${n} second${n === 1 ? "" : "s"}`,
        ready: "Done? Say next when ready.", confirmIng: "Have you got everything? Say yes or tell me what's missing.", noGuess: "The recipe doesn't say; I'd rather not guess.", timerPaused: "Timer paused.", timerResumed: "Timer resumed.", waiting: "Waiting. Say “next” or “repeat” when you're ready.", more: "Say “one more minute” to add time, or “next” to go on.",
        getReady: "Get ready.", readyGo: "Ready… and go.", timeUpWord: "Time.", halfway: "Halfway.", down: "Down", upW: "Up", hold: "Hold", rest: (n) => `Rest ${n} seconds.`, set: (i, n) => `Set ${i} of ${n}.`,
        lastOne: "Last one.", wellDone: (s) => `Well done. ${s > 1 ? `That's all ${s} sets.` : "That's the set."}`, in: "Breathe in", out: "Breathe out",
        rounds: (n) => `That's ${n} rounds. Let your breathing return to normal.`, betweenRounds: "Good. Once more.", sides: "Switch sides.", calmEnd: "That's the end. Take your time before you get up.",
        sleepEnd: "Rest now. Sleep well.", slower: "Slower.", faster: "Faster.", quiet: "Quiet", repOf: (n, m) => `Rep ${n} of ${m}`,
        setOf: (i, n) => `Set ${i} of ${n}`, round: (i, n) => `Round ${i} of ${n}`, restLabel: "Rest", nextRep: "Next rep",
        ui: { wait: "Wait", go: "Continue", back: "Back", next: "Next", repeat: "Repeat", plus1: "+1 minute", timeLeft: "Time left",
          skipRest: "Skip rest", skip: "Skip", gap: "Gap between reps", remembered: "Remembered for this exercise.",
          sayEvery: "Count aloud", sayingEvery: "Count aloud: On", sleep: (m) => m ? `Sleep timer: ${m} min` : "Sleep timer: off",
          quietGap: "Quiet between steps", aDefault: "A default; remembered.", waiting: "Waiting",
          tempo: (d, h, u, def) => `Tempo ${d}–${h}–${u} s (down–hold–up)${def ? ", a default: the page gives none" : ", from the page"}.`,
          breath: (b, def) => `${b} s (in–hold–out)${def ? "; 4 rounds is a default" : ""}.`,
          listening: "Listening", voiceOff: "Voice off", turnOn: "Turn voice on", turnOff: "Turn voice off", needChrome: "This browser can't hear voice commands (Chrome and Edge can). Type your question in the box instead.",
          speaking: "Speaking…", say: "Say", timesUp: "Time's up", thenCheck: (c) => `Then check: ${c}`, running: "Timer running", leave: "Leave the guide",
          minimise: "Minimise", openGuide: "Open guide", saveRoutine: "Save this routine", savedRoutine: "Saved on this device",
          suggestedWorkout: "Suggested: 3 sets of 10, 30 s rest", suggestedHoldCue: "Suggested cue: breathe steadily and keep your posture relaxed.",
          nextUp: (s) => `Next: ${s}`, less: "Less", more: "More", paused: "Paused",
          askPlaceholder: "Ask recipe or set a timer…", askBtn: "Ask", pauseTimer: "Pause", resumeTimer: "Resume", removeTimer: "Remove timer",
          cmds: { workout: "next · wait · go · slower · faster · repeat · back · time left", calm: "wait · go · slower · faster · next · back",
                  other: "next · repeat · how much … · what's next · set a timer for … · pause the timer" } } },
  hi: { need: "आपको यह चाहिए:", up: (t, c) => `${t} पूरे हुए।${c ? ` देखिए: ${c}।` : ""}`, started: (t) => `मैंने ${t} का समय लगाया है।`,
        last: "यह आख़िरी चरण था।", startAsk: (t) => `इस चरण में ${t} लगते हैं। चूल्हे पर रखते ही “शुरू” कहिए या टाइमर शुरू करें दबाइए।`, startBtn: (t) => `${t} का टाइमर शुरू करें`, recap: (n, k) => `पूरी विधि हो गई: ${n} चरण${k ? `, ${k} टाइमर` : ""}। खाने का आनंद लीजिए।`, left: (t) => `${t} बाकी हैं।`, none: "कोई समयमापी नहीं चल रही।", added: "एक मिनट और जोड़ दिया।",
        min: (n) => `${n} मिनट`, sec: (n) => `${n} सेकंड`, ready: "हो गया? तैयार हों तो “आगे” कहिए।", confirmIng: "क्या आपके पास सब कुछ है? हाँ कहिए या बताइए क्या कम है।", noGuess: "व्यंजन विधि में यह नहीं लिखा है; मैं अंदाज़ा नहीं लगाना चाहूँगा।", timerPaused: "समय रुका है।", timerResumed: "समय फिर चालू।", waiting: "रुका हूँ। “आगे” या “फिर से” कहिए।", more: "“एक मिनट और” या “आगे” कहिए।",
        getReady: "तैयार हो जाइए।", readyGo: "तैयार… और शुरू।", timeUpWord: "समय पूरा।", halfway: "आधा हो गया।", down: "नीचे", upW: "ऊपर", hold: "रुकिए", rest: (n) => `${n} सेकंड आराम।`, set: (i, n) => `सेट ${i}, कुल ${n}।`,
        lastOne: "आख़िरी बार।", wellDone: (s) => `बहुत बढ़िया। ${s > 1 ? `सारे ${s} सेट पूरे हुए।` : "सेट पूरा हुआ।"}`, in: "साँस अंदर", out: "साँस बाहर",
        rounds: (n) => `${n} चक्र पूरे हुए। अब साँस सामान्य होने दीजिए।`, betweenRounds: "बहुत अच्छा। एक बार और।", sides: "अब दूसरी तरफ़।", calmEnd: "अभ्यास पूरा हुआ। आराम से उठिए।",
        sleepEnd: "अब आराम कीजिए। शुभ रात्रि।", slower: "धीरे।", faster: "तेज़।", quiet: "शांत", repOf: (n, m) => `${n} / ${m}`,
        setOf: (i, n) => `सेट ${i} / ${n}`, round: (i, n) => `चक्र ${i} / ${n}`, restLabel: "आराम", nextRep: "अगली बार",
        ui: { wait: "रोकें", go: "जारी रखें", back: "पीछे", next: "आगे", repeat: "फिर से", plus1: "+1 मिनट", timeLeft: "कितना समय बाकी",
          skipRest: "आराम छोड़ें", skip: "छोड़ें", gap: "हर बार के बीच का अंतर", remembered: "इस व्यायाम के लिए याद रहेगा।",
          sayEvery: "गिनती बोलें", sayingEvery: "गिनती बोलें: चालू", sleep: (m) => m ? `नींद का समय: ${m} मिनट` : "नींद का समय: बंद",
          quietGap: "चरणों के बीच शांति", aDefault: "सुझाया मान; याद रहेगा।", waiting: "रुका है",
          tempo: (d, h, u, def) => `गति ${d}–${h}–${u} सेकंड (नीचे–रुकें–ऊपर)${def ? ", सुझाया मान: पन्ने पर नहीं दी गई" : ", पन्ने से"}।`,
          breath: (b, def) => `${b} सेकंड (अंदर–रोकें–बाहर)${def ? "; 4 चक्र सुझाए गए हैं" : ""}।`,
          listening: "सुन रहा हूँ", voiceOff: "आवाज़ बंद", turnOn: "आवाज़ चालू करें", turnOff: "आवाज़ बंद करें", needChrome: "यह ब्राउज़र आवाज़ नहीं सुन सकता (Chrome और Edge सुन सकते हैं)। नीचे के बॉक्स में लिखिए।",
          speaking: "बोल रहा हूँ…", say: "बोलिए", timesUp: "समय पूरा", thenCheck: (c) => `फिर देखिए: ${c}`, running: "समय चल रहा है", leave: "मार्गदर्शक बंद करें",
          minimise: "छोटा करें", openGuide: "मार्गदर्शक खोलें", saveRoutine: "अभ्यास सहेजें", savedRoutine: "इस उपकरण पर सहेजा गया",
          suggestedWorkout: "सुझाव: 3 सेट, हर सेट में 10 बार, 30 सेकंड आराम", suggestedHoldCue: "सुझाव: धीरे-धीरे साँस लें और शरीर सीधा रखें।",
          nextUp: (s) => `आगे: ${s}`, less: "कम", more: "ज़्यादा", paused: "रुका हुआ",
          askPlaceholder: "विधि से पूछें या समय लगाएँ…", askBtn: "पूछें", pauseTimer: "रोकें", resumeTimer: "चालू करें", removeTimer: "समय हटाएँ",
          cmds: { workout: "आगे · रुकिए · चलो · धीरे · तेज़ · फिर से · पीछे · कितना समय", calm: "रुकिए · चलो · धीरे · तेज़ · आगे · पीछे",
                  other: "आगे · रुकिए · फिर से · पीछे · कितना समय · एक मिनट और" } } },
  mr: { need: "तुम्हाला हे लागेल:", up: (t, c) => `${t} पूर्ण झाली.${c ? ` पहा: ${c}.` : ""}`, started: (t) => `मी ${t}ची वेळमोजणी सुरू केली आहे.`,
        last: "ही शेवटची पायरी होती.", startAsk: (t) => `या पायरीला ${t} लागतात. गॅसवर ठेवल्यावर “सुरू” म्हणा किंवा टायमर सुरू करा दाबा.`, startBtn: (t) => `${t} टायमर सुरू करा`, recap: (n, k) => `संपूर्ण पाककृती झाली: ${n} पायऱ्या${k ? `, ${k} टायमर` : ""}. जेवणाचा आनंद घ्या.`, left: (t) => `${t} उरली आहेत.`, none: "कोणतीही वेळमोजणी चालू नाही.", added: "आणखी एक मिनिट वाढवला.",
        min: (n) => `${n} मिनिटे`, sec: (n) => `${n} सेकंद`, ready: "झाले का? तयार झाल्यावर “पुढे” म्हणा.", confirmIng: "तुमच्याकडे सर्व साहित्य आहे का? हो म्हणा किंवा काय कमी आहे ते सांगा.", noGuess: "पाककृतीत हे दिलेले नाही; मी अंदाज लावणार नाही.", timerPaused: "वेळमोजणी थांबवली.", timerResumed: "वेळमोजणी पुन्हा सुरू.", waiting: "थांबलो आहे. “पुढे” किंवा “पुन्हा” म्हणा.", more: "“आणखी एक मिनिट” किंवा “पुढे” म्हणा.",
        getReady: "तयार व्हा.", readyGo: "तयार… आणि सुरू.", timeUpWord: "वेळ पूर्ण.", halfway: "अर्धे झाले.", down: "खाली", upW: "वर", hold: "थांबा", rest: (n) => `${n} सेकंद विश्रांती.`, set: (i, n) => `सेट ${i}, एकूण ${n}.`,
        lastOne: "शेवटचा.", wellDone: (s) => `छान. ${s > 1 ? `सगळे ${s} सेट पूर्ण झाले.` : "सेट पूर्ण झाला."}`, in: "श्वास आत", out: "श्वास बाहेर",
        rounds: (n) => `${n} फेरे पूर्ण झाले. आता श्वास सामान्य होऊ द्या.`, betweenRounds: "छान. पुन्हा एकदा.", sides: "आता दुसरी बाजू.", calmEnd: "सराव पूर्ण झाला. सावकाश उठा.",
        sleepEnd: "आता विश्रांती घ्या. शुभ रात्री.", slower: "हळू.", faster: "जलद.", quiet: "शांत", repOf: (n, m) => `${n} / ${m}`,
        setOf: (i, n) => `सेट ${i} / ${n}`, round: (i, n) => `फेरी ${i} / ${n}`, restLabel: "विश्रांती", nextRep: "पुढची वेळ",
        ui: { wait: "थांबवा", go: "सुरू ठेवा", back: "मागे", next: "पुढे", repeat: "पुन्हा", plus1: "+1 मिनिट", timeLeft: "किती वेळ उरला",
          skipRest: "विश्रांती वगळा", skip: "वगळा", gap: "प्रत्येक वेळेमधील अंतर", remembered: "या व्यायामासाठी लक्षात राहील.",
          sayEvery: "मोजणी बोला", sayingEvery: "मोजणी बोला: सुरू", sleep: (m) => m ? `झोपेची वेळ: ${m} मिनिटे` : "झोपेची वेळ: बंद",
          quietGap: "पायऱ्यांमधील शांतता", aDefault: "सुचवलेले मान; लक्षात राहील.", waiting: "थांबले आहे",
          tempo: (d, h, u, def) => `गती ${d}–${h}–${u} सेकंद (खाली–थांबा–वर)${def ? ", सुचवलेले मान: पानावर दिलेली नाही" : ", पानावरून"}.`,
          breath: (b, def) => `${b} सेकंद (आत–थांबा–बाहेर)${def ? "; 4 फेरे सुचवलेले आहेत" : ""}.`,
          listening: "ऐकतो आहे", voiceOff: "आवाज बंद", turnOn: "आवाज सुरू करा", turnOff: "आवाज बंद करा", needChrome: "हा ब्राउझर आवाज ऐकू शकत नाही (Chrome आणि Edge ऐकू शकतात). खालच्या चौकटीत लिहा.",
          speaking: "बोलतो आहे…", say: "म्हणा", timesUp: "वेळ पूर्ण", thenCheck: (c) => `मग पहा: ${c}`, running: "वेळमोजणी चालू आहे", leave: "मार्गदर्शक बंद करा",
          minimise: "लहान करा", openGuide: "मार्गदर्शक उघडा", saveRoutine: "सराव जतन करा", savedRoutine: "या उपकरणावर जतन केले",
          suggestedWorkout: "सुचवलेले: 3 सेट, प्रत्येकी 10 वेळा, 30 सेकंद विश्रांती", suggestedHoldCue: "सुचवलेले: शांत श्वास घ्या आणि शरीर सरळ ठेवा.",
          nextUp: (s) => `पुढे: ${s}`, less: "कमी", more: "जास्त", paused: "थांबले",
          askPlaceholder: "पाककृतीला विचारा किंवा वेळ लावा…", askBtn: "विचारा", pauseTimer: "थांबवा", resumeTimer: "सुरू करा", removeTimer: "वेळ काढा",
          cmds: { workout: "पुढे · थांबा · सुरू · हळू · जलद · पुन्हा · मागे · किती वेळ", calm: "थांबा · सुरू · हळू · जलद · पुढे · मागे",
                  other: "पुढे · थांबा · पुन्हा · मागे · किती वेळ · आणखी एक मिनिट" } } },
};
const kt = () => K_TEXT[S.plan && K_TEXT[S.plan.lang] ? S.plan.lang : "en"];
function spoken(secs) {
  const m = Math.floor(secs / 60), s = secs % 60, t = kt();
  return [m ? t.min(m) : "", s ? t.sec(s) : ""].filter(Boolean).join(" ") || t.sec(0);
}
const KIND_LABEL = { cook: "Cook with me", workout: "Workout", breathing: "Breathing", meditation: "Meditation", sleep: "Sleep wind-down", steps: "Step by step" };
const CALM = new Set(["breathing", "meditation", "sleep"]);
const KEY_PACE = "sutradhar:v1:pace";
const DEFAULT_QUIET = { meditation: 20, sleep: 25, breathing: 12 };
const sleepMs = (ms) => new Promise((r) => setTimeout(r, ms));

/** Wait ms of un-paused time on the Web Audio clock (keeps time with screen locked). Bounded by time. */
async function holdFor(ms, c, gen, onTick) {
  const ctx = AudioClock.ctx();
  let left = Math.max(0, ms);
  let last = AudioClock.nowSec();
  let wakeupNode = null;
  let wakeupResolve = null;
  const clearWakeup = () => {
    if (wakeupNode) {
      try { wakeupNode.onended = null; wakeupNode.stop(); wakeupNode.disconnect(); } catch (_) { /* stopped */ }
      wakeupNode = null;
    }
    wakeupResolve = null;
  };
  const armWakeup = (waitSec) => {
    clearWakeup();
    if (!ctx || ctx.state !== "running" || waitSec <= 0.02) return;
    try {
      const n = AudioClock.silentPulse(ctx, Math.min(waitSec, 3.5));
      if (!n) return;
      wakeupNode = n;
      n.onended = () => {
        if (wakeupNode === n) wakeupNode = null;
        if (wakeupResolve) { const r = wakeupResolve; wakeupResolve = null; r(); }
      };
    } catch (_) { /* fallback to setTimeout */ }
  };
  try {
    while (left > 0) {
      const waitMs = document.visibilityState === "hidden" ? Math.min(3500, left) : Math.min(100, left);
      await new Promise((resolve) => {
        let done = false;
        const finish = () => { if (done) return; done = true; clearTimeout(tm); wakeupResolve = null; resolve(); };
        const tm = setTimeout(finish, waitMs);
        if (!c.paused && document.visibilityState === "hidden") { wakeupResolve = finish; armWakeup(waitMs / 1000); }
      });
      clearWakeup();
      if (S.cook !== c || S.gen !== gen || c.skip) return false;
      const now = AudioClock.nowSec();
      const dt = Math.max(0, (now - last) * 1000);
      if (!c.paused) left -= dt;
      last = now;
      if (onTick) onTick(Math.max(0, left));
    }
  } finally {
    clearWakeup();
  }
  return S.cook === c && S.gen === gen;
}

// --- Web Audio clock: look-ahead scheduler (10 s window, 1 s visible / 3.5 s audio-clock hidden refill) + keep-alive bed
const AudioClock = (() => {
  const LOOK_AHEAD_SEC = 10;
  let sharedCtx = null;
  let silentBuf = null;
  let bedNode = null;
  let bedGain = null;
  let activeNodes = new Set();
  let activeTimelines = new Set();
  // Output bus: every guide sound (cues, bell, ambience, -60 dB bed) goes through one gain node to the speakers. While a
  // guided session runs with "keep going when locked", a looping keep-alive file plays in its own <audio> element.
  let busCtx = null, busNode = null, busOnElement = false;
  let lateCount = 0, missedCount = 0, overlapCount = 0, cutCount = 0, maxLateMs = 0, deviceCueCount = 0;
  const clockLog = [];
  let scheduledCount = 0;
  let firedCount = 0;
  let bellCount = 0;
  let maxDriftMs = 0;
  const MIN_CUE_SPACING_SEC = 0.8;

  function ctx() {
    try {
      if (actx) {
        if (actx.state === "suspended") actx.resume().catch(() => {});
        return actx;
      }
      if (!sharedCtx) sharedCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (sharedCtx.state === "suspended") sharedCtx.resume().catch(() => {});
      return sharedCtx;
    } catch (_) { return null; }
  }

  function out(c) {
    if (!c) return null;
    if (busNode && busCtx === c) return busNode;
    try {
      busCtx = c;
      busNode = c.createGain();
      busNode.gain.value = 1;
      busNode.connect(c.destination);
      return busNode;
    } catch (_) { busNode = null; busCtx = null; return c.destination; }
  }

  /** Keep-alive for screen-off guides: a real looping audio FILE in its own <audio> element (8 s of brown noise at about
   *  -55 dBFS, inaudible in a room). Phones keep a page that is playing a media file running with the screen off, the same
   *  way reading pages already work; a live MediaStream element (the 13 Dec first try) was hit-and-miss on Android.
   *  All guide sound itself still goes straight to the speakers through the bus; nothing is played twice. */
  let keepEl = null, keepUrl = "";
  function keepAliveUrl() {
    if (keepUrl) return keepUrl;
    const sr = 22050, secs = 8, n = sr * secs, amp = 0.0018;
    const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const str = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); };
    str(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); str(8, "WAVE"); str(12, "fmt "); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data"); v.setUint32(40, n * 2, true);
    let last = 0;
    for (let i = 0; i < n; i++) {
      last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02;
      const fade = Math.min(1, i / 2205, (n - i) / 2205);          // 0.1 s ends so the loop has no click
      v.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, last * 3.2)) * amp * fade * 32767), true);
    }
    keepUrl = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
    return keepUrl;
  }
  function routeToElement(on) {
    try {
      if (on) {
        if (!keepEl) { keepEl = new Audio(); keepEl.dataset.kind = "keepalive"; keepEl.loop = true; keepEl.preload = "auto"; }
        if (!keepEl.src) keepEl.src = keepAliveUrl();
        if (keepEl.paused) {
          const pr = keepEl.play();
          if (pr && pr.catch) pr.catch(() => { busOnElement = false; });   // refused (rare): guides still play, lock may pause
        }
        busOnElement = true;
        return true;
      }
      if (keepEl && !keepEl.paused) { try { keepEl.pause(); } catch (_) { /* paused */ } }
      busOnElement = false;
      return false;
    } catch (_) { busOnElement = false; return false; }
  }

  function nowSec() {
    const c = ctx();
    return c && c.state === "running" ? c.currentTime : performance.now() / 1000;
  }

  function getSilentBuf(c) {
    if (!silentBuf || silentBuf.sampleRate !== c.sampleRate) {
      silentBuf = c.createBuffer(1, Math.max(1, Math.floor(c.sampleRate * 0.5)), c.sampleRate);
    }
    return silentBuf;
  }

  function silentPulse(c, durSec) {
    if (!c) return null;
    try {
      const src = c.createBufferSource();
      src.buffer = getSilentBuf(c);
      src.loop = true;
      const g = c.createGain();
      g.gain.value = 0.00001;
      src.connect(g).connect(out(c));
      const t0 = c.currentTime;
      src.start(t0);
      src.stop(t0 + Math.max(0.05, durSec));
      return src;
    } catch (_) { return null; }
  }

  function ensureBed(on) {
    routeToElement(!!on);
    if (!on) {
      if (bedNode) { try { bedNode.stop(); bedNode.disconnect(); } catch (_) { /* stopped */ } bedNode = null; }
      if (bedGain) { try { bedGain.disconnect(); } catch (_) { /* disconnected */ } bedGain = null; }
      return;
    }
    if (bedNode) return;
    const c = ctx();
    if (!c) return;
    try {
      const src = c.createBufferSource();
      src.buffer = getSilentBuf(c);
      src.loop = true;
      const g = c.createGain();
      g.gain.value = 0.001;  // keep-alive bed at -60 dBFS (inaudible over any room) so the phone keeps the audio session alive
      src.connect(g).connect(out(c));
      src.start();
      bedNode = src;
      bedGain = g;
    } catch (_) { /* no audio device */ }
  }

  function recordFire(label, plannedCtx, actualCtx) {
    const driftMs = Math.round(Math.abs((actualCtx - plannedCtx) * 1000));
    firedCount++;
    if (driftMs > maxDriftMs) maxDriftMs = driftMs;
    clockLog.push({ label: String(label || ""), planned: Math.round(plannedCtx * 1000) / 1000, actual: Math.round(actualCtx * 1000) / 1000, driftMs, hidden: document.visibilityState === "hidden" });
    if (clockLog.length > 200) clockLog.shift();
  }

  function trackNode(node, extra) {
    const item = { node, extra };
    activeNodes.add(item);
    return item;
  }

  function stopItem(item) {
    activeNodes.delete(item);
    try { if (item.node) { item.node.onended = null; item.node.stop(); item.node.disconnect(); } } catch (_) { /* stopped */ }
    if (item.extra) {
      for (const n of item.extra) {
        try { if (typeof n.stop === "function") n.stop(); } catch (_) { /* stopped */ }
        try { n.disconnect(); } catch (_) { /* disconnected */ }
      }
    }
  }

  function stopActiveCues() {
    for (const item of [...activeNodes]) stopItem(item);
  }

  function scheduleBellAt(when, vol, label) {
    const c = ctx();
    if (!c || !S.soundsOn) return null;
    const t0 = Math.max(c.currentTime + 0.005, when);
    const v = Math.min(0.14, Math.max(0.01, (vol != null ? vol : 0.12)));
    const extras = [];
    let lead = null;
    for (const [mult, gain] of [[1, 1], [2.01, 0.32], [3.02, 0.10]]) {
      const o = c.createOscillator(), g = c.createGain();
      o.type = "sine";
      o.frequency.setValueAtTime(528 * mult, t0);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.linearRampToValueAtTime(Math.max(0.0002, v * gain), t0 + 0.04);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 1.54);
      o.connect(g).connect(out(c));
      o.start(t0);
      o.stop(t0 + 1.58);
      if (!lead) lead = o; else extras.push(o);
      extras.push(g);
    }
    scheduledCount++;
    bellCount++;
    const item = trackNode(lead, extras);
    if (lead) {
      lead.onended = () => {
        activeNodes.delete(item);
        recordFire(label || "bell", t0 + 1.58, c.currentTime);
      };
    }
    return item;
  }

  function scheduleCueAt(lang, text, when, vol, label) {
    const c = ctx();
    if (!c) return false;
    const key = `${lang}|${text}`;
    const entry = cues.get(key);
    if (!entry || !entry.buffer) return false;
    const t0 = Math.max(c.currentTime + 0.005, when);
    const lateMs = Math.max(0, Math.round((t0 - when) * 1000));
    if (lateMs > 5) { lateCount++; if (lateMs > maxLateMs) maxLateMs = lateMs; }
    const src = c.createBufferSource();
    src.buffer = entry.buffer;
    const g = c.createGain();
    const peak = Math.min(0.88, Math.max(0.05, vol != null ? vol : 0.85));
    const dur = Math.max(0.06, entry.buffer.duration);
    // 10 ms fade-in, 40 ms fade-out on the clip's own tail (the clip is trimmed of silence, never cut short)
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.linearRampToValueAtTime(peak, t0 + 0.01);
    g.gain.setValueAtTime(peak, t0 + Math.max(0.011, dur - 0.04));
    g.gain.linearRampToValueAtTime(0.0001, t0 + dur);
    src.connect(g).connect(out(c));
    src.start(t0);
    // Counts and short words stay over a constant ambience; only longer spoken lines duck it (FIX_ROUND_3 A4)
    if (typeof Ambience !== "undefined" && dur >= 1.2) Ambience.duckWindow(t0, dur);
    scheduledCount++;
    noteSaid(text);
    const item = trackNode(src, [g]);
    src.onended = () => {
      activeNodes.delete(item);
      recordFire(label || text, t0 + dur, c.currentTime);
    };
    return item;
  }

  /** Guarantee no two vocal cue events are ever squeezed closer than MIN_CUE_SPACING_SEC (0.8 s). */
  function spaceCues(events) {
    const kept = [];
    let lastCueOff = -999;
    let lastCueEnd = -999;
    for (const ev of [...events].sort((a, b) => a.offset - b.offset)) {
      if (ev.kind === "cue") {
        if (ev.offset - lastCueOff < MIN_CUE_SPACING_SEC - 0.001) continue;
        if (ev.offset < lastCueEnd + 0.15 - 0.001) { overlapCount++; continue; }   // never cut or overlap a cue: drop this one
        lastCueOff = ev.offset;
        const lang = ev.lang || (S.plan && S.plan.lang) || "en";
        const entry = typeof cues !== "undefined" ? cues.get(`${lang}|${ev.text}`) : null;
        lastCueEnd = ev.offset + (entry && entry.buffer ? entry.buffer.duration : 0.6);
      }
      kept.push(ev);
    }
    return kept;
  }

  /** Run a timed sequence of cues/bells/callbacks on AudioContext.currentTime with a 10 s look-ahead window. */
  async function runTimeline(cook, gen, events, totalSec, onProgress) {
    const c = ctx();
    const list = spaceCues(events).map((ev, idx) => ({ ...ev, _id: idx, _sched: false, _fired: false, _item: null }));
    let elapsed = 0;
    let paused = !!cook.paused;
    let anchor = nowSec();
    let visibleTimer = null;
    let pulseNode = null;
    let doneResolve = null;
    let cancelled = false;

    const tl = {
      cancel() {
        cancelled = true;
        clearInterval(visibleTimer); visibleTimer = null;
        if (pulseNode) { try { pulseNode.onended = null; pulseNode.stop(); pulseNode.disconnect(); } catch (_) { /* fine */ } pulseNode = null; }
        for (const ev of list) { if (ev._item) { stopItem(ev._item); ev._item = null; } }
        activeTimelines.delete(tl);
        if (doneResolve) { const r = doneResolve; doneResolve = null; r(false); }
      },
    };
    activeTimelines.add(tl);

    const clearPulse = () => {
      if (pulseNode) { try { pulseNode.onended = null; pulseNode.stop(); pulseNode.disconnect(); } catch (_) { /* fine */ } pulseNode = null; }
    };

    const refill = () => {
      if (cancelled) return;
      if (S.cook !== cook || S.gen !== gen || cook.skip) { tl.cancel(); return; }
      const tNow = nowSec();
      if (cook.paused && !paused) {
        paused = true;
        elapsed = Math.max(elapsed, tNow - anchor);
        for (const ev of list) {
          if (ev._item && ev.offset > elapsed) { stopItem(ev._item); ev._item = null; ev._sched = false; }
        }
        clearPulse();
        return;
      }
      if (!cook.paused && paused) {
        paused = false;
        anchor = tNow - elapsed;
        for (const ev of list) { if (!ev._fired && ev.offset >= elapsed) ev._sched = false; }
      }
      if (paused) return;
      elapsed = Math.max(0, tNow - anchor);
      const horizon = elapsed + LOOK_AHEAD_SEC;
      for (const ev of list) {
        if (ev._fired) continue;
        // Fire state/UI callbacks right as their moment arrives
        if (ev.onAt && elapsed >= ev.offset - 0.03) {
          ev._fired = true;
          try { ev.onAt(); } catch (_) { /* keep timeline alive */ }
        }
        // Schedule audio cues and bells onto AudioContext.currentTime up to 10 s ahead
        if (!ev._sched && ev.offset <= horizon && ev.offset >= elapsed - 0.15) {
          const targetCtx = anchor + ev.offset;
          if (ev.kind === "bell") {
            ev._sched = true;
            ev._item = scheduleBellAt(targetCtx, ev.vol, ev.label || "bell");
            if (!ev._item && !S.soundsOn) ev._fired = true;
          } else if (ev.kind === "cue") {
            const lang = ev.lang || (S.plan && S.plan.lang) || "en";
            const item = (!Speaker.isSpeakingLine()) ? scheduleCueAt(lang, ev.text, targetCtx, ev.vol, ev.label || ev.text) : null;
            if (item) {
              ev._sched = true;
              ev._item = item;
            } else if (elapsed >= ev.offset - 0.04) {
              // No decoded clip at its moment. A clip that failed to load is said once by the device voice (that cue only);
              // one still loading is skipped, never played late, and nothing already scheduled is stopped.
              ev._sched = true;
              ev._fired = true;
              const lang = ev.lang || (S.plan && S.plan.lang) || "en";
              const entry = cues.get(`${lang}|${ev.text}`);
              if (entry && entry.failed && !Speaker.isSpeakingLine()) { deviceCueCount++; deviceCue(ev.text, ev.vol); }
              else missedCount++;
            }
          }
        }
      }
      if (onProgress) onProgress(Math.min(totalSec, elapsed), Math.max(0, totalSec - elapsed));
      if (elapsed >= totalSec) {
        clearInterval(visibleTimer); visibleTimer = null;
        clearPulse();
        activeTimelines.delete(tl);
        if (doneResolve) { const r = doneResolve; doneResolve = null; r(true); }
        return;
      }
      // Audio-clock refill pulse: keeps refilling the 10 s window even when document.visibilityState === "hidden"
      if (c && c.state === "running" && !pulseNode) {
        const rem = Math.max(0.05, totalSec - elapsed);
        const step = Math.min(rem, 3.5);
        pulseNode = silentPulse(c, step);
        if (pulseNode) {
          pulseNode.onended = () => {
            pulseNode = null;
            if (!cancelled) refill();
          };
        }
      }
    };

    return new Promise((resolve) => {
      doneResolve = resolve;
      refill();
      if (!cancelled && elapsed < totalSec) {
        visibleTimer = setInterval(refill, 100);
      }
    });
  }

  function cancelAll() {
    for (const tl of [...activeTimelines]) tl.cancel();
    stopActiveCues();
  }

  function resetLog() {
    clockLog.length = 0;
    scheduledCount = 0;
    firedCount = 0;
    bellCount = 0;
    maxDriftMs = 0;
    lateCount = 0; missedCount = 0; overlapCount = 0; cutCount = 0; maxLateMs = 0; deviceCueCount = 0;
  }

  function stats() {
    const c = sharedCtx || actx;
    return {
      running: !!(c && c.state === "running"),
      bed: !!bedNode,
      lookAheadSec: LOOK_AHEAD_SEC,
      minCueSpacingSec: MIN_CUE_SPACING_SEC,
      scheduled: scheduledCount,
      fired: firedCount,
      bells: bellCount,
      cheapTones: 0,
      maxDriftMs,
      late: lateCount,
      maxLateMs,
      missed: missedCount,
      dropped: overlapCount,
      cut: cutCount,
      deviceCues: deviceCueCount,
      onElement: busOnElement,
      recent: clockLog.slice(-20),
    };
  }

  return { ctx, out, routeToElement, noteCut: () => { cutCount++; }, nowSec, silentPulse, ensureBed, scheduleBellAt, scheduleCueAt, stopActiveCues, spaceCues, runTimeline, cancelAll, resetLog, stats };
})();

// --- sounds: soft bell only (gentle 40 ms attack, 1.5 s decay, >= 12 dB under voice) for start/end only.
function toneCtx() { return AudioClock.ctx(); }
function tone(kind) {
  if (kind !== "bell") return;
  if (S.cook && S.cook.kind === "sleep") return;
  const vol = 0.12 * (S.cook ? S.cook.volume : 1);
  AudioClock.scheduleBellAt(AudioClock.nowSec(), vol, "bell");
}

const SLEEP_SOUNDS = [["off", "Off"], ["rain", "Rain"], ["waves", "Waves"], ["bowl", "Singing bowl"]];
const SOUND_LABELS = {
  en: { off: "Off", rain: "Rain", waves: "Waves", bowl: "Singing bowl", ambience: "Ambience", vol: "Ambience volume" },
  hi: { off: "बंद", rain: "बारिश", waves: "लहरें", bowl: "गायन कटोरा", ambience: "माहौल ध्वनि", vol: "ध्वनि स्तर" },
  mr: { off: "बंद", rain: "पाऊस", waves: "लाटा", bowl: "नादपात्र", ambience: "परिसर ध्वनी", vol: "ध्वनी पातळी" },
};
const soundLabel = (id) => (SOUND_LABELS[pageLang()] || SOUND_LABELS.en)[id] || id;
const Ambience = (() => {
  const BASE_GAIN = 0.18;     // <= -14.9 dBFS at max volume, strictly >= 12 dB under voice
  const DUCK_GAIN = 0.398;    // -8.0 dB ducking whenever voice speaks
  let active = "off";
  let activeMode = "reading";
  let master = null;
  let duckNode = null;
  let nodes = [];
  let bowlTimer = null;
  let curVol = 0.4;
  let fadeScaleCur = 1;
  let ducked = false;

  function makeNoiseBuffer(ctx, secs, brown) {
    const len = Math.max(1, Math.floor(ctx.sampleRate * secs));
    const buf = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < len; i++) {
      const w = Math.random() * 2 - 1;
      if (brown) { last = (last + 0.02 * w) / 1.02; data[i] = last * 3.2; }
      else { last = 0.72 * last + 0.28 * w; data[i] = last * 0.9; }
    }
    return buf;
  }

  function strikeBowl(ctx, dest) {
    const t0 = ctx.currentTime;
    for (const [freq, gain] of [[216, 0.55], [216 * 2.756, 0.22], [216 * 5.404, 0.08]]) {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine";
      o.frequency.setValueAtTime(freq, t0);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.linearRampToValueAtTime(gain, t0 + 0.14);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 6.4);
      o.connect(g).connect(dest);
      o.start(t0);
      o.stop(t0 + 6.5);
    }
  }

  function stop() {
    active = "off";
    ducked = false;
    fadeScaleCur = 1;
    clearInterval(bowlTimer); bowlTimer = null;
    for (const n of nodes) {
      try { if (typeof n.stop === "function") n.stop(); } catch (_) { /* already stopped */ }
      try { n.disconnect(); } catch (_) { /* already disconnected */ }
    }
    nodes = [];
    if (master) { try { master.disconnect(); } catch (_) { /* fine */ } master = null; }
    if (duckNode) { try { duckNode.disconnect(); } catch (_) { /* fine */ } duckNode = null; }
  }

  function start(kind, volume, mode) {
    stop();
    curVol = Math.min(1, Math.max(0.1, Number(volume) || 0.4));
    activeMode = mode || activeSpeedMode();
    if (!kind || kind === "off") return;
    const ctx = toneCtx();
    if (!ctx) return;
    active = kind;
    master = ctx.createGain();
    duckNode = ctx.createGain();
    ducked = Speaker.isSpeaking();
    duckNode.gain.setValueAtTime(ducked ? DUCK_GAIN : 1, ctx.currentTime);
    master.gain.setValueAtTime(0.0001, ctx.currentTime);
    master.gain.linearRampToValueAtTime(curVol * BASE_GAIN, ctx.currentTime + 0.5);
    master.connect(duckNode).connect(AudioClock.out(ctx));
    if (kind === "rain") {
      const src = ctx.createBufferSource();
      src.buffer = makeNoiseBuffer(ctx, 2.5, false);
      src.loop = true;
      const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 920; bp.Q.value = 0.55;
      const lp = ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 2600;
      src.connect(bp).connect(lp).connect(master);
      src.start();
      nodes.push(src, bp, lp);
    } else if (kind === "waves") {
      const src = ctx.createBufferSource();
      src.buffer = makeNoiseBuffer(ctx, 3.0, true);
      src.loop = true;
      const lp = ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 440;
      const swell = ctx.createGain(); swell.gain.value = 0.6;
      const lfo = ctx.createOscillator(); lfo.type = "sine"; lfo.frequency.value = 0.11;
      const depth = ctx.createGain(); depth.gain.value = 0.38;
      lfo.connect(depth).connect(swell.gain);
      src.connect(lp).connect(swell).connect(master);
      src.start(); lfo.start();
      nodes.push(src, lp, swell, lfo, depth);
    } else if (kind === "bowl") {
      strikeBowl(ctx, master);
      bowlTimer = setInterval(() => {
        const running = (S.phase === "cook" && S.cook && !S.cook.paused) || (S.phase === "reading" && S.playing);
        if (active !== "bowl" || !master || !running) return;
        strikeBowl(ctx, master);
      }, 7800);
    }
  }

  function setVolume(volume, fadeScale) {
    curVol = Math.min(1, Math.max(0.1, Number(volume) || 0.4));
    fadeScaleCur = fadeScale != null ? Math.min(1, Math.max(0, fadeScale)) : 1;
    if (master) {
      const ctx = toneCtx();
      if (ctx) master.gain.setTargetAtTime(Math.max(0.0001, curVol * BASE_GAIN * fadeScaleCur), ctx.currentTime, 0.15);
    }
  }

  function setDuck(speaking) {
    ducked = !!speaking;
    if (!duckNode) return;
    const ctx = toneCtx();
    if (!ctx) return;
    try {
      duckNode.gain.setTargetAtTime(ducked ? DUCK_GAIN : 1, ctx.currentTime, 0.06);
    } catch (_) { /* fine */ }
  }

  function duckWindow(whenCtx, durSec) {
    if (!duckNode) return;
    const ctx = toneCtx();
    if (!ctx) return;
    try {
      const t0 = Math.max(ctx.currentTime, whenCtx - 0.03);
      const t1 = t0 + Math.max(0.05, durSec);
      duckNode.gain.setValueAtTime(duckNode.gain.value, t0);
      duckNode.gain.linearRampToValueAtTime(DUCK_GAIN, t0 + 0.03);
      duckNode.gain.setValueAtTime(DUCK_GAIN, t1);
      duckNode.gain.linearRampToValueAtTime(1, t1 + 0.12);
    } catch (_) { /* fine */ }
  }

  function state() {
    return {
      active,
      mode: activeMode,
      vol: curVol,
      baseGain: Math.round(curVol * BASE_GAIN * fadeScaleCur * 1000) / 1000,
      maxBaseGain: BASE_GAIN,
      ducked,
      duckGain: ducked ? DUCK_GAIN : 1,
      duckDb: ducked ? -8 : 0,
    };
  }

  return { start, stop, setVolume, setDuck, duckWindow, state, get active() { return active; } };
})();
const SleepSound = Ambience;

function currentAmbience(mode) {
  const m = mode || activeSpeedMode();
  const v = S.ambienceByMode && S.ambienceByMode[m];
  return SLEEP_SOUNDS.some(([id]) => id === v) ? v : (DEFAULT_AMBIENCE[m] || "off");
}
function syncModeAmbience(mode, shouldPlay) {
  const m = mode || activeSpeedMode();
  const chosen = currentAmbience(m);
  if (shouldPlay && chosen !== "off") Ambience.start(chosen, S.sleepSoundVol, m);
  else Ambience.stop();
}
function setSleepSound(kind, mode) {
  const m = mode || activeSpeedMode();
  const next = SLEEP_SOUNDS.some(([id]) => id === kind) ? kind : "off";
  S.ambienceByMode[m] = next;
  if (m === "sleep") S.sleepSound = next;
  if (S.cook && S.cook.kind === m) S.cook.sound = next;
  savePrefs();
  const active = m === "reading" ? (S.phase === "reading" && S.playing) : (S.phase === "cook" && S.cook && S.cook.kind === m && !S.cook.paused);
  if (active && next !== "off") Ambience.start(next, S.sleepSoundVol, m);
  else if (next === "off") Ambience.stop();
  render();
}
function cycleReadingAmbience() {
  const cur = currentAmbience("reading");
  const ids = SLEEP_SOUNDS.map(([id]) => id);
  const next = ids[(ids.indexOf(cur) + 1) % ids.length];
  setSleepSound(next, "reading");
  announce(`${soundLabel("ambience")}: ${soundLabel(next)}`);
}
function stepSleepSoundVol(dir) {
  S.sleepSoundVol = Math.round(Math.min(1, Math.max(0.2, S.sleepSoundVol + dir * 0.2)) * 10) / 10;
  if (S.cook) S.cook.soundVol = S.sleepSoundVol;
  savePrefs();
  Ambience.setVolume(S.sleepSoundVol, 1);
  render();
}

// --- short spoken cues (counts, "down", "breathe in"): fetched and decoded BEFORE the guide starts (FIX_ROUND_3 A1),
// trimmed of leading/trailing silence so every count lands on its beat, played only on the Web Audio clock.
const cues = new Map();
const CUE_PREP_TIMEOUT_MS = 20000;     // bound on the whole "getting the voice ready" wait
const CUE_MAX = 48;                    // bound on how many cues one session may load

/** Trim silence (threshold -50 dBFS) keeping 15 ms before the first sound and 60 ms after the last. */
function trimCueBuffer(c, buf) {
  try {
    const ch = buf.getChannelData(0), n = ch.length, thr = 0.0032;
    let a = 0, b = n - 1;
    while (a < n && Math.abs(ch[a]) < thr) a++;
    while (b > a && Math.abs(ch[b]) < thr) b--;
    if (a >= b) return buf;
    const sr = buf.sampleRate;
    a = Math.max(0, a - Math.round(0.015 * sr));
    b = Math.min(n - 1, b + Math.round(0.06 * sr));
    const len = b - a + 1;
    if (len >= n - 4) return buf;
    const out = c.createBuffer(buf.numberOfChannels, len, sr);
    for (let k = 0; k < buf.numberOfChannels; k++) out.copyToChannel(buf.getChannelData(k).subarray(a, b + 1), k);
    return out;
  } catch (_) { return buf; }
}
function decodeCueEntry(entry) {
  if (!entry || !(entry.blob || entry.url) || entry.buffer) return Promise.resolve(!!(entry && entry.buffer));
  if (entry.decoding) return entry.decoding;
  const c = AudioClock.ctx();
  if (!c) { entry.failed = true; return Promise.resolve(false); }
  // Decode from the bytes already downloaded. Never fetch(blob:): page security policies (connect-src) refuse it, which is
  // why cues used to fall back to late, per-cue playback on the live site (FIX_ROUND_3 A, root cause).
  const bytes = entry.blob && entry.blob.arrayBuffer ? entry.blob.arrayBuffer() : fetch(entry.url).then((r) => r.arrayBuffer());
  entry.decoding = Promise.resolve(bytes)
    .then((ab) => c.decodeAudioData(ab.slice(0)))
    .then((buf) => { entry.buffer = trimCueBuffer(c, buf); entry.decoding = null; return true; },
          (e) => { entry.failed = true; entry.error = `decode: ${e && e.message || e}`; entry.decoding = null; return false; });
  return entry.decoding;
}
function ensureCue(text, lang) {
  const l = lang || (S.plan && S.plan.lang) || "en";
  const key = `${l}|${text}`;
  let entry = cues.get(key);
  if (!entry) {
    entry = { url: "", buffer: null, decoding: null, failed: false, ready: null };
    cues.set(key, entry);
    if (privatePage() || S.privateReading) { entry.failed = true; entry.ready = Promise.resolve(false); return entry; }
    entry.ready = apiAudio(text, l).then((r) => { entry.url = r.url; entry.blob = r.blob || null; return decodeCueEntry(entry); },
                                         (e) => { entry.failed = true; entry.error = `fetch: ${e && (e.code || e.message) || e}`; return false; });
    return entry;
  }
  if (entry.url && !entry.buffer && !entry.decoding && !entry.failed) entry.ready = decodeCueEntry(entry);
  return entry;
}
/** The device's own voice says one cue (only when that cue's clip could not load). */
function deviceCue(text, volumeMult) {
  if (!hasBrowserVoice()) return;
  try {
    const u = new SpeechSynthesisUtterance(text);
    const v = pickVoice(S.plan ? S.plan.lang : "en");
    if (v) u.voice = v;
    u.lang = (v && v.lang) || BCP[S.plan ? S.plan.lang : "en"] || "";
    u.volume = Math.min(1, Math.max(0.1, volumeMult != null ? volumeMult : 0.8));
    noteSaid(text);
    speechSynthesis.speak(u);
  } catch (_) { /* no device voice: the screen still shows the count */ }
}
function cue(text, volumeMult) {
  if (!S.plan) return;
  const entry = ensureCue(text, S.plan.lang);
  // Never talk over a full line, and never stop cues already scheduled on the clock.
  if (S.cook && !S.cook.paused && !Speaker.isSpeakingLine()) {
    const vol = Math.min(0.88, Math.max(0.05, S.cook.volume * (volumeMult != null ? volumeMult : 1)));
    const c = AudioClock.ctx();
    if (entry.buffer && c && c.state === "running") {
      AudioClock.scheduleCueAt(S.plan.lang, text, c.currentTime + 0.005, vol, text);
      return;
    }
    if (entry.failed) deviceCue(text, vol);
    else if (entry.ready) entry.ready.then((ok) => { if (ok && S.cook && !S.cook.paused) { const cc = AudioClock.ctx(); if (cc) AudioClock.scheduleCueAt(S.plan.lang, text, cc.currentTime + 0.005, vol, text); } });
  }
}
function prefetchCues(list) { if (!S.plan) return; for (const t of list) ensureCue(t, S.plan.lang); }

/** Every cue a guided session can say, from its steps (bounded). */
function sessionCueList(c) {
  const t = kt(), words = new Set();
  if (c.kind === "sleep" || c.kind === "cook") return [];   // cook timers speak lines, not counted cues
  for (const it of c.items) {
    const p = it.plan || {};
    if (p.breath) {
      [t.in, t.out, t.hold].forEach((w) => words.add(w));
      const mx = Math.min(20, Math.max(p.breath.in || 4, p.breath.hold || 0, p.breath.out || 4, p.breath.hold2 || 0, 4));
      for (let k = 2; k <= mx; k++) words.add(String(k));
    } else if (p.reps || p.sets) {
      [t.readyGo, t.timeUpWord, t.down, t.upW, t.lastOne].forEach((w) => words.add(w));
      for (let k = 1; k <= Math.min(20, Math.max(p.reps || 5, 5)); k++) words.add(String(k));
    } else if (p.hold || it.seconds) {
      const d = p.hold || it.seconds;
      if (c.kind === "workout") { words.add(t.readyGo); words.add(t.timeUpWord); }
      if (d > 10) { words.add(t.halfway); for (let k = 1; k <= 5; k++) words.add(String(k)); }
      else for (let k = 1; k <= d; k += 2) words.add(String(k));
    }
  }
  return [...words].filter(Boolean).slice(0, CUE_MAX);
}
const PREP_WORDS = {
  en: { prep: (a, b) => `Getting the voice ready… ${a} of ${b}`, failed: "A few spoken counts couldn't load, so your phone's own voice says those." },
  hi: { prep: (a, b) => `आवाज़ तैयार हो रही है… ${b} में से ${a}`, failed: "कुछ गिनती की आवाज़ें नहीं आ सकीं, इसलिए वे फ़ोन की अपनी आवाज़ में बोली जाएँगी।" },
  mr: { prep: (a, b) => `आवाज तयार होत आहे… ${b} पैकी ${a}`, failed: "काही मोजणीचे आवाज आले नाहीत, म्हणून ते फोनच्या आवाजात बोलले जातील." },
};
/** Load and decode the session's cues before the first one is due; progress on screen; bounded wait. */
async function prepareGuideCues(c, gen) {
  const list = sessionCueList(c);
  if (!list.length || !S.plan) return true;
  const w = PREP_WORDS[S.plan.lang] || PREP_WORDS.en;
  let done = 0;
  const show = () => { if (S.cook === c) { c.status = w.prep(done, list.length); renderGuideLive(); } };
  show();
  const all = list.map((text) => {
    const e = ensureCue(text, S.plan.lang);
    return Promise.resolve(e.ready).then((ok) => { done++; show(); return ok; }, () => { done++; show(); return false; });
  });
  let timer = null;
  const timeout = new Promise((r) => { timer = setTimeout(() => r("timeout"), CUE_PREP_TIMEOUT_MS); });
  const res = await Promise.race([Promise.all(all), timeout]);
  clearTimeout(timer);
  if (S.cook !== c || S.gen !== gen) return false;
  if (res === "timeout") for (const text of list) { const e = cues.get(`${S.plan.lang}|${text}`); if (e && !e.buffer) e.failed = true; }
  const failed = list.filter((text) => { const e = cues.get(`${S.plan.lang}|${text}`); return !e || !e.buffer; }).length;
  c.status = "";
  if (failed) notify("info", w.failed);
  renderGuideLive();
  return true;
}

/** Speak a line in the guide's voice: slower and softer for calm kinds, never louder than the guide's volume. */
async function say(c, text) {
  if (!text) return true;
  c.speaking = true; render();
  const ok = await speakLine(text, S.plan.lang, CALM.has(c.kind) ? "calm" : "say", c.volume);
  if (S.cook === c) { c.speaking = false; audio.volume = 1; }
  return ok;
}

// --- pace memory: per page and step, so the second session starts where you were comfortable
async function loadPace(c, idx) {
  const all = (await store.get(KEY_PACE)) || {};
  const p = all[`${location.host}${location.pathname}#${idx}`] || {};
  return { scale: Math.min(2.5, Math.max(0.5, Number(p.scale) || 1)), gap: Math.min(6, Math.max(0, Number.isFinite(p.gap) ? p.gap : 1)),
           quiet: Math.min(120, Math.max(5, Number(p.quiet) || DEFAULT_QUIET[c.kind] || 20)) };
}
async function savePace(c) {
  const all = (await store.get(KEY_PACE)) || {};
  all[`${location.host}${location.pathname}#${c.i}`] = { scale: c.pace.scale, gap: c.pace.gap, quiet: c.pace.quiet };
  const keys = Object.keys(all);
  if (keys.length > 300) delete all[keys[0]];               // bounded
  await store.set(KEY_PACE, all);
}
function adjustPace(c, what, dir) {
  if (what === "speed") c.pace.scale = Math.round(Math.min(2.5, Math.max(0.5, c.pace.scale * (dir > 0 ? 1.2 : 1 / 1.2))) * 100) / 100;
  if (what === "gap") c.pace.gap = Math.min(6, Math.max(0, c.pace.gap + dir * 0.5));
  if (what === "quiet") c.pace.quiet = Math.min(120, Math.max(5, c.pace.quiet + dir * 5));
  savePace(c);
  render();
}

// --- saved routines (localStorage only; startable on any day, even without the original page)
async function loadRoutines() {
  const list = await store.get(KEY_ROUTINES);
  S.routines = Array.isArray(list) ? list.slice(0, 20) : [];
  return S.routines;
}
async function saveCurrentRoutine() {
  if (!S.cook || !S.plan) return;
  const list = await loadRoutines();
  const title = norm(S.plan.result.topic || S.plan.result.title || KIND_LABEL[S.cook.kind] || "Saved routine").slice(0, 90);
  const entry = {
    id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    title,
    kind: S.cook.kind,
    lang: S.plan.lang || "en",
    items: S.cook.items.map((it) => ({
      text: it.text, seconds: it.seconds || 0, check: it.check || "", plan: it.plan || {}, ing: !!it.ing,
    })),
    savedAt: Date.now(),
  };
  const next = [entry, ...list.filter((r) => r.title !== title || r.kind !== entry.kind)].slice(0, 20);
  S.routines = next;
  if (S.cook) S.cook.saved = true;
  await store.set(KEY_ROUTINES, next);
  notify("ok", `Saved “${title}” on this device.`);
  render();
}
async function deleteRoutine(id) {
  const list = (await loadRoutines()).filter((r) => r.id !== id);
  S.routines = list;
  await store.set(KEY_ROUTINES, list);
  S.panelKey = "";
  render();
}
async function clearAllRoutines() {
  S.routines = [];
  await store.set(KEY_ROUTINES, []);
  S.panelKey = "";
  render();
}
function startSavedRoutine(r) {
  if (!r || !Array.isArray(r.items) || !r.items.length) return;
  const ingredients = r.items.filter((x) => x.ing).map((x) => x.text);
  const steps = r.items.filter((x) => !x.ing).map((x) => ({
    text: x.text, seconds: x.seconds || 0, check: x.check || "", plan: x.plan || {}, anchors: [],
  }));
  if (!steps.length) return;
  S.gen++;
  stopSound(); dropClips(); clearMarks(); undim();
  const result = {
    language: r.lang || "en", title: r.title, topic: r.title, mode: "saved",
    blocks: [], sections: [], next: null, confirm_line: "", minutes: 1,
    cook: { kind: r.kind || "workout", ingredients, ingredient_anchors: [], steps },
  };
  S.plan = buildPlan(result);
  S.req = null; S.privateReading = false; S.toldFallback = false;
  startCook();
}

function nextStepHint(c) {
  if (!c || c.i + 1 >= c.items.length) return "";
  const raw = norm(c.items[c.i + 1].text || "");
  if (!raw) return "";
  const first = splitSentences(raw)[0] || raw;
  return first.slice(0, 120);
}

function startCook() {
  const p = S.plan;
  if (!p || !p.cook || !p.cook.steps || !p.cook.steps.length) return;
  stopSound();
  const kind = p.cook.kind || "cook";
  const items = [];
  if (p.cook.ingredients && p.cook.ingredients.length) {
    items.push({ text: `${kt().need} ${p.cook.ingredients.join(", ")}.`.slice(0, 1400), seconds: 0, check: "", ing: true,
                 plan: {}, anchors: p.cook.ingredient_anchors || [] });
  }
  for (const st of p.cook.steps) {
    items.push({ text: st.text, seconds: st.seconds || 0, check: st.check || "", plan: st.plan || {},
                 anchors: (st.anchors && st.anchors.length ? st.anchors : [st.anchor || ""]) });
  }
  const initSound = currentAmbience(kind);
  S.cook = { kind, i: 0, items, paused: false, speaking: false, timer: null, timers: [], answer: "", status: "", run: null, skip: false,
             volume: 1, pace: { scale: 1, gap: 1, quiet: DEFAULT_QUIET[kind] || 20 }, sayEvery: S.countAloud, sleepEnd: 0,
             sound: initSound, soundVol: S.sleepSoundVol };
  S.phase = "cook"; S.panel = "cook"; S.panelKey = "";
  AudioClock.ctx();                              // created inside the tap, so it may play
  if (S.keepLocked) AudioClock.ensureBed(true);  // keep audio output alive so screen-lock keeps exact time
  keepAwake(kind !== "sleep");                   // a sleep wind-down lets the screen sleep
  if (kind === "sleep") {
    S.cook.sleepEnd = Date.now() + 15 * 60000;
    startSleepWatch();
  }
  if (initSound !== "off") Ambience.start(initSound, S.sleepSoundVol, kind);
  render();
  updateMedia();
  if (!CALM.has(kind) && (S.mic || hasRecognition())) startListening();
  const c0 = S.cook, g0 = S.gen;
  prepareGuideCues(c0, g0).then((ok) => { if (ok && S.cook === c0 && S.gen === g0) cookSpeak(); });
}

function markCookStep() {
  const c = S.cook;
  if (!c) return;
  const it = c.items[c.i];
  const els = (it.anchors || []).map(findAnchor).filter(Boolean);
  clearMarks();
  if (!els.length) return;
  ensurePageStyles();
  const el = els[0];
  nowEl = el; el.setAttribute(NOW, canHighlight ? "" : "box");
  const ranges = els.map((x) => rangeFor(x, it.ing || els.length > 1 ? norm(x.textContent || "") : it.text));
  if (canHighlight) CSS.highlights.set("sutradhar-now", new Highlight(...ranges));
  const r = ranges[0].getBoundingClientRect();
  if (r.top < window.innerHeight * 0.12 || r.bottom > window.innerHeight * 0.5) {
    lastScrollAt = Date.now();
    window.scrollBy({ top: r.top - window.innerHeight * 0.18, behavior: MOTION_OK() ? "smooth" : "auto" });
  }
}

/** Run the current step: say it, then do what its plan asks; calm kinds move on by themselves. */
async function cookSpeak() {
  const c = S.cook;
  if (!c) return;
  const gen = S.gen;
  const it = c.items[c.i];
  const t = kt();
  c.paused = false; c.skip = false; c.status = ""; c.run = null;
  if (c.kind === "sleep") c.volume = Math.max(0.55, 1 - c.i * 0.08);       // the voice softens as you settle
  render(); markCookStep();
  if (c.kind === "meditation" && c.i === 0) tone("bell");
  await say(c, it.text);
  if (S.cook !== c || S.gen !== gen || c.paused) return;
  if (c.kind === "cook" && it.ing) {
    c.status = t.confirmIng;
    render();
    await say(c, t.confirmIng);
    if (S.cook !== c || S.gen !== gen) return;
    render();
    return;
  }
  const p = it.plan || {};
  let done = true;
  if (c.kind === "workout" && p.reps) done = await runSets(c, gen, it);
  else if (p.breath) done = await runBreath(c, gen, it);
  else if (p.hold) done = await runHold(c, gen, it);
  else if (c.kind === "workout" && it.seconds > 0) done = await runHold(c, gen, { ...it, plan: { ...p, hold: it.seconds, sides: p.sides || 1 } });
  else if (p.pause) done = await runQuiet(c, gen, p.pause, false);
  else if (it.seconds > 0 && !CALM.has(c.kind)) {
    if (!c.timers.some((tm) => tm.step === c.i && !tm.done)) {
      if (c.kind === "cook") {
        // Cook with me: the cook starts the step's timer (voice "start", tap, or Space) when the pan is really on.
        c.pendingTimer = c.i;
        render();
        await say(c, t.startAsk(spoken(it.seconds)));
        if (S.cook !== c || S.gen !== gen) return;
      } else {
        startCookTimer(it.seconds, it.check, c.i, cookStepName(c, c.i));
        await say(c, t.started(spoken(it.seconds)));
      }
    }
  } else if (CALM.has(c.kind) && !it.ing) done = await runQuiet(c, gen, c.pace.quiet, true);
  if (S.cook !== c || S.gen !== gen || !done) return;
  c.run = null;
  if (CALM.has(c.kind)) {
    if (c.i + 1 < c.items.length) { c.i += 1; cookSpeak(); return; }
    await finishCalm(c, gen);
    return;
  }
  c.status = c.i + 1 < c.items.length ? t.ready : t.last;
  render();
}

async function runSets(c, gen, it) {
  const p = it.plan, t = kt();
  c.pace = await loadPace(c, c.i);
  const tempo = { down: (p.tempo && p.tempo.down) || 2, hold: (p.tempo && p.tempo.hold) || 0, up: (p.tempo && p.tempo.up) || 1 };
  const sets = p.sets || 1, reps = p.reps, rest = p.rest || 60;
  c.run = { type: "reps", n: 0, of: reps, set: 1, sets, phase: "ready", left: 0, tempo, tempoDefault: !p.tempo, restDefault: !p.rest, startedEffort: false };
  prefetchCues([t.readyGo, t.timeUpWord, t.down, t.upW, t.lastOne, ...Array.from({ length: Math.max(reps, 5) }, (_, k) => String(k + 1))]);
  render();
  for (let set = 1; set <= sets; set++) {
    c.run.set = set;
    c.run.phase = "ready";
    c.run.startedEffort = false;
    renderGuideLive();
    await say(c, t.readyGo);
    if (S.cook !== c || S.gen !== gen || c.skip) return false;
    c.run.startedEffort = true;
    AudioClock.scheduleBellAt(AudioClock.nowSec(), 0.12, `set-${set}-start`);
    for (let n = 1; n <= reps; n++) {
      c.run.n = n;
      const phases = [["down", tempo.down], ["hold", tempo.hold], ["up", tempo.up]].filter(([, s]) => s > 0);
      const scale = c.pace.scale;
      const gap = n < reps ? Math.max(0.8, c.pace.gap) : 0;
      const evs = [];
      let cur = 0;
      const segs = [];
      if (n === reps && reps > 1) evs.push({ offset: 0, kind: "cue", text: t.lastOne, vol: 0.85, label: "last-one" });
      for (const [ph, secs] of phases) {
        const dur = Math.max(0.8, secs * scale);
        const segStart = cur, segEnd = cur + dur;
        segs.push({ ph, start: segStart, end: segEnd, total: dur });
        evs.push({ offset: segStart, onAt: () => { c.run.phase = ph; c.run.left = dur; c.run.segTotal = dur; renderGuideLive(); } });
        if (n === 1 && set === 1 && ph !== "hold") {
          evs.push({ offset: segStart, kind: "cue", text: ph === "down" ? t.down : t.upW, vol: 0.85, label: ph });
        }
        cur = segEnd;
      }
      evs.push({ offset: cur, kind: "cue", text: String(n), vol: 0.85, label: `rep-${n}` });
      if (gap > 0) {
        const gapStart = cur, gapEnd = cur + gap;
        segs.push({ ph: "gap", start: gapStart, end: gapEnd, total: gap });
        evs.push({ offset: gapStart, onAt: () => { c.run.phase = "gap"; c.run.left = gap; c.run.segTotal = gap; renderGuideLive(); } });
        cur = gapEnd;
      }
      const okRep = await AudioClock.runTimeline(c, gen, evs, cur, (el) => {
        const seg = segs.find((s) => el >= s.start && el <= s.end) || segs[segs.length - 1];
        if (seg) { c.run.phase = seg.ph; c.run.left = Math.max(0, seg.end - el); c.run.segTotal = seg.total; }
        renderGuideLive();
      });
      if (!okRep) return false;
    }
    AudioClock.scheduleBellAt(AudioClock.nowSec(), 0.12, `set-${set}-end`);
    if (set < sets) {
      c.run.phase = "rest";
      c.run.left = rest;
      c.run.restTotal = rest;
      render();
      await say(c, `${t.timeUpWord} ${t.rest(rest)} ${t.ui.nextUp(t.set(set + 1, sets))}`);
      if (S.cook !== c || S.gen !== gen) return false;
      const restEv = [];
      for (let s = Math.min(3, rest); s >= 1; s--) {
        restEv.push({ offset: Math.max(0, rest - s), kind: "cue", text: String(s), vol: 0.72, label: `rest-${s}` });
      }
      const ok = await AudioClock.runTimeline(c, gen, restEv, rest, (_el, left) => {
        c.run.left = Math.ceil(left);
        renderGuideLive();
      });
      if (!ok && !c.skip) return false;
      c.skip = false;
      await say(c, t.set(set + 1, sets));
    }
  }
  c.run.phase = "done";
  const nxt = nextStepHint(c);
  await say(c, nxt ? `${t.timeUpWord} ${t.wellDone(sets)} ${t.ui.nextUp(nxt)}` : `${t.timeUpWord} ${t.wellDone(sets)}`);
  return true;
}

async function runBreath(c, gen, it) {
  const p = it.plan, t = kt();
  c.pace = await loadPace(c, c.i);
  const b = { in: p.breath.in || 4, hold: p.breath.hold || 0, out: p.breath.out || p.breath.in || 4, hold2: p.breath.hold2 || 0 };
  const cycles = p.cycles || 4;
  const maxBeat = Math.min(20, Math.max(b.in, b.hold, b.out, b.hold2, 8));
  const sleepSilent = c.kind === "sleep" && !!c.sleepEnd;
  c.run = { type: "breath", phase: "in", left: b.in, cycle: 1, cycles, cyclesDefault: !p.cycles, b };
  if (!sleepSilent) prefetchCues([t.in, t.out, t.hold, ...Array.from({ length: maxBeat }, (_, k) => String(k + 1))]);
  render();
  for (let k = 1; k <= cycles; k++) {
    c.run.cycle = k;
    const scale = c.pace.scale;
    const evs = [];
    const segs = [];
    let cur = 0;
    // Breathing gets ONLY a soft bell at the first round (never in sleep, never "Ready... and go")
    if (k === 1 && !sleepSilent && c.kind === "breathing") evs.push({ offset: 0, kind: "bell", vol: 0.11, label: "breath-start" });
    for (const ph of ["in", "hold", "out", "hold2"]) {
      const secs = b[ph];
      if (!secs) continue;
      const dur = secs * scale;
      const beats = Math.max(1, Math.round(secs));
      const segStart = cur;
      const segEnd = cur + dur;
      segs.push({ ph, start: segStart, end: segEnd, dur });
      evs.push({ offset: segStart, onAt: () => { c.run.phase = ph; c.run.left = dur; setBreath(ph, dur); renderGuideLive(); } });
      if (!sleepSilent && c.sayEvery) {
        const word = ph === "in" ? t.in : ph === "out" ? t.out : t.hold;
        evs.push({ offset: segStart, kind: "cue", text: word, vol: 0.78, label: `breath-${k}-${ph}` });
        let lastCueAt = segStart;
        for (let bt = 2; bt <= beats; bt++) {
          const at = segStart + (bt - 1) * (dur / beats);
          if (at - lastCueAt >= 0.8 && at < segEnd - 0.15) {
            lastCueAt = at;
            evs.push({ offset: at, kind: "cue", text: String(bt), vol: 0.70, label: `breath-${k}-${ph}-${bt}` });
          }
        }
      }
      cur = segEnd;
    }
    const ok = await AudioClock.runTimeline(c, gen, evs, cur, (el) => {
      const seg = segs.find((s) => el >= s.start && el <= s.end) || segs[segs.length - 1];
      if (seg) {
        if (c.run.phase !== seg.ph) { c.run.phase = seg.ph; setBreath(seg.ph, seg.dur); }
        c.run.left = Math.max(0, seg.end - el);
      }
      renderGuideLive();
    });
    if (!ok) { setBreath(null, 0); return false; }
    if (k < cycles) {
      setBreath(null, 0);
      if (!sleepSilent && c.sayEvery && t.betweenRounds) await say(c, t.betweenRounds);
      if (S.cook !== c || S.gen !== gen || c.skip) return false;
      if (!(await holdFor(350, c, gen))) return false;
    }
  }
  setBreath(null, 0);
  if (!sleepSilent) await say(c, t.rounds(cycles));
  return true;
}

/** Build smooth counting cues for a hold/timer: <=10s counts every 2s (1,3,5...); >10s gives halfway + soft 5..1. */
function buildHoldCues(dur, t, silent) {
  const evs = [];
  if (silent) return evs;
  if (dur <= 10) {
    for (let s = 1; s <= dur; s += 2) {
      evs.push({ offset: Math.max(0, s - 1), kind: "cue", text: String(s), vol: 0.72, label: `hold-step-${s}` });
    }
  } else {
    const half = Math.floor(dur / 2);
    if (dur >= 14 && half > 5) {
      evs.push({ offset: half, kind: "cue", text: t.halfway, vol: 0.76, label: "hold-halfway" });
    }
    for (let s = 5; s >= 1; s--) {
      if (dur - s > 0) evs.push({ offset: dur - s, kind: "cue", text: String(s), vol: 0.70, label: `hold-end-${s}` });
    }
  }
  return evs;
}

async function runHold(c, gen, it) {
  const p = it.plan, t = kt();
  const sides = p.sides || 1;
  const dur = p.hold || it.seconds || 30;
  const pageCue = norm(it.text || "");
  const hasPageSets = !!(p.sets || p.reps);
  const isWorkout = c.kind === "workout";
  const sleepSilent = c.kind === "sleep" && !!c.sleepEnd;
  if (!sleepSilent) {
    prefetchCues([t.readyGo, t.timeUpWord, t.halfway, "5", "4", "3", "2", "1", "3", "7", "9"]);
  }
  for (let side = 1; side <= sides; side++) {
    if (side > 1 && !sleepSilent) await say(c, t.sides);
    if (!pageCue && !sleepSilent) await say(c, t.ui.suggestedHoldCue);
    if (S.cook !== c || S.gen !== gen || c.skip) return false;
    c.run = {
      type: "hold", side, sides, left: dur, total: dur, startedEffort: false,
      instruction: pageCue || t.ui.suggestedHoldCue,
      suggested: isWorkout && !hasPageSets ? t.ui.suggestedWorkout : "",
      nextLine: nextStepHint(c),
    };
    render();
    if (isWorkout) {
      await say(c, dur > 10 ? `${spoken(dur)}. ${t.readyGo}` : t.readyGo);
      if (S.cook !== c || S.gen !== gen || c.skip) return false;
      c.run.startedEffort = true;
      AudioClock.scheduleBellAt(AudioClock.nowSec(), 0.12, "hold-start");
    } else {
      c.run.startedEffort = true;
    }
    const evs = buildHoldCues(dur, t, sleepSilent);
    const ok = await AudioClock.runTimeline(c, gen, evs, dur, (_el, left) => {
      c.run.left = left;
      renderGuideLive();
    });
    if (!ok) return false;
    if (isWorkout) {
      AudioClock.scheduleBellAt(AudioClock.nowSec(), 0.12, "hold-done");
      await say(c, t.timeUpWord);
    }
  }
  const nxt = nextStepHint(c);
  if (nxt && !sleepSilent) await say(c, t.ui.nextUp(nxt));
  return true;
}

async function runQuiet(c, gen, seconds, isDefault) {
  c.run = { type: "quiet", left: seconds, total: seconds, isDefault };
  render();
  return holdFor(seconds * 1000, c, gen, (left) => { c.run.left = left / 1000; renderGuideLive(); });
}

async function finishCalm(c, gen) {
  const t = kt();
  c.run = { type: "end" };
  if (c.kind === "meditation") tone("bell");
  if (c.kind === "sleep" && c.sleepEnd) { c.status = t.last; render(); return; }
  await say(c, c.kind === "sleep" ? t.sleepEnd : t.calmEnd);
  if (S.cook !== c || S.gen !== gen) return;
  c.status = t.last;
  render();
}

// the orb (and the circle in the card) breathe with you
function setBreath(phase, seconds) {
  const scale = phase === "in" || phase === "hold" ? 1.22 : 1;
  bar.style.setProperty("--breath-dur", `${MOTION_OK() ? Math.max(0.2, seconds) : 0}s`);
  bar.dataset.breath = phase || "";
  bar.style.setProperty("--breath-scale", String(phase ? scale : 1));
  const circle = cardEl.querySelector(".breath-circle");
  if (circle) {
    circle.style.setProperty("--breath-dur", `${MOTION_OK() ? Math.max(0.2, seconds) : 0}s`);
    circle.dataset.phase = phase || "";
  }
}

// sleep: a timer that fades the voice out, and a quiet screen
let sleepWatch = null;
function startSleepWatch() {
  clearInterval(sleepWatch);
  sleepWatch = setInterval(() => {
    const c = S.cook;
    if (!c || c.kind !== "sleep" || !c.sleepEnd) { clearInterval(sleepWatch); return; }
    const left = c.sleepEnd - Date.now();
    if (left <= 30000 && left > 0) {
      const f = left / 30000;
      c.volume = Math.max(0.05, f * 0.6);
      audio.volume = c.volume;
      SleepSound.setVolume(c.soundVol || S.sleepSoundVol, f);
    }
    if (left <= 0) { clearInterval(sleepWatch); SleepSound.stop(); exitCook(true); }
    renderGuideLive();
  }, 1000);
}
const SLEEP_STEPS = [15, 30, 45, 0];
function cycleSleepTimer() {
  const c = S.cook;
  if (!c) return;
  const now = c.sleepEnd ? Math.round((c.sleepEnd - Date.now()) / 60000) : 0;
  const next = SLEEP_STEPS.find((m) => m > now + 1) ?? 0;
  c.sleepEnd = next ? Date.now() + next * 60000 : 0;
  if (next) startSleepWatch();
  render();
}

let cookTimerSeq = 0;
let cookTick = null;
let cookPulse = null;
function cookStepName(c, stepIdx) {
  const it = c && c.items[stepIdx != null ? stepIdx : c.i];
  if (!it || it.ing) return `Pan ${(c && c.timers ? c.timers.length : 0) + 1}`;
  const words = norm(it.text).replace(/[,.;:!?।].*$/, "").split(/\s+/).slice(0, 4);
  while (words.length > 2 && /^(?:in|on|for|of|with|the|a|an|to|and|or|at|by|from|into)$/i.test(words[words.length - 1])) words.pop();
  const label = words.join(" ");
  return label ? label.slice(0, 32) : `Step ${stepIdx != null ? stepIdx : c.i}`;
}
function syncPrimaryTimer(c) {
  if (!c) return;
  c.timer = c.timers.find((x) => !x.done) || c.timers[0] || null;
}
function armCookPulse() {
  if (cookPulse) { try { cookPulse.onended = null; cookPulse.stop(); cookPulse.disconnect(); } catch (_) { /* fine */ } cookPulse = null; }
  const c = S.cook;
  if (!c || !c.timers.some((x) => !x.done && !x.paused)) return;
  const ctx = AudioClock.ctx();
  if (!ctx || ctx.state !== "running") return;
  cookPulse = AudioClock.silentPulse(ctx, 2.5);
  if (cookPulse) {
    cookPulse.onended = () => { cookPulse = null; tickCook(); armCookPulse(); };
  }
}
function startCookTimer(seconds, check, step, name) {
  const c = S.cook;
  if (!c) return null;
  const secs = Math.min(7200, Math.max(5, Math.round(seconds)));
  const id = `t${++cookTimerSeq}`;
  const label = name || cookStepName(c, step != null ? step : c.i);
  const tm = { id, name: label, endCtx: AudioClock.nowSec() + secs, total: secs, left: secs, check: check || "", step: step != null ? step : c.i, paused: false, done: false };
  c.timers.push(tm);
  if (c.timers.length > 6) c.timers.shift();  // bounded to 6 pans
  syncPrimaryTimer(c);
  if (!cookTick) cookTick = setInterval(tickCook, 250);
  armCookPulse();
  tickCook();
  render();
  return tm;
}
function stopCookTimer() {
  clearInterval(cookTick); cookTick = null;
  if (cookPulse) { try { cookPulse.onended = null; cookPulse.stop(); cookPulse.disconnect(); } catch (_) { /* fine */ } cookPulse = null; }
}
function pauseCookTimer(id) {
  const c = S.cook;
  if (!c) return null;
  const tm = id ? c.timers.find((x) => x.id === id) : (c.timers.find((x) => !x.done && !x.paused) || null);
  if (!tm || tm.done || tm.paused) return null;
  tm.left = Math.max(0, Math.round(tm.endCtx - AudioClock.nowSec()));
  tm.paused = true;
  render();
  return tm;
}
function resumeCookTimer(id) {
  const c = S.cook;
  if (!c) return null;
  const tm = id ? c.timers.find((x) => x.id === id) : (c.timers.find((x) => !x.done && x.paused) || null);
  if (!tm || tm.done || !tm.paused) return null;
  tm.endCtx = AudioClock.nowSec() + Math.max(1, tm.left);
  tm.paused = false;
  if (!cookTick) cookTick = setInterval(tickCook, 250);
  armCookPulse();
  render();
  return tm;
}
function addMinuteToTimer(id) {
  const c = S.cook;
  if (!c) return null;
  let tm = id ? c.timers.find((x) => x.id === id) : (c.timers.find((x) => !x.done) || c.timers[c.timers.length - 1] || null);
  if (!tm) return startCookTimer(60, "", c.i);
  if (tm.done) {
    tm.done = false; tm.paused = false; tm.total = 60; tm.left = 60; tm.endCtx = AudioClock.nowSec() + 60;
  } else if (tm.paused) {
    tm.left += 60; tm.total += 60;
  } else {
    tm.endCtx += 60; tm.total += 60; tm.left = Math.max(0, Math.round(tm.endCtx - AudioClock.nowSec()));
  }
  syncPrimaryTimer(c);
  if (!cookTick) cookTick = setInterval(tickCook, 250);
  armCookPulse();
  render();
  return tm;
}
function removeCookTimer(id) {
  const c = S.cook;
  if (!c) return;
  c.timers = c.timers.filter((x) => x.id !== id);
  syncPrimaryTimer(c);
  if (!c.timers.some((x) => !x.done)) stopCookTimer();
  render();
}
function tickCook() {
  const c = S.cook;
  if (!c || !c.timers.length) { stopCookTimer(); return; }
  const now = AudioClock.nowSec();
  let anyRunning = false;
  for (const tm of c.timers) {
    if (tm.done) continue;
    if (tm.paused) continue;
    anyRunning = true;
    const left = Math.max(0, Math.round(tm.endCtx - now));
    tm.left = left;
    if (left === 0) {
      tm.done = true;
      syncPrimaryTimer(c);
      render();
      timeUp(tm);
    }
  }
  renderTimer();
  if (!anyRunning && !c.timers.some((x) => !x.done && !x.paused)) stopCookTimer();
}
async function timeUp(t) {
  chime();
  const c = S.cook;
  if (!c) return;
  const prefix = c.timers.length > 1 && t.name ? `${t.name}: ` : "";
  await say(c, `${prefix}${kt().up(spoken(t.total), t.check)}`);
  if (S.cook === c) { c.status = kt().more; render(); }
}
function chime() {
  AudioClock.scheduleBellAt(AudioClock.nowSec(), 0.12, "cook-timer-done");
}

/** Rule-based cook Q&A + cook-controlled multi-pan timers (no AI; quotes ONLY the recipe page's own words). */
function cookRecipeSentences() {
  const out = [];
  if (S.plan && S.plan.blocks) {
    for (const b of S.plan.blocks) for (const s of b.sents || []) if (s.text) out.push(norm(s.text));
  }
  if (S.plan && S.plan.cook) {
    for (const ing of S.plan.cook.ingredients || []) out.push(norm(ing));
    for (const st of S.plan.cook.steps || []) for (const s of splitSentences(st.text || "")) out.push(norm(s));
  }
  return out;
}
function cleanQueryTerm(raw) {
  return norm(raw || "").toLowerCase()
    .replace(/[?!.।]+$/g, "")
    .replace(/\b(?:do i need|should i use|is needed|are needed|goes in|in this|for this|please)\b/g, "")
    .replace(/^(?:of|the|a|an)\s+/g, "")
    .trim();
}
function answerCookQuestion(raw) {
  const c = S.cook;
  if (!c) return false;
  const t = kt();
  const q = norm(raw || "");
  if (!q) return false;
  const low = q.toLowerCase();
  const reply = (text) => {
    c.answer = text;
    render();
    speakLine(text, S.plan.lang, "say");
    return true;
  };

  // 1. Cook-controlled timers: two timers / set timer / pause / resume / add a minute
  if (/\b(?:two|2)\s+timers?\b|second\s+timer|दो\s+टाइमर|दोन\s+टायमर/i.test(low)) {
    const durM = /(\d+(?:\.\d+)?)\s*(min(?:ute)?s?|sec(?:ond)?s?)/i.exec(low);
    const secs = durM ? Math.round(parseFloat(durM[1]) * (/min/i.test(durM[2]) ? 60 : 1)) : 120;
    if (!c.timers.length) startCookTimer(secs, "", c.i, cookStepName(c, c.i));
    const nextIdx = Math.min(c.items.length - 1, c.i + 1);
    const secondName = nextIdx !== c.i ? cookStepName(c, nextIdx) : `Pan ${c.timers.length + 1}`;
    startCookTimer(secs, "", nextIdx, secondName);
    return reply(`${c.timers.length} timers running: ${c.timers.map((x) => `${x.name} (${spoken(x.left)})`).join(", ")}.`);
  }
  const setM = /(?:set|start|add|put)\s+(?:a\s+|an\s+)?(?:([a-z]+)\s+)?timer(?:\s+for)?\s+(\d+(?:\.\d+)?)\s*(min(?:ute)?s?|sec(?:ond)?s?|m|s)\b/i.exec(low)
    || /\b(\d+(?:\.\d+)?)\s*(min(?:ute)?s?|sec(?:ond)?s?)\s+timer\b/i.exec(low);
  if (setM) {
    const hasName = setM.length === 4;
    const label = hasName && setM[1] && !/^(?:for|of|another|second|new)$/.test(setM[1]) ? setM[1] : cookStepName(c, c.i);
    const num = parseFloat(hasName ? setM[2] : setM[1]);
    const unit = (hasName ? setM[3] : setM[2]).toLowerCase();
    const secs = Math.round(num * (unit.startsWith("m") ? 60 : 1));
    const tm = startCookTimer(secs, "", c.i, label);
    return reply(tm ? `${tm.name}: ${t.started(spoken(tm.total))}` : t.none);
  }
  if (/\bpause(?:\s+the)?\s+timer\b|टाइमर\s*रोक|टायमर\s*थांब/i.test(low)) {
    const tm = pauseCookTimer();
    return reply(tm ? `${tm.name}: ${t.timerPaused}` : t.none);
  }
  if (/\b(?:resume|unpause|continue|restart)(?:\s+the)?\s+timer\b|टाइमर\s*चालू|टायमर\s*सुरू/i.test(low)) {
    const tm = resumeCookTimer();
    return reply(tm ? `${tm.name}: ${t.timerResumed}` : t.none);
  }
  if (/\b(?:add\s+(?:a|one|1)\s+min(?:ute)?|one\s+more\s+min(?:ute)?|\+1\s*min)\b|एक\s*मिनट\s*और|आणखी\s*एक\s*मिनिट/i.test(low)) {
    addMinuteToTimer();
    return reply(t.added);
  }

  // 2. "how long left?"
  if (/\b(?:how\s+long\s+left|time\s+left|how\s+much\s+time)\b|कितना\s*समय|किती\s*वेळ/i.test(low)) {
    const active = c.timers.filter((x) => !x.done);
    if (!active.length) return reply(t.none);
    const parts = active.map((x) => `${x.name}: ${t.left(spoken(x.left))}${x.paused ? ` (${t.ui.paused})` : ""}`);
    return reply(parts.join(" "));
  }

  // 3. "what's next?"
  if (/\b(?:what(?:'s| is)\s+next|next\s+step)\b|आगे\s*क्या|पुढे\s*काय/i.test(low)) {
    return reply(c.i + 1 < c.items.length ? c.items[c.i + 1].text : t.last);
  }

  // 4. "what did you say?"
  if (/\b(?:what\s+did\s+you\s+say|say\s+that\s+again|pardon)\b|क्या\s*कहा|काय\s*म्हणालात/i.test(low)) {
    return reply(c.items[c.i].text);
  }

  // 5. "what can I use instead of <x>?" / "missing <x>" / "substitute for <x>"
  const subM = /(?:instead\s+of|substitute\s+for|replace|swap(?:\s+out)?|missing|don't\s+have|no)\s+(.+)/i.exec(low);
  if (subM) {
    const term = cleanQueryTerm(subM[1]);
    if (term) {
      const sents = cookRecipeSentences();
      const subRe = /\b(?:instead|substitute|replace|or use|alternative|swap|can use)\b|बदले|ऐवजी/i;
      const hit = sents.find((s) => s.toLowerCase().includes(term) && subRe.test(s));
      if (hit) return reply(hit);
    }
    return reply(t.noGuess);
  }

  // 6. "how much <ingredient>?"
  const amtM = /(?:how\s+much|how\s+many|quantity\s+of|amount\s+of|कितना|कितनी|किती)\s+(.+)/i.exec(low);
  if (amtM) {
    const term = cleanQueryTerm(amtM[1]);
    const ings = (S.plan && S.plan.cook && S.plan.cook.ingredients) || [];
    if (term) {
      const stem = term.length > 4 && term.endsWith("s") ? term.slice(0, -1) : term;
      const hits = ings.filter((line) => {
        const l = line.toLowerCase();
        return l.includes(term) || l.includes(stem);
      });
      if (hits.length) return reply(hits.join("; ") + ".");
    }
    return reply(t.noGuess);
  }

  // 7. Generic recipe lookup (only if the question mentions an ingredient verbatim)
  const ings = (S.plan && S.plan.cook && S.plan.cook.ingredients) || [];
  const words = low.split(/\s+/).filter((w) => w.length >= 4 && !/^(?:what|when|where|with|have|that|this|from|about|recipe|step)$/.test(w));
  if (words.length) {
    const hit = ings.find((line) => words.some((w) => line.toLowerCase().includes(w)));
    if (hit) return reply(hit);
  }
  return reply(t.noGuess);
}

/** Suggestion chips: what you can ask while cooking. Answers come only from the recipe (answerCookQuestion). */
function cookIngredientWord(c, avoid) {
  const ings = (S.plan && S.plan.cook && S.plan.cook.ingredients) || [];
  const words = ings.map((x) => norm(String(x)).toLowerCase()
    .replace(/\([^)]*\)/g, " ").replace(/^[\d\s½¼¾/.,-]+/, "")
    .replace(/^(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|grams?|g|kg|ml|l|litres?|liters?|pinch|handful|cloves?|medium|large|small|a|an|of)\b\s*/g, "")
    .replace(/^(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|grams?|g|kg|ml|of)\b\s*/g, "")
    .split(/[,;(]/)[0].split(/\s+(?:and|or|to taste|for|as needed)\b/)[0].trim()).filter((w) => w && w.length <= 24 && w !== avoid);
  return words.find((w) => /\bsalt\b/.test(w)) || words[0] || "";
}
const CHIP_WORDS = {
  en: { much: (x) => `How much ${x}?`, next: "What’s next?", timer: "Set a timer for 5 minutes", repeat: "Repeat that", instead: (x) => `What can I use instead of ${x}?`, label: "You can ask" },
  hi: { much: (x) => `${x} कितना?`, next: "आगे क्या है?", timer: "5 मिनट का टाइमर", repeat: "फिर से बोलो", instead: (x) => `${x} की जगह क्या?`, label: "आप पूछ सकते हैं" },
  mr: { much: (x) => `${x} किती?`, next: "पुढे काय?", timer: "5 मिनिटांचा टायमर", repeat: "पुन्हा सांगा", instead: (x) => `${x} ऐवजी काय?`, label: "तुम्ही विचारू शकता" },
};
function cookChips(c, lang) {
  if (!c || c.kind !== "cook") return null;
  const L = (S.plan && S.plan.lang) || "en";
  const w = CHIP_WORDS[L] || CHIP_WORDS.en;
  const a = cookIngredientWord(c, "");
  const b = cookIngredientWord(c, a) || a;
  // the question text sent to the rule engine stays English (its patterns are English); the label is the page's language
  const items = [
    a ? [w.much(a), `How much ${a}?`] : null,
    [w.next, "What's next?"],
    [w.timer, "Set a timer for 5 minutes"],
    [w.repeat, null],
    b ? [w.instead(b), `What can I use instead of ${b}?`] : null,
  ].filter(Boolean);
  return h("div", { class: "chips cook-chips", role: "group", "aria-label": w.label },
    ...items.map(([label, q]) => h("button", { class: "chip ask-chip", type: "button", lang,
      onclick: () => { if (q) answerCookQuestion(q); else { cookCommand("repeat"); render(); } } }, label)));
}

function cookCommand(cmd) {
  const c = S.cook;
  if (!c) return;
  const t = kt();
  const stop = () => { stopSound(); AudioClock.cancelAll(); setBreath(null, 0); };
  if (cmd === "next") {
    stop();
    if (c.run && c.run.type === "reps" && c.run.phase === "rest") { c.skip = true; return; }   // skip the rest, keep the set
    c.skip = true;
    c.pendingTimer = null;
    if (c.i + 1 < c.items.length) { c.i += 1; S.gen++; cookSpeak(); }
    else if (c.kind === "cook") { const n = c.items.length - (c.items[0].ing ? 1 : 0); c.status = t.recap(n, c.timers.length); c.done = true; render(); speakLine(c.status, S.plan.lang, "say"); }
    else { c.status = t.last; speakLine(t.last, S.plan.lang, "say"); }
  } else if (cmd === "back") { stop(); c.skip = true; c.pendingTimer = null; if (c.i > 0) c.i -= 1; S.gen++; cookSpeak(); }
  else if (cmd === "repeat") { stop(); c.skip = true; S.gen++; cookSpeak(); }
  else if (cmd === "wait") { stopSound(); AudioClock.stopActiveCues(); AudioClock.ensureBed(false); Ambience.stop(); c.paused = true; c.speaking = false; c.status = t.waiting; updateMedia(); }
  else if (cmd === "go" && !c.paused && c.kind === "cook" && c.pendingTimer === c.i && c.items[c.i]) {
    const it = c.items[c.i];
    c.pendingTimer = null;
    startCookTimer(it.seconds, it.check, c.i, cookStepName(c, c.i));
    speakLine(t.started(spoken(it.seconds)), S.plan.lang, "say");
    render();
  }
  else if (cmd === "go") { if (c.paused) { c.paused = false; c.status = ""; AudioClock.ctx(); if (S.keepLocked) AudioClock.ensureBed(true); if (c.sound && c.sound !== "off") Ambience.start(c.sound, c.soundVol, c.kind); updateMedia(); if (!c.run) cookSpeak(); } }
  else if (cmd === "slower") { adjustPace(c, c.run && c.run.type === "quiet" ? "quiet" : "speed", c.run && c.run.type === "quiet" ? 1 : 1); cue(t.slower); }
  else if (cmd === "faster") { adjustPace(c, c.run && c.run.type === "quiet" ? "quiet" : "speed", -1); cue(t.faster); }
  else if (cmd === "time") {
    stopSound();
    const active = (c.timers || []).filter((x) => !x.done);
    if (active.length) {
      const msg = active.length > 1
        ? active.map((x) => `${x.name}: ${t.left(spoken(x.left))}`).join(" ")
        : t.left(spoken(active[0].left));
      speakLine(msg, S.plan.lang, "say");
    } else {
      const left = c.run && c.run.left ? Math.ceil(c.run.left) : 0;
      speakLine(left ? t.left(spoken(left)) : t.none, S.plan.lang, "say");
    }
  } else if (cmd === "more") {
    stopSound();
    if (c.run && (c.run.type === "quiet" || c.run.type === "hold")) { c.run.left += 60; }
    else addMinuteToTimer();
    speakLine(t.added, S.plan.lang, "say");
  }
  render();
}
function exitCook(sleepy) {
  stopListening(); stopSound(); AudioClock.cancelAll(); AudioClock.ensureBed(false); SleepSound.stop(); stopCookTimer(); keepAwake(false); clearMarks(); setBreath(null, 0);
  clearInterval(sleepWatch);
  if (S.cook) S.cook.skip = true;
  S.gen++;
  S.cook = null;
  updateMedia();
  if (sleepy) { S.phase = "rest"; S.panel = null; render(); return; }
  S.phase = "asking"; S.panel = "confirm"; S.panelKey = "";
  render();
}

let wakeLock = null;
async function keepAwake(on) {
  try {
    if (on && "wakeLock" in navigator && !wakeLock) { wakeLock = await navigator.wakeLock.request("screen"); wakeLock.addEventListener("release", () => { wakeLock = null; }); }
    if (!on && wakeLock) { await wakeLock.release(); wakeLock = null; }
  } catch (_) { /* the screen may sleep; the guide still works */ }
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
  ["slower", /\b(slower|slow down|more slowly)\b|धीरे|हळू/],
  ["faster", /\b(faster|speed up|quicker)\b|तेज़|तेज|जलद/],
  ["next", /\b(next|done|go on|continue|ready|okay|ok)\b|aage|agla|आगे|अगला|हो गया|पुढे|पुढचं|झालं/],
  ["go", /\b(go|start|resume|carry on)\b|चलो|शुरू|सुरू/],
];
const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
const hasRecognition = () => !!Rec;
let rec = null, recRestarts = 0, recWindow = 0;
// Echo guard, part 2: the mic also hears our own short lines ("Get ready", "रुकिए"). Remember what was said
// lately and ignore a result that is only an echo of it. Bounded list; one-word results need a fresh, short match.
const said = [];
const normSaid = (x) => String(x || "").toLowerCase().replace(/[.!?।,“”"':;]+/g, " ").replace(/\s+/g, " ").trim();
function noteSaid(text) { said.push({ t: normSaid(text), at: Date.now() }); if (said.length > 12) said.shift(); }
function isEcho(heard) {
  const h = normSaid(heard), now = Date.now();
  if (!h) return false;
  const one = !h.includes(" ");
  return said.some((x) => one
    ? now - x.at < 3000 && x.t.split(" ").length <= 3 && x.t.split(" ").includes(h)
    : now - x.at < 4000 + x.t.length * 80 && x.t.includes(h));
}
function matchCommand(heard) {
  const t = heard.toLowerCase().trim().replace(/[.!?।]+$/, "");
  for (const [cmd, re] of COMMANDS) if (re.test(t)) return cmd;
  return null;
}
// Voice input (FIX_ROUND_3 C). States: off → starting → listening → (heard) → listening …; errors say what happened, why,
// and what next. "Listening" shows only once the browser confirms the mic is open (onstart), live words show as they're
// heard, an unrecognised phrase says what to say instead, and browsers without speech recognition get the typed box.
const MIC_WORDS = {
  en: { starting: "Opening the microphone…", listening: "Listening", say: "Say next, wait, repeat or back.", unknown: (h) => `Heard “${h}”. Say next, wait, repeat or back.`,
        blocked: "The microphone is blocked, so voice commands are off. Allow it from the lock icon in the address bar, or use the buttons.",
        nomic: "No microphone was found, so voice commands are off. Use the buttons or type instead.",
        network: "Voice commands need the internet (your browser's speech service turns words into text). Use the buttons for now.",
        unsupported: "This browser can't hear voice commands. Use the buttons, or type your question in the box. Chrome and Edge can listen.",
        tired: "Voice commands paused after a quiet minute. Tap the microphone to listen again.",
        why: "Sutradhar listens for short commands like “next”. Your browser's speech service turns them into text; Sutradhar keeps nothing." },
  hi: { starting: "माइक्रोफ़ोन खुल रहा है…", listening: "सुन रहा हूँ", say: "बोलिए: आगे, रुको, फिर से, पीछे।", unknown: (h) => `सुना: “${h}”। बोलिए: आगे, रुको, फिर से, पीछे।`,
        blocked: "माइक्रोफ़ोन बंद है, इसलिए आवाज़ से चलाना बंद है। पता-पट्टी के ताले वाले चिह्न से अनुमति दीजिए, या बटन दबाइए।",
        nomic: "कोई माइक्रोफ़ोन नहीं मिला। बटन दबाइए या लिखिए।",
        network: "आवाज़ से चलाने के लिए इंटरनेट चाहिए। अभी बटन दबाइए।",
        unsupported: "यह ब्राउज़र आवाज़ नहीं सुन सकता। बटन दबाइए या लिखिए। Chrome और Edge सुन सकते हैं।",
        tired: "एक मिनट की चुप्पी के बाद सुनना रुका। फिर से सुनने के लिए माइक दबाइए।",
        why: "सूत्रधार “आगे” जैसे छोटे आदेश सुनता है। आपका ब्राउज़र उन्हें शब्दों में बदलता है; सूत्रधार कुछ नहीं रखता।" },
  mr: { starting: "मायक्रोफोन सुरू होत आहे…", listening: "ऐकत आहे", say: "बोला: पुढे, थांबा, पुन्हा, मागे.", unknown: (h) => `ऐकले: “${h}”. बोला: पुढे, थांबा, पुन्हा, मागे.`,
        blocked: "मायक्रोफोन बंद आहे, म्हणून आवाजाने चालवणे बंद आहे. पत्त्याच्या पट्टीतील कुलूप चिन्हातून परवानगी द्या, किंवा बटणे वापरा.",
        nomic: "मायक्रोफोन सापडला नाही. बटणे वापरा किंवा लिहा.",
        network: "आवाजाने चालवण्यासाठी इंटरनेट लागते. आत्ता बटणे वापरा.",
        unsupported: "हा ब्राउझर आवाज ऐकू शकत नाही. बटणे वापरा किंवा लिहा. Chrome आणि Edge ऐकू शकतात.",
        tired: "एक मिनिट शांततेनंतर ऐकणे थांबले. पुन्हा ऐकण्यासाठी माइक दाबा.",
        why: "सूत्रधार “पुढे” सारख्या छोट्या आज्ञा ऐकतो. तुमचा ब्राउझर त्यांचे शब्द करतो; सूत्रधार काहीही ठेवत नाही." },
};
const mw = () => MIC_WORDS[(S.plan && S.plan.lang) || "en"] || MIC_WORDS.en;
let heardTimer = null;
function showHeard(text, final) {
  S.heardLive = String(text || "").slice(0, 80);
  S.heardFinal = !!final;
  S.heardAt = Date.now();
  if (final) S.heard = S.heardLive.slice(0, 60);
  renderCaption();
  if (S.phase === "cook") renderGuideLive();
  clearTimeout(heardTimer);
  heardTimer = setTimeout(() => { S.heardLive = ""; renderCaption(); }, 3500);
}
function startListening() {
  if (!S.plan) return;
  if (!Rec) { S.micState = "unsupported"; S.listening = false; notify("info", mw().unsupported); return; }
  if (rec) { try { rec.onend = null; rec.abort(); } catch (_) { /* stopped */ } }
  rec = new Rec();
  rec.lang = BCP[S.plan.lang] || "en-IN";
  rec.continuous = true;
  rec.interimResults = true;                    // live words while the person speaks
  rec.maxAlternatives = 1;
  S.listening = true; S.micState = "starting";
  if (!S.toldMicWhy) { S.toldMicWhy = true; savePrefs(); notify("info", mw().why); }
  rec.onstart = () => { S.micState = "listening"; recNoSpeech = 0; render(); };
  rec.onresult = (ev) => {
    let interim = "", final = "";
    for (let i = ev.resultIndex || 0; i < ev.results.length; i++) {
      const r = ev.results[i];
      const t = r && r[0] ? r[0].transcript : "";
      if (r.isFinal) final += t; else interim += t;
    }
    if (interim.trim()) showHeard(interim.trim(), false);
    const heard = final.trim();
    if (!heard) return;
    recNoSpeech = 0;
    const cmd = matchCommand(heard);
    const words = heard.split(/\s+/).length;
    // Echo guard: the microphone also hears the narrator. Only short commands count while it speaks.
    const speaking = !audio.paused || (hasBrowserVoice() && speechSynthesis.speaking);
    const echo = (speaking && words > 4) || isEcho(heard);
    if (echo) { render(); return; }
    showHeard(heard, true);
    const before = JSON.stringify([S.phase, S.panel, S.idx, S.playing, S.cook && S.cook.i, S.cook && S.cook.paused, S.cook && S.cook.answer]);
    onVoice(cmd, heard);
    const after = JSON.stringify([S.phase, S.panel, S.idx, S.playing, S.cook && S.cook.i, S.cook && S.cook.paused, S.cook && S.cook.answer]);
    if (before === after && !cmd) showHeard(mw().unknown(heard.slice(0, 40)), true);   // never a silent miss
  };
  rec.onerror = (ev) => {
    const e = ev && ev.error;
    if (e === "no-speech" || e === "aborted") return;                      // quiet room: onend restarts
    S.listening = false; S.micState = "error";
    if (e === "not-allowed" || e === "service-not-allowed") { S.mic = false; notify("info", mw().blocked); }
    else if (e === "audio-capture") notify("info", mw().nomic);
    else if (e === "network") notify("info", mw().network);
    else notify("info", `${mw().nomic} (${String(e || "unknown").slice(0, 30)})`);
    render();
  };
  rec.onend = () => {
    if (!S.listening) { S.micState = S.micState === "error" ? "error" : "off"; render(); return; }
    const now = Date.now();
    if (now - recWindow > 60000) { recWindow = now; recRestarts = 0; }
    if (++recRestarts > 20) { S.listening = false; S.micState = "off"; notify("info", mw().tired); render(); return; }   // bounded restarts
    S.micState = "starting";
    setTimeout(() => { try { if (S.listening && rec) rec.start(); } catch (_) { /* already started */ } }, 250);
  };
  try { rec.start(); S.mic = true; savePrefs(); }
  catch (_) { S.listening = false; S.micState = "error"; notify("info", mw().nomic); }
  render();
}
let recNoSpeech = 0;
function stopListening() {
  S.listening = false; S.micState = "off";
  if (rec) { try { rec.onend = null; rec.abort(); } catch (_) { /* stopped */ } rec = null; }
}
function onVoice(cmd, heard) {
  if (S.phase === "cook") {
    const low = (heard || "").toLowerCase();
    if (S.cook && S.cook.kind === "cook" && (
      /\b(?:how\s+much|how\s+many|instead\s+of|substitute|missing|what(?:'s| is)\s+next|what\s+did\s+you\s+say|how\s+long|set\s+a?\s*.*timer|two\s+timers|2\s+timers|pause\s+(?:the\s+)?timer|resume\s+(?:the\s+)?timer)\b|कितना|किती|बदले|ऐवजी|टाइमर|टायमर/i.test(low)
    )) {
      answerCookQuestion(heard);
      return;
    }
    const resume = /\b(continue|resume|carry on|ready|ok|okay|yes)\b|चलो|जारी|सुरू/.test(low);
    let c2 = cmd === "yes" ? "next" : cmd;
    if (S.cook && S.cook.paused && (cmd === "yes" || (cmd === "next" && resume))) c2 = "go";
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
function lockHelpInfo() {
  const ua = navigator.userAgent || "";
  const isAndroid = /android/i.test(ua);
  const isIOS = /iphone|ipad|ipod/i.test(ua);
  const lang = pageLang();
  const url = isAndroid
    ? "https://support.google.com/android/answer/7664692"
    : isIOS
      ? "https://support.apple.com/en-us/118430"
      : "https://support.google.com/chrome/answer/12929150";
  if (lang === "hi") {
    return {
      title: "स्क्रीन बंद होने पर सुनते रहें",
      body: "स्क्रीन बंद होने पर सुनते रहने के लिए: यह टैब खुला रखें; अगर आपका फ़ोन इसे रोक दे, तो Chrome के लिए बैटरी सेवर बंद करें।",
      fallback: "फ़ोन की अपनी आवाज़ स्क्रीन लॉक होने पर रुक जाती है, इसलिए हम इसे केवल अंतिम विकल्प के रूप में उपयोग करते हैं।",
      appNote: "आने वाला Android ऐप यह अपने आप सँभालेगा।",
      btn: isAndroid ? "Chrome बैटरी सहायता" : isIOS ? "Safari ऑडियो सहायता" : "Chrome सहायता",
      gotIt: "समझ गया",
      url,
    };
  }
  if (lang === "mr") {
    return {
      title: "स्क्रीन बंद असताना ऐकत राहा",
      body: "स्क्रीन बंद असताना ऐकत राहण्यासाठी: हा टॅब उघडा ठेवा; फोनने थांबवल्यास Chrome साठी बॅटरी सेव्हर बंद करा.",
      fallback: "स्क्रीन लॉक झाल्यावर फोनचा स्वतःचा आवाज थांबतो, म्हणून आम्ही तो फक्त शेवटचा पर्याय म्हणून वापरतो.",
      appNote: "येणारे Android अ‍ॅप हे आपोआप हाताळेल.",
      btn: isAndroid ? "Chrome बॅटरी मदत" : isIOS ? "Safari ऑडिओ मदत" : "Chrome मदत",
      gotIt: "समजले",
      url,
    };
  }
  return {
    title: "Listening with the screen off",
    body: "To keep listening with the screen off: keep this tab open; if your phone stops it, turn off battery saving for Chrome.",
    fallback: "Your phone's own device voice stops when the screen locks, so we only use it as a last fallback.",
    appNote: "The Android app (coming) will handle this by itself.",
    btn: isAndroid ? "Chrome battery settings help" : isIOS ? "Safari audio help" : "Chrome background audio help",
    gotIt: "Got it",
    url,
  };
}

let lastMediaKey = "";
function updateMedia() {
  if (!("mediaSession" in navigator)) return;
  try {
    if (!S.plan || (S.phase !== "reading" && S.phase !== "cook")) {
      navigator.mediaSession.playbackState = "none";
      lastMediaKey = "";
      return;
    }
    const baseTitle = S.plan.result.topic || S.plan.result.title || "Sutradhar";
    let title = baseTitle;
    let artist = "Sutradhar";
    if (S.phase === "cook" && S.cook) {
      const c = S.cook;
      const gs = guideStatus(c);
      title = gs ? `${KIND_LABEL[c.kind] || "Guide"} · ${gs}` : `${KIND_LABEL[c.kind] || "Guide"} · ${baseTitle}`;
      artist = `Sutradhar · Step ${c.i + 1} of ${c.items.length}`;
    } else if (S.phase === "reading" && S.plan.blocks) {
      artist = `Sutradhar · Part ${S.idx + 1} of ${S.plan.blocks.length}`;
    }
    const active = S.phase === "cook" ? !!(S.cook && !S.cook.paused) : S.playing;
    const mKey = `${title}|${artist}|${active}`;
    if (mKey !== lastMediaKey) {
      lastMediaKey = mKey;
      navigator.mediaSession.metadata = new MediaMetadata({ title, artist, album: LANG_NAME[S.plan.lang] || "" });
    }
    navigator.mediaSession.playbackState = active ? "playing" : "paused";
    if (navigator.mediaSession.setPositionState && audio.duration && isFinite(audio.duration) && audio.duration > 0) {
      navigator.mediaSession.setPositionState({
        duration: audio.duration,
        playbackRate: audio.playbackRate || 1,
        position: Math.min(audio.duration, Math.max(0, audio.currentTime || 0)),
      });
    }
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
  // Calm guides keep the orb round while the sheet is open so it can breathe with you; when minimised they use the pill so step and timer stay visible.
  const reading = S.phase === "reading" || S.phase === "turning" || (S.phase === "cook" && (S.panel !== "cook" || !(S.cook && CALM.has(S.cook.kind))));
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
      : S.phase === "cook" && S.panel !== "cook" ? kt().ui.openGuide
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
    playBtn.setAttribute("aria-label", waiting ? "Continue" : "Wait");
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

  // the orb is alive: bounces and calls attention on a first visit; afterwards only a quiet wiggle while resting
  bar.dataset.first = String(!!(S.hint && S.phase === "rest"));
  // first-run hint, More-menu hint (once when the pill first appears), or what the orb is doing right now
  const busy = S.phase === "understanding";
  const showMore = S.moreHint && S.phase === "reading" && !S.panel;
  const showFirst = S.hint && S.phase === "rest" && !S.panel;
  hintEl.hidden = !(busy || showMore || showFirst);
  const hintKey = busy ? `busy|${pageLang()}` : showMore ? "morehint" : `hint|${pageLang()}|${S.tourStep || 0}`;
  hintEl.classList.toggle("tour", showFirst && !busy && !showMore);
  if (!hintEl.hidden && hintEl.dataset.key !== hintKey) {
    hintEl.dataset.key = hintKey;
    hintEl.replaceChildren(...(busy
      ? [h("span", { class: "spinner", "aria-hidden": "true" }), h("span", { lang: pageLang() }, w.understanding)]
      : showMore
        ? [h("span", null, "Tap More for parts, restart, speed and settings."),
           h("button", { class: "ib", type: "button", "aria-label": "Dismiss", html: ICON.close, onclick: () => { clearMoreHint(); render(); } })]
        : tourNodes()));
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
  veil.hidden = !((S.cook && S.cook.kind === "sleep") || (S.preset === "night" && S.phase !== "rest"));
  syncWarmMark();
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
    const gs = guideStatus(c);
    main = gs ? `${gs} · ${norm(it.text).slice(0, 64)}` : it.text;
    sub = it.ing ? w.ingredients : `${(w.guide && w.guide[c.kind]) || ""} · ${w.step(c.i + (c.items[0].ing ? 0 : 1), steps)}`;
    const liveTimers = (c.timers || []).filter((x) => !x.done);
    if (liveTimers.length) {
      const soonest = liveTimers.reduce((a, b) => (a.left <= b.left ? a : b));
      sub += liveTimers.length > 1 ? ` · ${liveTimers.length} timers · ${fmtTime(soonest.left)}` : ` · ${fmtTime(soonest.left)}`;
    }
    if (c.paused) sub += ` · ${kt().ui.paused}`;
    if (S.panel !== "cook") captionEl.title = kt().ui.openGuide; else captionEl.title = "";
  } else if (S.plan) {
    const b = S.plan.blocks[S.idx];
    const s = b && b.sents[Math.max(0, S.sent)];
    main = S.ended ? (S.plan.next && S.auto ? w.turning : w.end) : (s ? s.text : "");
    const n = S.plan.blocks.length;
    sub = S.ended ? w.finished : w.part(S.idx + 1, n);
    if (S.focus) sub += ` · ${S.focus.note || ""}`;
    if (!S.playing && !S.ended) sub += " · Paused";
    // Always say how this page was understood and who is speaking (reviews A-F2, B-F12): "Basic" = rules, no AI.
    if (S.plan.result && S.plan.result.mode && S.plan.result.mode !== "saved") sub += ` · ${S.plan.result.mode === "smart" ? w.smart : w.basic}`;
    const vLbl = S.voice === "browser" ? "Browser voice" : (S.voiceLabel || "");
    if (vLbl) sub += ` · ${vLbl}`;
  }
  if (S.listening || S.heardLive) {
    if (S.heardLive && Date.now() - S.heardAt < 3500) sub = `${S.heardFinal ? "✓" : "…"} ${S.heardLive}`;
  }
  const key = `${main}|${sub}|${lang}`;
  if (captionEl.dataset.key === key) return;
  captionEl.dataset.key = key;
  captionEl.lang = lang;
  captionEl.replaceChildren(h("span", { class: "sub" }, sub), h("span", { class: "text" }, main));
}

function fmtTime(sec) { return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }

/** The phase word with its seconds, for the card (the rep count and set are shown on their own). */
function phaseText(c) {
  const r = c.run, t = kt();
  if (!r) return "";
  const left = Math.max(0, Math.ceil(r.left || 0));
  if (r.phase === "ready") return left > 0 ? `${t.getReady} ${left}` : t.readyGo;
  if (r.phase === "rest") return `${t.restLabel} · ${fmtTime(left)}`;
  if (r.phase === "gap") return t.nextRep;
  if (r.phase === "done") return t.wellDone(r.sets);
  const ph = r.phase === "down" ? t.down : r.phase === "up" ? t.upW : r.phase === "hold" ? t.hold : "";
  return ph ? `${ph} · ${left}` : "";
}

/** One short line for what the guide is doing right now (pill caption and screen readers). */
function guideStatus(c) {
  const r = c.run, t = kt();
  if (!r) return "";
  const left = Math.max(0, Math.ceil(r.left || 0));
  if (r.type === "reps") {
    if (r.phase === "ready") return left > 0 ? `${t.getReady} ${left}` : t.readyGo;
    if (r.phase === "rest") return `${t.restLabel} · ${fmtTime(left)} · ${t.setOf(Math.min(r.set + 1, r.sets), r.sets)}`;
    if (r.phase === "done") return t.wellDone(r.sets);
    const ph = r.phase === "down" ? t.down : r.phase === "up" ? t.upW : r.phase === "hold" ? t.hold : "";
    return `${t.repOf(r.n, r.of)}${ph ? ` · ${ph}` : ""} · ${t.setOf(r.set, r.sets)}`;
  }
  if (r.type === "breath") {
    const ph = r.phase === "in" ? t.in : r.phase === "out" ? t.out : t.hold;
    return `${ph} · ${left} · ${t.round(r.cycle, r.cycles)}`;
  }
  if (r.type === "hold") return `${t.hold} · ${fmtTime(left)}${r.sides > 1 ? ` · ${r.side}/${r.sides}` : ""}`;
  if (r.type === "quiet") return `${t.quiet} · ${fmtTime(left)}`;
  return "";
}

const RING_R = 38;
const RING_C = 2 * Math.PI * RING_R;
function makeRing(pct, centerEl, small) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "ring-svg");
  svg.setAttribute("viewBox", "0 0 88 88");
  svg.setAttribute("aria-hidden", "true");
  const track = document.createElementNS(NS, "circle");
  track.setAttribute("class", "ring-track");
  track.setAttribute("cx", "44"); track.setAttribute("cy", "44"); track.setAttribute("r", String(RING_R));
  const arc = document.createElementNS(NS, "circle");
  arc.setAttribute("class", "ring-arc");
  arc.setAttribute("cx", "44"); arc.setAttribute("cy", "44"); arc.setAttribute("r", String(RING_R));
  arc.setAttribute("stroke-dasharray", RING_C.toFixed(2));
  const clamped = Math.min(1, Math.max(0, Number(pct) || 0));
  arc.setAttribute("stroke-dashoffset", (RING_C * (1 - clamped)).toFixed(2));
  svg.append(track, arc);
  return h("div", { class: small ? "ring-wrap ring-sm" : "ring-wrap" }, svg, h("div", { class: "ring-center" }, centerEl));
}
function setRing(root, pct) {
  const arc = root && root.querySelector(".ring-arc");
  if (!arc) return;
  const clamped = Math.min(1, Math.max(0, Number(pct) || 0));
  arc.setAttribute("stroke-dashoffset", (RING_C * (1 - clamped)).toFixed(2));
}

/** Update only the moving numbers in the guide card (no rebuild, so focus stays put). */
function renderGuideLive() {
  const c = S.cook;
  if (!c) return;
  const r = c.run;
  const set = (sel, text) => { const el = cardEl.querySelector(sel); if (el && el.textContent !== text) el.textContent = text; };
  const t = kt();
  if (r && r.type === "reps") {
    set(".g-count", `${r.n || 0}`);
    set(".g-of", `/ ${r.of}`);
    set(".g-set", t.setOf(r.set, r.sets));
    set(".g-phase", phaseText(c));
    if (r.phase === "rest") {
      const pct = 1 - (r.left || 0) / Math.max(1, r.restTotal || 60);
      setRing(cardEl.querySelector(".g-panel"), pct);
    } else {
      const pct = r.startedEffort ? Math.min(1, (r.n || 0) / Math.max(1, r.of || 1)) : 0;
      setRing(cardEl.querySelector(".g-panel"), pct);
    }
  } else if (r && r.type === "breath") {
    set(".g-phase", r.phase === "in" ? t.in : r.phase === "out" ? t.out : t.hold);
    set(".g-left", String(Math.max(0, Math.ceil(r.left || 0))));
    set(".g-set", t.round(r.cycle, r.cycles));
  } else if (r && (r.type === "hold" || r.type === "quiet")) {
    set(".g-left", fmtTime(Math.max(0, Math.ceil(r.left || 0))));
    const started = r.type === "quiet" || r.startedEffort !== false;
    const pct = started ? Math.min(1, Math.max(0, 1 - (r.left || 0) / Math.max(1, r.total || 1))) : 0;
    const fill = cardEl.querySelector(".g-fill");
    if (fill) fill.style.width = `${Math.round(pct * 100)}%`;
    setRing(cardEl.querySelector(".g-panel"), pct);
  }
  if (c.kind === "sleep") set(".g-sleep", t.ui.sleep(c.sleepEnd ? Math.max(0, Math.ceil((c.sleepEnd - Date.now()) / 60000)) : 0));
  renderCaption();
  updateMedia();
}
function renderTimer() {
  const c = S.cook;
  if (!c || !c.timers || !c.timers.length) { if (S.phase === "cook") renderCaption(); return; }
  for (const tm of c.timers) {
    const el = cardEl.querySelector(`.timer[data-tid="${tm.id}"]`);
    if (!el) continue;
    const left = tm.left != null ? tm.left : tm.total;
    const pct = Math.min(1, Math.max(0, 1 - left / Math.max(1, tm.total)));
    const tEl = el.querySelector(".time");
    if (tEl) tEl.textContent = fmtTime(left);
    const fill = el.querySelector(".fill");
    if (fill) fill.style.width = `${Math.round(pct * 100)}%`;
    setRing(el, pct);
    el.dataset.done = String(!!tm.done);
    el.dataset.paused = String(!!tm.paused);
  }
  renderCaption();
}

function panelKey() {
  const p = S.panel;
  if (!p) return "";
  if (p === "confirm") return `confirm|${S.gen}|${S.listening}|${S.voice}|${S.bookmark ? S.bookmark.idx : -1}`;
  if (p === "summary") return `summary|${S.gen}|${S.summaryBusy}|${S.summary ? `${S.summary.ai ? 1 : 0}|${S.summary.upgrading ? 1 : 0}|${S.summary.summary.length}|${(S.summary.label || "").length}` : 0}`;
  if (p === "onepart") return `onepart|${S.gen}|${S.partBusy}|${S.listening}`;
  if (p === "menu") return `menu|${activeSpeedMode()}|${currentRate()}|${S.dim}|${S.auto}|${S.follow}|${S.keepLocked}|${S.soundsOn}|${currentAmbience()}|${S.look}|${S.preset}|${S.listening}|${S.focus ? 1 : 0}|${S.phase}|${S.routines.length}|${S.bookmark ? S.bookmark.idx : -1}`;
  if (p === "parts") return `parts|${S.gen}|${S.phase}|${S.idx}|${S.cook ? S.cook.i : -1}`;
  if (p === "routines") return `routines|${S.routines.length}|${S.routines.map((r) => r.id).join(",")}`;
  if (p === "help") return `help|${pageLang()}`;
  if (p === "problem") return `problem|${S.problem ? S.problem.title : ""}`;
  if (p === "cook") {
    const c = S.cook;
    if (!c) return "cook";
    const r = c.run || {};
    return `cook|${c.kind}|${c.i}|${c.speaking}|${c.paused}|${c.status}|${(c.timers || []).map((x) => `${x.id}:${x.done ? 1 : 0}:${x.paused ? 1 : 0}:${x.total}`).join(",")}|${(c.answer || "").slice(0, 60)}|${S.listening}|${S.heard}|${c.pendingTimer}|${c.done ? 1 : 0}|${S.micState}`
      + `|${r.type || ""}|${r.type === "reps" && r.phase === "rest" ? "rest" : ""}|${c.pace.scale}|${c.pace.gap}|${c.pace.quiet}|${c.sayEvery}|${r.isDefault ? 1 : 0}|${r.sides || ""}|${c.saved ? 1 : 0}|${c.sound || "off"}|${c.soundVol || 0}|${S.seenLockGuide ? 1 : 0}`;
  }
  return p;
}

function renderPanel() {
  cardEl.hidden = !S.panel;
  cardEl.dataset.panel = S.panel || "";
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
    const bm = S.bookmark && S.bookmark.idx >= 0 && S.bookmark.idx < p.blocks.length ? S.bookmark : null;
    const resumeBox = bm ? h("div", { class: "resume-box" },
      h("p", { class: "lead" }, `Continue from part ${bm.idx + 1}?`),
      h("div", { class: "row" },
        h("button", { class: "btn primary", type: "button", onclick: () => startReading(bm.idx), html: ICON.play }, "Continue"),
        h("button", { class: "btn", type: "button", onclick: () => startReading(0) }, "From the start"))) : null;
    const choices = h("div", { class: "choices" },
      bm ? null : h("button", { class: "btn primary", type: "button", lang, onclick: () => startReading(0), html: ICON.play }, w.read),
      h("button", { class: "btn", type: "button", lang, onclick: showSummary }, w.summary),
      h("button", { class: "btn", type: "button", lang, onclick: () => { S.panel = "onepart"; S.panelKey = ""; render(); focusFirst(); } }, w.onepart),
      p.cook && p.cook.steps && p.cook.steps.length ? h("button", { class: "btn guide-btn", type: "button", lang, "data-kind": p.cook.kind || "cook", onclick: startCook }, (w.guide && w.guide[p.cook.kind || "cook"]) || w.cook) : null);
    const skipped = p.result.skipped ? h("p", { class: "note", lang }, w.skip(p.result.skipped)) : null;
    const gist = smart && p.result.summary && norm(p.result.summary) !== norm(p.result.topic || "") ? h("p", { class: "lead", lang }, p.result.summary) : null;
    const foot = h("div", { class: "row end" },
      hasRecognition() ? micToggle("Answer by voice") : h("span"),
      h("button", { class: "btn quiet", type: "button", lang, onclick: stopAll }, w.notnow));
    return [chips, h("h2", { lang }, p.confirm), resumeBox, gist, skipped, choices, foot];
  },
  summary() {
    if (!S.summary) return [];
    const lang = S.summary.language && S.summary.language !== "other" ? S.summary.language : "";
    return [
      h("p", { class: "label" }, S.summary.heading || (S.summary.ai ? "Gemini's summary" : "Quick summary (no AI)")),
      h("p", { class: "lead summary-text", lang }, S.summary.summary),
      h("p", { class: "note" }, S.summary.label || "Summary by Gemini, not the page's own words."),
      h("div", { class: "choices" },
        h("button", { class: "btn primary", type: "button", onclick: () => { clearTimeout(summarySpeakTimer); startReading(0); }, html: ICON.play }, "Read the whole page"),
        h("button", { class: "btn", type: "button", onclick: () => speakLine(S.summary.summary, S.summary.language || S.plan.lang, "summary"), html: ICON.again }, "Listen again"),
        h("button", { class: "btn quiet", type: "button", onclick: () => { clearTimeout(summarySpeakTimer); stopSound(); S.panel = "confirm"; S.panelKey = ""; render(); } }, "Back")),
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
  parts() {
    const p = S.plan, c = S.cook;
    const lang = p && p.lang !== "other" ? p.lang : "";
    if (S.phase === "cook" && c) {
      const list = c.items.map((it, k) => h("button", {
        class: "item part-item", type: "button", lang, "aria-current": k === c.i ? "true" : null,
        onclick: () => { stopSound(); c.skip = true; c.i = k; S.gen++; S.panel = "cook"; S.panelKey = ""; cookSpeak(); },
      }, h("span", { class: "part-num" }, it.ing ? W().ingredients : `${k + (c.items[0].ing ? 0 : 1)}`),
         h("span", { class: "part-txt" }, norm(it.text).slice(0, 72))));
      return [
        h("div", { class: "card-head" }, h("h2", null, "Steps"),
          h("button", { class: "ib", type: "button", "aria-label": "Close", html: ICON.close, onclick: () => { S.panel = "cook"; S.panelKey = ""; render(); } })),
        h("div", { class: "parts-list" }, ...list),
      ];
    }
    if (!p) return [];
    const secs = p.sections || [];
    const list = p.blocks.map((b, bi) => {
      const preview = norm((b.parts[0] && b.parts[0].text) || b.speak || "").slice(0, 72);
      return h("button", {
        class: "item part-item", type: "button", lang, "aria-current": bi === S.idx ? "true" : null,
        onclick: () => { S.panel = null; jump(bi); },
      }, h("span", { class: "part-num" }, String(bi + 1)), h("span", { class: "part-txt" }, preview));
    });
    return [
      h("div", { class: "card-head" }, h("h2", null, "Parts"),
        h("button", { class: "ib", type: "button", "aria-label": "Close", html: ICON.close, onclick: () => { S.panel = null; render(); moreBtn.focus(); } })),
      secs.length ? h("div", { class: "row" }, ...secs.map((s, k) => h("button", { class: "chip-btn", type: "button", lang, title: s.title, onclick: () => { S.panel = null; playSection(k); } }, s.title))) : null,
      h("div", { class: "parts-list" }, ...list),
    ];
  },
  routines() {
    const list = S.routines || [];
    return [
      h("div", { class: "card-head" }, h("h2", null, "My routines"),
        h("button", { class: "ib", type: "button", "aria-label": "Close", html: ICON.close, onclick: () => { S.panel = S.phase === "cook" ? "cook" : null; render(); } })),
      list.length
        ? h("div", { class: "parts-list" }, ...list.map((r) => h("div", { class: "routine-row" },
            h("div", { class: "routine-info" },
              h("span", { class: "routine-title" }, r.title),
              h("span", { class: "note" }, `${KIND_LABEL[r.kind] || "Guide"} · ${r.items.filter((x) => !x.ing).length} steps`)),
            h("div", { class: "routine-actions" },
              h("button", { class: "btn primary small-btn", type: "button", onclick: () => startSavedRoutine(r) }, "Start"),
              h("button", { class: "btn quiet small-btn", type: "button", "aria-label": `Delete ${r.title}`, onclick: () => deleteRoutine(r.id) }, "Delete")))))
        : h("p", { class: "note" }, "No saved routines yet. Open any workout, breathing or recipe guide and tap Save this routine."),
      h("div", { class: "row end" },
        h("span", { class: "note" }, "Kept on this device only."),
        list.length ? h("button", { class: "btn quiet small-btn", type: "button", onclick: clearAllRoutines }, "Clear all") : null),
    ];
  },
  menu() {
    const item = (label, val, fn) => h("button", { class: "item", type: "button", onclick: fn }, h("span", null, label), val != null ? h("span", { class: "val" }, val) : null);
    const prevUrl = prevPageUrl();
    const inGuide = S.phase === "cook" && S.cook;
    const items = [
      S.plan && S.phase !== "rest" ? item("Read from the start", null, () => { S.panel = null; if (inGuide) { S.cook.skip = true; S.cook.i = 0; S.gen++; S.panel = "cook"; cookSpeak(); } else readEverything(); }) : null,
      S.plan && S.phase !== "rest" ? item(inGuide ? "Steps" : "Parts", inGuide ? `${S.cook.i + 1}/${S.cook.items.length}` : `${S.idx + 1}/${S.plan.blocks.length}`, () => { S.panel = "parts"; S.panelKey = ""; render(); focusFirst(); }) : null,
      S.plan && S.phase === "reading" ? item("Summary", null, () => { pause(); showSummary(); }) : null,
      S.plan && S.phase === "reading" ? item("One part", null, () => { pause(); S.phase = "asking"; S.panel = "onepart"; S.panelKey = ""; render(); focusFirst(); }) : null,
      S.plan && S.plan.next ? item("Next page", null, () => { S.panel = null; turnPage(); }) : null,
      prevUrl ? item("Previous page", null, () => { S.panel = null; goPrevPage(); }) : null,
      S.phase === "rest" ? item("Read this page", null, () => { S.panel = null; understand(); }) : null,
      S.plan && S.phase !== "rest" ? h("hr") : null,
      (() => {
        const mode = activeSpeedMode();
        const si = activeSpeedIdx(mode);
        const title = mode === "reading" ? "Speed" : `${KIND_LABEL[mode] || "Guide"} speed`;
        return h("div", { class: "menu-stepper", role: "group", "aria-label": title },
          h("div", { class: "menu-stepper-head" }, h("span", null, title), h("span", { class: "val speed-words", "aria-live": "polite" }, speedLabel(mode))),
          h("div", { class: "menu-stepper-btns" },
            h("button", { class: "ib small", type: "button", "aria-label": "Slower speed", disabled: si <= 0 || null, onclick: () => stepSpeed(-1, mode) }, "−"),
            h("span", { class: "speed-num" }, `${SPEEDS[si]}x`),
            h("button", { class: "ib small", type: "button", "aria-label": "Faster speed", disabled: si >= SPEEDS.length - 1 || null, onclick: () => stepSpeed(1, mode) }, "+")));
      })(),
      S.phase === "reading" ? item("Follow the voice on the page", S.follow ? "On" : "Off", () => { S.follow = !S.follow; S.offFollow = false; if (S.follow) markSentence(true); render(); }) : null,
      item("Look", LOOK_LABEL[S.look] || "Minimal glass", () => setLook(LOOKS[(LOOKS.indexOf(S.look) + 1) % LOOKS.length])),
      item("Preset", PRESET_LABEL[S.preset] || "Off", () => setPreset(PRESETS[(PRESETS.indexOf(S.preset) + 1) % PRESETS.length])),
      item("Keep reading when the screen locks", S.keepLocked ? "On" : "Off", () => { S.keepLocked = !S.keepLocked; if (!S.keepLocked) AudioClock.ensureBed(false); savePrefs(); render(); }),
      item("Screen-off help", null, () => { S.panel = "help"; S.panelKey = ""; render(); focusFirst(); }),
      item("Sounds", S.soundsOn ? "On" : "Off", () => { S.soundsOn = !S.soundsOn; savePrefs(); render(); }),
      item("Ambience", soundLabel(currentAmbience(inGuide ? S.cook.kind : "reading")), () => {
        const mode = inGuide ? S.cook.kind : "reading";
        const ids = SLEEP_SOUNDS.map(([id]) => id);
        const next = ids[(ids.indexOf(currentAmbience(mode)) + 1) % ids.length];
        setSleepSound(next, mode);
        announce(`${soundLabel("ambience")}: ${soundLabel(next)}`);
      }),
      item("Dim the rest of the page", S.dim ? "On" : "Off", () => { S.dim = !S.dim; savePrefs(); if (S.dim) dimClutter(); else undim(); render(); }),
      S.plan && S.plan.next ? item("Turn pages by itself", S.auto ? "On" : "Off", () => { S.auto = !S.auto; savePrefs(); render(); }) : null,
      S.plan && S.phase === "reading" ? item("Bookmark here", `Part ${S.idx + 1}`, () => { S.panel = null; saveBookmark(); render(); }) : null,
      S.bookmark ? item("Clear bookmark", `Part ${S.bookmark.idx + 1}`, () => { S.panel = null; clearBookmark(); }) : null,
      item("My routines", S.routines.length ? String(S.routines.length) : null, () => { loadRoutines().then(() => { S.panel = "routines"; S.panelKey = ""; render(); focusFirst(); }); }),
      hasRecognition() && S.phase === "reading" ? item("Hands-free commands", S.listening ? "On" : "Off", () => { if (S.listening) { stopListening(); render(); } else startListening(); }) : null,
      h("hr"),
      HOST && HOST.hide ? item("Hide on this site", null, () => { stopAll(); HOST.hide("site"); }) : null,
      HOST && HOST.hide ? item("Hide for an hour", null, () => { stopAll(); HOST.hide("hour"); }) : null,
      S.phase !== "rest" ? item("Stop reading", null, stopAll) : null,
    ];
    return [h("div", { class: "menu", role: "menu" }, ...items.filter(Boolean))];
  },
  help() {
    const info = lockHelpInfo();
    return [
      h("div", { class: "card-head" }, h("h2", { lang: pageLang() }, info.title),
        h("button", { class: "ib", type: "button", "aria-label": "Close", html: ICON.close, onclick: () => { S.panel = S.phase === "cook" ? "cook" : null; S.panelKey = ""; render(); } })),
      h("p", { class: "lead", lang: pageLang() }, info.body),
      h("p", { class: "note", lang: pageLang() }, info.fallback),
      h("p", { class: "note", lang: pageLang() }, info.appNote),
      h("div", { class: "choices" },
        h("a", { class: "btn primary", href: info.url, target: "_blank", rel: "noopener noreferrer" }, info.btn),
        h("button", { class: "btn quiet", type: "button", onclick: () => { S.seenLockGuide = true; savePrefs(); S.panel = S.phase === "cook" ? "cook" : null; S.panelKey = ""; render(); } }, info.gotIt)),
    ];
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
    const c = S.cook, w = W(), t = kt(), u = t.ui;
    if (!c) return [];
    const it = c.items[c.i];
    const r = c.run || {};
    const lang = S.plan.lang === "other" ? "" : S.plan.lang;
    const steps = c.items.length - (c.items[0].ing ? 1 : 0);
    const btn = (label, cmd, extra, aria) => h("button", { class: `btn${extra || ""}`, type: "button", "aria-label": aria || null, onclick: () => cookCommand(cmd) }, label);
    const stepper = (label, value, what, note) => h("div", { class: "pace-row" },
      h("span", { class: "pace-label" }, label),
      h("button", { class: "ib small", type: "button", "aria-label": `${u.less}: ${label}`, onclick: () => adjustPace(c, what, -1) }, "−"),
      h("span", { class: "pace-val", "aria-live": "polite" }, value),
      h("button", { class: "ib small", type: "button", "aria-label": `${u.more}: ${label}`, onclick: () => adjustPace(c, what, 1) }, "+"),
      note ? h("span", { class: "note" }, note) : null);
    const sleepSoundPanel = () => !AMBIENCE_GUIDE_MODES.has(c.kind) ? null : h("div", { class: "sleep-sound" },
      h("div", { class: "row", role: "group", "aria-label": soundLabel("ambience") },
        h("span", { class: "pace-label" }, soundLabel("ambience")),
        ...SLEEP_SOUNDS.map(([id]) => h("button", {
          class: "chip-btn", type: "button", "data-sound": id, "aria-pressed": String((c.sound || "off") === id),
          onclick: () => setSleepSound(id, c.kind),
        }, soundLabel(id)))),
      c.sound && c.sound !== "off" ? h("div", { class: "pace-row" },
        h("span", { class: "pace-label" }, soundLabel("vol")),
        h("button", { class: "ib small", type: "button", "data-vol": "down", "aria-label": `${u.less}: ${soundLabel("vol")}`, disabled: (c.soundVol || S.sleepSoundVol) <= 0.2 || null, onclick: () => stepSleepSoundVol(-1) }, "−"),
        h("span", { class: "pace-val", "aria-live": "polite" }, `${Math.round((c.soundVol || S.sleepSoundVol) * 100)}%`),
        h("button", { class: "ib small", type: "button", "data-vol": "up", "aria-label": `${u.more}: ${soundLabel("vol")}`, disabled: (c.soundVol || S.sleepSoundVol) >= 1 || null, onclick: () => stepSleepSoundVol(1) }, "+")) : null);
    const sleepBtn = () => c.kind !== "sleep" ? null : h("button", { class: "btn quiet", type: "button", onclick: cycleSleepTimer }, h("span", { class: "g-sleep" },
      u.sleep(c.sleepEnd ? Math.max(0, Math.ceil((c.sleepEnd - Date.now()) / 60000)) : 0)));
    const waitGo = h("button", { class: "btn primary", type: "button", onclick: () => cookCommand(c.paused ? "go" : "wait") }, c.paused ? u.go : u.wait);
    let widget = null, controls = null;
    if (r.type === "reps") {
      widget = r.phase === "rest"
        ? h("div", { class: "g-panel g-ring-panel" },
            makeRing(1 - (r.left || 0) / Math.max(1, r.restTotal || 60), h("div", { class: "g-big g-phase" }, fmtTime(Math.max(0, Math.ceil(r.left || 0))))),
            h("div", { class: "g-ring-meta" },
              h("p", { class: "label" }, t.restLabel),
              h("div", { class: "row" }, btn(u.skipRest, "next"), btn(u.plus1, "more"))))
        : h("div", { class: "g-panel g-ring-panel" },
            makeRing(r.startedEffort ? (r.n || 0) / Math.max(1, r.of || 1) : 0,
              h("div", { class: "g-counter" }, h("span", { class: "g-count" }, String(r.n || 0)), h("span", { class: "g-of" }, `/ ${r.of}`))),
            h("div", { class: "g-ring-meta" },
              h("p", { class: "g-set label" }, t.setOf(r.set, r.sets)),
              h("p", { class: "g-phase lead", "aria-live": "off" }, phaseText(c)),
              h("p", { class: "note" }, u.tempo(r.tempo.down, r.tempo.hold, r.tempo.up, r.tempoDefault))));
      controls = [h("div", { class: "row" }, btn(t.slower.replace(/[.।]$/, ""), "slower"), waitGo, btn(t.faster.replace(/[.।]$/, ""), "faster")),
                  stepper(u.gap, `${c.pace.gap} s`, "gap", u.remembered)];
    } else if (r.type === "breath") {
      widget = h("div", { class: "g-panel breath" },
        h("div", { class: "breath-circle", "data-phase": r.phase || "" }, h("span", { class: "g-phase" }, r.phase === "in" ? t.in : r.phase === "out" ? t.out : t.hold), h("span", { class: "g-left" }, String(Math.ceil(r.left || 0)))),
        h("p", { class: "g-set label" }, t.round(r.cycle || 1, r.cycles)),
        h("p", { class: "note" }, u.breath(`${r.b.in}–${r.b.hold}–${r.b.out}${r.b.hold2 ? `–${r.b.hold2}` : ""}`, r.cyclesDefault)));
      controls = [h("div", { class: "row" }, btn(t.slower.replace(/[.।]$/, ""), "slower"), waitGo, btn(t.faster.replace(/[.।]$/, ""), "faster")),
                  h("div", { class: "row" }, h("button", { class: "btn quiet", type: "button", "aria-pressed": String(c.sayEvery), onclick: () => { c.sayEvery = !c.sayEvery; S.countAloud = c.sayEvery; savePrefs(); render(); } },
                    c.sayEvery ? u.sayingEvery : u.sayEvery), btn(u.skip, "next", " quiet"), sleepBtn())];
    } else if (r.type === "hold" || r.type === "quiet") {
      const holdPct = (r.type === "quiet" || r.startedEffort !== false) ? (1 - (r.left || 0) / Math.max(1, r.total || 1)) : 0;
      widget = h("div", { class: "g-panel g-ring-panel" },
        makeRing(holdPct, h("div", { class: "g-big g-left" }, fmtTime(Math.ceil(r.left || 0)))),
        h("div", { class: "g-ring-meta" },
          h("p", { class: "label" }, r.type === "hold" ? `${t.hold}${r.sides > 1 ? ` · ${r.side}/${r.sides}` : ""}` : t.quiet),
          h("div", { class: "track" }, h("div", { class: "fill g-fill" })),
          r.suggested ? h("p", { class: "note" }, r.suggested) : null,
          r.nextLine ? h("p", { class: "note", lang }, t.ui.nextUp(r.nextLine)) : null));
      controls = [h("div", { class: "row" }, btn(u.back, "back"), waitGo, btn(u.next, "next")),
                  r.type === "quiet" && r.isDefault ? stepper(u.quietGap, `${c.pace.quiet} s`, "quiet", u.aDefault) : null,
                  sleepBtn() ? h("div", { class: "row" }, sleepBtn()) : null];
    } else if (c.timers && c.timers.length) {
      widget = h("div", { class: "timers-wrap" }, ...c.timers.map((tm) => {
        const left = tm.left != null ? tm.left : tm.total;
        const pct = 1 - left / Math.max(1, tm.total);
        return h("div", { class: "timer", "data-tid": tm.id, "data-done": String(!!tm.done), "data-paused": String(!!tm.paused) },
          h("div", { class: "timer-head" },
            h("span", { class: "label" }, tm.name),
            h("div", { class: "timer-btns" },
              !tm.done ? h("button", { class: "btn quiet small-btn", type: "button", onclick: () => (tm.paused ? resumeCookTimer(tm.id) : pauseCookTimer(tm.id)) }, tm.paused ? u.resumeTimer : u.pauseTimer) : null,
              h("button", { class: "btn quiet small-btn", type: "button", onclick: () => addMinuteToTimer(tm.id) }, "+1m"),
              c.timers.length > 1 || tm.done ? h("button", { class: "ib small", type: "button", "aria-label": `${u.removeTimer}: ${tm.name}`, html: ICON.close, onclick: () => removeCookTimer(tm.id) }) : null)),
          h("div", { class: "timer-body" },
            makeRing(pct, h("div", { class: "time", "aria-live": "off" }, fmtTime(left)), true),
            h("div", { class: "timer-meta" },
              h("div", { class: "track" }, h("div", { class: "fill" })),
              h("p", { class: "note", lang }, tm.done ? u.timesUp : tm.paused ? u.paused : tm.check ? u.thenCheck(tm.check) : u.running))));
      }));
    }
    if (!controls) {
      controls = CALM.has(c.kind)
        ? [h("div", { class: "row" }, btn(u.back, "back"), waitGo, btn(u.next, "next")), sleepBtn() ? h("div", { class: "row" }, sleepBtn()) : null]
        : [h("div", { class: "cook-grid" },
            btn(u.back, "back"), btn(u.repeat, "repeat"), btn(c.paused ? u.waiting : u.wait, "wait"),
            btn(u.plus1, "more"), btn(u.timeLeft, "time"), btn(u.next, "next", " primary"))];
    }
    const say = u.cmds[c.kind === "workout" ? "workout" : CALM.has(c.kind) ? "calm" : "other"];
    return [
      h("div", { class: "card-head" },
        h("p", { class: "label", lang }, it.ing ? w.ingredients : `${(w.guide && w.guide[c.kind]) || ""} · ${w.step(c.i + (c.items[0].ing ? 0 : 1), steps)}`),
        h("div", { class: "card-head-actions" },
          h("button", { class: "ib", type: "button", "aria-label": u.minimise, title: u.minimise, html: ICON.minimise, onclick: () => { S.panel = null; render(); } }),
          h("button", { class: "ib", type: "button", "aria-label": u.leave, title: u.leave, html: ICON.close, onclick: () => exitCook(false) }))),
      h("p", { class: "step", lang }, it.text),
      c.kind === "workout" && !it.ing && (!r.type || (r.type !== "reps" && r.type !== "hold")) && !(it.plan && (it.plan.reps || it.plan.sets))
        ? h("p", { class: "note" }, u.suggestedWorkout) : null,
      widget,
      c.kind === "cook" && c.pendingTimer === c.i && it.seconds > 0
        ? h("button", { class: "btn primary start-timer", type: "button", html: ICON.play || "", onclick: () => { cookCommand("go"); render(); } }, kt().startBtn(fmtTime(it.seconds)))
        : null,
      c.kind === "cook" ? (() => {
        const qaField = h("input", { class: "field cook-qa-input", type: "text", maxlength: "160", "aria-label": u.askPlaceholder, placeholder: u.askPlaceholder, lang });
        return h("div", { class: "cook-qa-wrap" },
          h("form", { class: "row cook-qa", onsubmit: (e) => { e.preventDefault(); const v = qaField.value.trim(); if (v) { qaField.value = ""; answerCookQuestion(v); } } },
            qaField,
            h("button", { class: "btn small-btn", type: "submit" }, u.askBtn)),
          cookChips(c, lang),
          c.answer ? h("p", { class: "cook-answer", role: "status", "aria-live": "polite", lang }, c.answer) : null);
      })() : null,
      sleepSoundPanel(),
      ...controls,
      h("div", { class: "row end" },
        h("button", { class: "btn quiet small-btn", type: "button", onclick: saveCurrentRoutine }, c.saved ? u.savedRoutine : u.saveRoutine),
        hasRecognition() ? micToggle(S.listening ? u.turnOff : u.turnOn) : null),
      hasRecognition() ? h("div", { class: "row end" }, h("span", { class: "listening", "data-on": String(S.listening && S.micState === "listening") }, h("span", { class: "dot", "aria-hidden": "true" }), S.listening ? (S.micState === "listening" ? u.listening : mw().starting) : u.voiceOff)) : h("p", { class: "note" }, u.needChrome),
      h("p", { class: "hint", lang }, c.speaking ? u.speaking : (c.status || (CALM.has(c.kind) ? "" : kt().ready))),
      hasRecognition() ? h("p", { class: "hint" }, `${u.say}: ${say}${S.heard ? `  (heard: “${S.heard}”)` : ""}`) : null,
      !S.seenLockGuide ? (() => {
        const info = lockHelpInfo();
        return h("div", { class: "lock-tip", role: "note" },
          h("p", { class: "lead", lang: pageLang() }, info.body),
          h("p", { class: "note", lang: pageLang() }, `${info.fallback} ${info.appNote}`),
          h("div", { class: "row" },
            h("a", { class: "btn small-btn", href: info.url, target: "_blank", rel: "noopener noreferrer" }, info.btn),
            h("button", { class: "btn quiet small-btn", type: "button", onclick: () => { S.seenLockGuide = true; savePrefs(); render(); } }, info.gotIt)));
      })() : null,
    ];
  },
};

function micToggle(label) {
  return h("button", { class: "btn quiet", type: "button", "aria-pressed": String(S.listening), html: ICON.mic,
    onclick: () => { if (S.listening) { stopListening(); render(); } else startListening(); } },
    S.listening && label === "Answer by voice" ? (S.micState === "listening" ? `${mw().listening}…` : mw().starting) : label);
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
  await store.set(KEY_PREFS, {
    dim: S.dim, speedVal: SPEEDS[S.speed], guideSpeeds: S.guideSpeeds,
    auto: S.auto, mic: S.mic, look: S.look, preset: S.preset, keepLocked: S.keepLocked, seenLockGuide: S.seenLockGuide, countAloud: S.countAloud, soundsOn: S.soundsOn,
    sleepSound: S.sleepSound, sleepSoundVol: S.sleepSoundVol, toldMicWhy: S.toldMicWhy, ambienceByMode: S.ambienceByMode,
    seenHint: !S.hint || S.firstRunDone, seenMoreHint: S.seenMoreHint,
  });
}

function tourNodes() {
  const T = TOUR[pageLang()] || TOUR.en;
  const i = Math.min(T.steps.length - 1, Math.max(0, S.tourStep || 0));
  const last = i === T.steps.length - 1;
  const end = () => { S.hint = false; S.tourStep = 0; savePrefs(); render(); };
  return [
    h("div", { class: "tour-body" },
      h("p", { class: "tour-text", lang: pageLang() }, T.steps[i]),
      h("div", { class: "tour-row" },
        h("span", { class: "tour-of", "aria-hidden": "true" }, ...T.steps.map((_, k) => h("span", { class: "dot", "data-on": String(k === i) }))),
        h("span", { class: "sr-only" }, T.of(i + 1, T.steps.length)),
        last ? null : h("button", { class: "btn quiet small-btn", type: "button", onclick: end }, T.skip),
        h("button", { class: "btn primary small-btn", type: "button", onclick: () => { if (last) end(); else { S.tourStep = i + 1; render(); } } }, last ? T.done : T.next))),
  ];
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
  window.addEventListener("scroll", () => { if (S.look !== "liquid" && S.look !== "clear") return; clearTimeout(toneTimer); toneTimer = setTimeout(updateTone, 120); }, { passive: true });
  orbBtn.addEventListener("pointerdown", onPointerDown);
  window.addEventListener("pointermove", onPointerMove, { passive: true });
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerUp);
  playBtn.addEventListener("click", () => {
    unlockAudio();
    if (S.phase === "cook") { cookCommand(S.cook && S.cook.paused ? "go" : "wait"); return; }
    if (S.ended) { startReading(0); return; }
    S.playing ? pause() : play();
  });
  prevBtn.addEventListener("click", () => (S.phase === "cook" ? cookCommand("back") : jump(S.idx - 1)));
  nextBtn.addEventListener("click", () => {
    if (S.phase === "cook") { cookCommand("next"); return; }
    if (S.ended && S.plan && S.plan.next) { turnPage(); return; }
    jump(S.idx + 1);
  });
  moreBtn.addEventListener("click", () => { clearMoreHint(); S.panel = S.panel === "menu" ? (S.phase === "cook" ? "cook" : null) : "menu"; S.panelKey = ""; render(); if (S.panel === "menu") focusFirst(); });
  captionEl.addEventListener("click", () => { if (S.phase === "cook" && S.panel !== "cook") { S.panel = "cook"; S.panelKey = ""; render(); } });

  audio.addEventListener("timeupdate", onTime);
  audio.addEventListener("loadedmetadata", updateMedia);
  audio.addEventListener("play", () => { Ambience.setDuck(true); updateThread(); updateMedia(); render(); });
  audio.addEventListener("pause", () => { Ambience.setDuck(false); updateThread(); updateMedia(); });
  audio.addEventListener("ended", () => { Ambience.setDuck(false); updateThread(); if (audio.dataset.kind === "block" && audio.dataset.idx === String(S.idx) && S.playing) advance(); });
  audio.addEventListener("error", () => {
    Ambience.setDuck(false);
    if (!audio.getAttribute("src") || audio.dataset.kind !== "block" || audio.dataset.idx !== String(S.idx) || !S.playing) return;
    const sp = Speaker.claim("browser");
    toBrowserVoice(null);
    if (S.voice === "browser") readBrowser(S.idx, S.gen, sp);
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
    const origin = e.composedPath()[0];
    // Desktop shortcuts (shown on /about and /read): Space plays/pauses (next step when cooking), arrows move by a part.
    // Never when typing, on a focused control (Space presses it), or with a modifier key.
    const typing = origin && (/^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(origin.tagName) || origin.isContentEditable);
    if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      if (e.key === " " && S.phase === "reading") { e.preventDefault(); unlockAudio(); (S.playing ? pause() : play()); return; }
      if (e.key === " " && S.phase === "cook" && S.cook) {
        e.preventDefault();
        if (S.cook.paused) cookCommand("go");
        else if (S.cook.kind === "cook") cookCommand(S.cook.pendingTimer === S.cook.i ? "go" : "next");
        else cookCommand("wait");
        render(); return;
      }
      if (S.phase === "reading" && (e.key === "ArrowRight" || e.key === "ArrowLeft") && !e.composedPath().includes(hostEl)) {
        e.preventDefault(); jump(S.idx + (e.key === "ArrowRight" ? 1 : -1)); return;
      }
    }
    if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", " ", "Home", "End"].includes(e.key) && !e.composedPath().includes(hostEl)) userScrolled();
    if (e.composedPath().includes(hostEl) && S.phase === "reading" && (e.key === "ArrowRight" || e.key === "ArrowLeft") && !(origin && origin.tagName === "INPUT")) {
      e.preventDefault(); jump(S.idx + (e.key === "ArrowRight" ? 1 : -1));
    }
  }, true);
  window.addEventListener("pointerdown", (e) => {
    S.kbd = false;
    unlockAudio();
    const path = e.composedPath ? e.composedPath() : [];
    const inside = path.includes(hostEl) || (stripHost && path.includes(stripHost));
    // Tapping outside the pill never pauses playback; it only stops the page from scrolling along.
    if (!inside && S.panel !== "menu" && S.phase === "reading" && S.playing) stopFollowing();
  }, { capture: true, passive: true });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      if (!S.keepLocked) {
        if (S.phase === "reading" && S.playing) pause();
        else if (S.phase === "cook" && S.cook && !S.cook.paused) cookCommand("wait");
      } else {
        AudioClock.ctx();
        if ((S.phase === "reading" && S.playing) || (S.phase === "cook" && S.cook && !S.cook.paused)) AudioClock.ensureBed(true);
        if (S.voice === "browser" && ((S.phase === "reading" && S.playing) || (S.phase === "cook" && S.cook && !S.cook.paused)) && !S.toldLockVoice) {
          S.toldLockVoice = true;
          notify("info", "Your phone's own voice stops when the screen locks. The storyteller voice keeps going.");
        }
      }
    } else if (S.keepLocked) {
      const c = AudioClock.ctx();
      // If the phone suspended the audio anyway, say so and pause cleanly: never silent, never lost (FIX_ROUND_3 A3).
      const c0 = S.cook;
      setTimeout(() => {
        if (!c || c.state === "running" || S.phase !== "cook" || S.cook !== c0 || !c0 || c0.paused) return;
        const where = c0.run && c0.run.type === "breath" ? `round ${c0.run.cycle}` : (c0.run && c0.run.type === "reps" ? `set ${c0.run.set}` : `step ${c0.i + 1}`);
        cookCommand("wait");
        notify("info", `Your phone paused the session. Tap play to continue from ${where}.`);
        render();
      }, 400);
    }
  });
  // Any tap or key wakes a suspended audio clock during a guide (browsers only allow resume from a gesture).
  const wake = () => { if (S.phase === "cook" && S.cook && !S.cook.paused) AudioClock.ctx(); };
  document.addEventListener("pointerdown", wake, { capture: true, passive: true });
  document.addEventListener("keydown", wake, { capture: true, passive: true });
  window.addEventListener("resize", () => render(), { passive: true });
  window.addEventListener("online", () => { if (S.problem && S.problem.kind === "offline") notify("ok", "You're back online. Tap the orb to try again."); });
  window.addEventListener("pagehide", () => { stopSound(); AudioClock.cancelAll(); AudioClock.ensureBed(false); SleepSound.stop(); undim(); clearMarks(); document.documentElement.removeAttribute("data-sutradhar-warm"); });
  // clicking outside the overlay closes an open menu
  document.addEventListener("click", (e) => { if (S.panel === "menu" && !e.composedPath().includes(hostEl)) { S.panel = S.phase === "cook" ? "cook" : null; render(); } });

  if ("mediaSession" in navigator) {
    const set = (a, fn) => { try { navigator.mediaSession.setActionHandler(a, fn); } catch (_) { /* unsupported */ } };
    set("play", () => (S.phase === "cook" ? cookCommand("go") : play()));
    set("pause", () => (S.phase === "cook" ? cookCommand("wait") : pause()));
    set("previoustrack", () => (S.phase === "cook" ? cookCommand("back") : jump(S.idx - 1)));
    set("nexttrack", () => (S.phase === "cook" ? cookCommand("next") : jump(S.idx + 1)));
    set("stop", stopAll);
  }
  if (hasBrowserVoice()) speechSynthesis.onvoiceschanged = () => {};
}

// ===================================================================== demo strip (sample sites only)
const SITES = [
  ["news-en", "News"], ["short-1", "Short turn"], ["story-1", "Story"], ["recipe-en", "Recipe"], ["article-hi", "हिन्दी"],
  ["article-mr", "मराठी"], ["workout-en", "Workout"], ["breathing-en", "Breathing"], ["sleep-hi", "नींद"],
  ["forum-en", "Forum"], ["reference-en", "Encyclopedia"],
];
function mountStrip() {
  stripHost = document.createElement("sutradhar-strip");
  const root = stripHost.attachShadow({ mode: "open" });
  adoptStyles(root, SD_CSS);
  const current = MODE === "reader" ? "read" : (SAMPLE.startsWith("story-") ? "story-1" : (SAMPLE.startsWith("short-") ? "short-1" : SAMPLE));
  const links = SITES.map(([id, label]) => h("a", { href: `/site/${id}`, "aria-current": id === current ? "page" : null, lang: /[^\x00-\x7F]/.test(label) ? (id.endsWith("-hi") ? "hi" : "mr") : null }, label));
  const select = h("select", { class: "field", "aria-label": "Choose a sample site", onchange: (e) => location.assign(e.target.value) },
    ...SITES.map(([id, label]) => h("option", { value: `/site/${id}`, selected: id === current || null }, label)),
    h("option", { value: "/read", selected: current === "read" || null }, "Your own link or text"), h("option", { value: "/about" }, "About Sutradhar"),
    h("option", { value: "/help" }, "Help us build it"));
  const lookSwitch = h("div", { class: "look-switch", role: "group", "aria-label": "Look of the orb" },
    h("button", { type: "button", "data-look": "minimal", "aria-pressed": "false", onclick: () => setLook("minimal") }, "Minimal"),
    h("button", { type: "button", "data-look": "liquid", "aria-pressed": "true", onclick: () => setLook("liquid") }, "Liquid"),
    h("button", { type: "button", "data-look": "clear", "aria-pressed": "false", onclick: () => setLook("clear") }, "Clear"));
  const strip = h("nav", { class: "strip glass strong", "aria-label": "Sutradhar demo" },
    h("a", { class: "brand", href: "/about", "aria-label": "Sutradhar home", html: BEAD() }, h("span", { class: "name" }, "Sutradhar"), h("span", { class: "home" }, "Home")),
    h("span", { class: "where" }, MODE === "reader" ? "Read your own link or text, or pick a sample site." : "A sample site. Tap the orb to hear it."),
    h("div", { class: "sites" }, ...links, h("a", { href: "/read", "aria-current": current === "read" ? "page" : null }, "Your link"), h("a", { href: "/about" }, "About"),
      h("a", { href: "/help" }, "Help us build it")),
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
  S.dim = prefs.dim !== false;
  if (prefs.speedVal != null && SPEEDS.includes(Number(prefs.speedVal))) S.speed = SPEEDS.indexOf(Number(prefs.speedVal));
  else if (Number.isInteger(prefs.speed) && prefs.speed >= 0 && prefs.speed < 4) S.speed = [2, 3, 4, 1][prefs.speed];
  else S.speed = 2;
  S.guideSpeeds = { ...DEFAULT_GUIDE_SPEEDS };
  if (prefs.guideSpeeds && typeof prefs.guideSpeeds === "object") {
    for (const k of Object.keys(DEFAULT_GUIDE_SPEEDS)) {
      const v = prefs.guideSpeeds[k];
      if (Number.isInteger(v) && v >= 0 && v < SPEEDS.length) S.guideSpeeds[k] = v;
    }
  }
  S.auto = prefs.auto !== false; S.mic = !!prefs.mic; S.look = LOOKS.includes(prefs.look) ? prefs.look : "liquid";   // Liquid by default; a chosen look is remembered
  S.preset = PRESETS.includes(prefs.preset) ? prefs.preset : "off";
  S.keepLocked = prefs.keepLocked !== false; S.seenLockGuide = !!prefs.seenLockGuide; S.countAloud = prefs.countAloud !== false; S.soundsOn = prefs.soundsOn !== false; S.seenMoreHint = !!prefs.seenMoreHint; S.toldMicWhy = !!prefs.toldMicWhy;
  S.ambienceByMode = { ...DEFAULT_AMBIENCE };
  if (prefs.ambienceByMode && typeof prefs.ambienceByMode === "object") {
    for (const k of Object.keys(DEFAULT_AMBIENCE)) {
      if (SLEEP_SOUNDS.some(([id]) => id === prefs.ambienceByMode[k])) S.ambienceByMode[k] = prefs.ambienceByMode[k];
    }
  } else if (SLEEP_SOUNDS.some(([id]) => id === prefs.sleepSound)) {
    S.ambienceByMode.sleep = prefs.sleepSound;
  }
  S.sleepSound = S.ambienceByMode.sleep;
  S.sleepSoundVol = Number.isFinite(Number(prefs.sleepSoundVol)) ? Math.min(1, Math.max(0.2, Number(prefs.sleepSoundVol))) : 0.4;
  const pos = ((await store.get(KEY_POS)) || {})[location.host || "local"];
  if (pos && (pos.side === "left" || pos.side === "right")) { S.side = pos.side; S.yFrac = Math.min(1, Math.max(0, Number(pos.y) || 0)); }
  await loadRoutines();
  await loadPageBookmark();
  if (MODE === "demo" || MODE === "reader") mountStrip();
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
                   voiceLabel: S.voiceLabel, listening: S.listening, micState: S.micState, heard: S.heard, heardLive: S.heardLive, rate: currentRate(), speedMode: activeSpeedMode(), preset: S.preset,
                   firstSpeak: S.plan && S.plan.blocks[0] ? S.plan.blocks[0].speak : "",
                   allSpeak: S.plan ? S.plan.blocks.map((b) => b.speak).join("\n") : "",
                   blocks: S.plan ? S.plan.blocks.length : 0, side: S.side, toast: S.toast && S.toast.text, follow: S.follow,
                   seenLockGuide: S.seenLockGuide, soundsOn: S.soundsOn, clock: AudioClock.stats(), cuesReady: [...cues.values()].filter((e) => e.buffer).length, cuesFailed: [...cues.values()].filter((e) => e.failed).length, cueErrors: [...new Set([...cues.values()].map((e) => e.error).filter(Boolean))].slice(0, 3), ambience: Ambience.state(), ambienceByMode: { ...S.ambienceByMode },
                   guide: S.cook ? { kind: S.cook.kind, i: S.cook.i, run: S.cook.run ? { type: S.cook.run.type, phase: S.cook.run.phase || "", n: S.cook.run.n || 0 } : null,
                                     scale: S.cook.pace.scale, sleepEnd: S.cook.sleepEnd, sleepSound: S.cook.sound, sleepSoundVol: S.cook.soundVol,
                                     answer: S.cook.answer || "", status: S.cook.status || "",
                                     timers: (S.cook.timers || []).map((x) => ({ id: x.id, name: x.name, left: x.left, total: x.total, paused: x.paused, done: x.done })) } : null }) };
// In the extension the host decides when to mount (not on hidden sites, not twice on our own demo sites).
if (HOST && HOST.gate) HOST.gate(() => { mount(); HOST.trigger = () => { if (S.phase === "rest") onOrb(); }; });
else mount();
