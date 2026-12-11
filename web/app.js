/* Sutradhar web demo.
 * One state object, one render() that is safe to call any time (idempotent).
 * Every async step checks a generation number, so stale work from an old page never
 * touches the new one. Every failure ends in plain words on screen, never silence:
 * if the Gemini voice fails, the browser's own voice takes over and says so. */
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const LANG = { en: "English", hi: "हिन्दी", mr: "मराठी", other: "Other language" };
  const BCP = { en: "en-IN", hi: "hi-IN", mr: "mr-IN", other: "" };
  const SPEEDS = [1, 1.15, 1.3, 0.85];
  const MAP_TIMEOUT_MS = 45000, TTS_TIMEOUT_MS = 60000, PREFETCH = 2, MAX_TEXT = 60000;
  const SAMPLES = [
    { id: "story-1", title: "The Lamplighter of Kasba Peth", lang: "en", kind: "Story · 3 pages" },
    { id: "recipe-en", title: "Aaji's Kanda Poha", lang: "en", kind: "Recipe blog" },
    { id: "news-en", title: "Volunteers turn a forgotten stepwell into a reading garden", lang: "en", kind: "News" },
    { id: "forum-en", title: "How can a working adult learn to read Marathi in 3 months?", lang: "en", kind: "Q&A forum" },
    { id: "reference-en", title: "Stepwell", lang: "en", kind: "Encyclopedia" },
    { id: "article-hi", title: "रात में पढ़ने की आदत: आँखों को आराम कैसे दें", lang: "hi", kind: "लेख" },
    { id: "article-mr", title: "पावसाळ्यातील सह्याद्री: एक छोटी भटकंती", lang: "mr", kind: "लेख" },
  ];

  const S = {
    view: "pick", tab: "samples", page: null, idx: 0, playing: false, ended: false,
    voice: "gemini", speed: 0, auto: true, chain: false, loadingText: "", loadingAuto: false, banner: null, gen: 0,
  };
  const audio = $("audio");
  let clips = new Map();       // block index -> Promise<blob URL>
  let renderedPage = "";        // which page the reader DOM currently shows
  let unlocked = false;

  class ApiError extends Error {
    constructor(code, message, retryable) { super(message); this.code = code; this.retryable = !!retryable; }
  }

  async function request(path, body, timeoutMs, wantAudio) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeoutMs);
    let res;
    try {
      res = await fetch(path, { method: body ? "POST" : "GET", signal: ctl.signal,
        headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
    } catch (e) {
      throw e.name === "AbortError"
        ? new ApiError("TIMEOUT", "That took too long. Please try again.", true)
        : new ApiError("NETWORK", "Couldn't reach Sutradhar. Check your internet connection and try again.", true);
    } finally { clearTimeout(timer); }
    if (!res.ok) {
      let err = null;
      try { err = (await res.json()).error; } catch (_) { /* not JSON */ }
      throw new ApiError(err?.code || `HTTP_${res.status}`, err?.message || "Something went wrong on our side. Please try again.", err ? err.retryable : res.status >= 500);
    }
    return wantAudio ? { blob: await res.blob(), model: res.headers.get("X-Sutradhar-Model") || "" } : res.json();
  }

  async function tts(text, lang) {
    for (let attempt = 0; ; attempt++) {
      try {
        const r = await request("/api/tts", { text, lang }, TTS_TIMEOUT_MS, true);
        return { url: URL.createObjectURL(r.blob), model: r.model };
      } catch (e) {
        const again = attempt === 0 && (e.code === "NETWORK" || e.code === "TIMEOUT" || e.code.startsWith("HTTP_5"));
        if (!again) throw e;
        await new Promise((r) => setTimeout(r, 800));
      }
    }
  }

  // ---------- audio clips ----------
  function clip(i) {
    if (!clips.has(i)) {
      const p = tts(S.page.blocks[i].speak, S.page.language);
      p.catch(() => {}); // the error is handled where the clip is played
      clips.set(i, p);
    }
    return clips.get(i);
  }
  function prefetch(from) {
    if (S.voice !== "gemini" || !S.page) return;
    for (let j = from; j < Math.min(S.page.blocks.length, from + PREFETCH); j++) clip(j);
  }
  function dropClips() {
    for (const p of clips.values()) p.then((c) => URL.revokeObjectURL(c.url), () => {});
    clips = new Map();
  }
  function stopSound() {
    audio.pause();
    audio.removeAttribute("src");
    audio.dataset.kind = "";
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }
  function unlockAudio() { // Safari needs one sound started by a tap before later sounds may play
    if (unlocked) return;
    unlocked = true;
    if (audio.getAttribute("src")) return;
    const silent = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
    audio.src = silent;
    audio.play().then(() => { if (audio.src.startsWith("data:")) stopSound(); }, () => {});
  }

  // ---------- loading pages ----------
  async function loadPage(req, opts = {}) {
    const g = ++S.gen;
    stopSound(); dropClips();
    S.playing = false; S.ended = false; S.banner = null;
    S.view = "loading";
    S.loadingText = opts.auto ? "Turning the page…" : "Understanding the page…";
    S.loadingAuto = !!opts.auto;
    render();
    let page;
    try {
      page = await request("/api/map", req, MAP_TIMEOUT_MS, false);
    } catch (e) {
      if (g !== S.gen) return;
      S.view = S.page && opts.auto ? "reading" : "pick";
      showBanner(e.message, "err", e.code.startsWith("FETCH") ? { label: "Paste text instead", fn: () => setTab("text") } : null);
      return;
    }
    if (g !== S.gen) return;
    if (!page.blocks || !page.blocks.length) { S.view = "pick"; showBanner("I couldn't find anything to read on that page.", "err"); return; }
    S.page = page; S.idx = 0; S.voice = "gemini";
    if (req.source === "sample") history.replaceState(null, "", `?sample=${encodeURIComponent(req.sample)}`);
    if (page.notice) S.banner = { text: page.notice, kind: "warn" };
    if (opts.auto && S.chain) { startReading(0); return; }
    S.view = "confirm";
    render();
    $("c-yes").focus({ preventScroll: true });
    prefetch(0);
    try {
      const c = await tts(page.confirm_line, page.language);
      if (g !== S.gen || S.view !== "confirm") { URL.revokeObjectURL(c.url); return; }
      audio.src = c.url; audio.dataset.kind = "confirm"; audio.playbackRate = 1;
      await audio.play();
    } catch (e) {
      console.warn("confirm line not spoken:", e.message); // the question is on screen; reading still works
    }
  }

  function nextRequest() {
    const n = S.page && S.page.next;
    if (!n) return null;
    return n.sample ? { source: "sample", sample: n.sample } : { source: "url", url: n.url };
  }

  // ---------- reading ----------
  function startReading(i) {
    S.chain = true; S.view = "reading"; S.playing = true; S.ended = false;
    stopSound();
    playIdx(i);
  }

  async function playIdx(i) {
    const g = S.gen;
    S.idx = i; S.ended = false;
    render(); scrollToNow();
    if (S.voice === "browser") { speakBrowser(i); return; }
    try {
      const c = await clip(i);
      if (g !== S.gen || S.idx !== i || !S.playing) return;
      S.voiceName = c.model.startsWith("chirp") ? "Google Chirp voice" : "Gemini voice";
      audio.src = c.url; audio.dataset.kind = "block"; audio.dataset.idx = String(i);
      audio.playbackRate = SPEEDS[S.speed];
      await audio.play();
      prefetch(i + 1);
    } catch (e) {
      if (g !== S.gen || S.idx !== i) return;
      if (e.name === "NotAllowedError") { S.playing = false; showBanner("Tap play to start listening.", "warn"); return; }
      if (e.name === "AbortError") return; // paused or skipped while loading
      S.voice = "browser";
      showBanner(`${e.message} Reading with your browser's own voice for now.`, "warn");
      speakBrowser(i);
    }
  }

  function pickVoice(lang) {
    const voices = speechSynthesis.getVoices();
    const want = BCP[lang] || "";
    const base = want.split("-")[0];
    return voices.find((v) => v.lang === want) || voices.find((v) => base && v.lang.startsWith(base))
      || (lang === "mr" ? voices.find((v) => v.lang.startsWith("hi")) : null) || null;
  }

  function speakBrowser(i) {
    if (!("speechSynthesis" in window)) {
      S.playing = false; showBanner("This browser has no built-in voice. Please try Chrome.", "err"); return;
    }
    const g = S.gen;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(S.page.blocks[i].speak);
    const v = pickVoice(S.page.language);
    if (v) u.voice = v;
    u.lang = (v && v.lang) || BCP[S.page.language] || "";
    u.rate = SPEEDS[S.speed];
    u.onend = () => { if (g === S.gen && S.playing && S.idx === i) advance(); };
    u.onerror = (ev) => {
      if (ev.error === "interrupted" || ev.error === "canceled") return;
      S.playing = false; showBanner("The browser voice stopped unexpectedly. Tap play to try again.", "err");
    };
    speechSynthesis.speak(u);
    render();
  }

  function advance() {
    if (!S.page) return;
    if (S.idx + 1 < S.page.blocks.length) { playIdx(S.idx + 1); return; }
    S.playing = false; S.ended = true;
    const nr = nextRequest();
    if (nr && S.auto) { loadPage(nr, { auto: true }); return; }
    render();
  }

  function play() {
    if (S.view !== "reading" || !S.page) return;
    S.playing = true;
    if (S.ended) { playIdx(S.idx); return; }
    if (S.voice === "gemini" && audio.dataset.kind === "block" && audio.dataset.idx === String(S.idx) && audio.getAttribute("src")) {
      audio.playbackRate = SPEEDS[S.speed];
      audio.play().catch(() => playIdx(S.idx));
      render();
    } else {
      playIdx(S.idx);
    }
  }
  function pause() {
    S.playing = false;
    audio.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel(); // browser voice resumes from the start of the part
    render();
  }
  function jump(i) {
    if (!S.page || i < 0 || i >= S.page.blocks.length) return;
    S.playing = true; S.view = "reading";
    stopSound();
    playIdx(i);
  }

  // ---------- UI ----------
  function showBanner(text, kind, action) { S.banner = { text, kind, action: action || null }; render(); }

  function setTab(tab) {
    S.tab = tab; S.view = S.view === "loading" ? S.view : "pick";
    render();
    const target = { samples: null, link: $("url"), text: $("text") }[tab];
    if (target) target.focus();
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function renderSamples() {
    const box = $("samples");
    if (box.childElementCount) return;
    for (const s of SAMPLES) {
      const b = el("button", "sample");
      b.type = "button";
      b.dataset.sample = s.id;
      const meta = el("span", "meta");
      meta.append(el("span", "chip", LANG[s.lang]), el("small", null, s.kind));
      const t = el("b", null, s.title);
      t.lang = s.lang;
      b.append(meta, t);
      box.append(b);
    }
  }

  function renderReader() {
    const key = `${S.gen}:${S.page.map_id}`;
    if (renderedPage === key) return;
    renderedPage = key;
    const r = $("reader");
    r.replaceChildren();
    r.lang = S.page.language === "other" ? "" : S.page.language;
    S.page.blocks.forEach((b, i) => {
      const d = el("div", "block");
      d.dataset.i = String(i);
      d.tabIndex = 0;
      d.setAttribute("role", "button");
      d.setAttribute("aria-label", `Read from part ${i + 1}`);
      for (const p of b.parts) d.append(el(p.tag === "h" ? "h3" : "p", null, p.text));
      r.append(d);
    });
  }

  function scrollToNow() {
    const now = document.querySelector(`.block[data-i="${S.idx}"]`);
    if (!now) return;
    const rect = now.getBoundingClientRect();
    const bottom = window.innerHeight - $("player").offsetHeight;
    if (rect.top < 70 || rect.bottom > bottom - 10) {
      const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: window.scrollY + rect.top - 90, behavior: reduce ? "auto" : "smooth" });
    }
  }

  function render() {
    // tabs and panels
    for (const t of ["samples", "link", "text"]) {
      $(`tab-${t}`).setAttribute("aria-selected", String(S.tab === t));
      $(`tab-${t}`).tabIndex = S.tab === t ? 0 : -1;
      $(`panel-${t}`).hidden = S.tab !== t;
    }
    renderSamples();
    $("pick").hidden = !(S.view === "pick" || (S.view === "loading" && !S.loadingAuto));
    $("loading").hidden = S.view !== "loading";
    $("loading-text").textContent = S.loadingText;
    for (const b of document.querySelectorAll("#pick button, #pick input, #pick textarea")) b.disabled = S.view === "loading";

    // banner
    const bn = $("banner");
    bn.hidden = !S.banner;
    if (S.banner) {
      bn.className = `banner ${S.banner.kind}`;
      $("banner-text").textContent = S.banner.text;
      $("banner-act").hidden = !S.banner.action;
      $("banner-act").textContent = S.banner.action ? S.banner.action.label : "";
    }

    const p = S.page;
    // confirm
    $("confirm").hidden = S.view !== "confirm" || !p;
    if (p) {
      const smart = p.mode === "smart";
      for (const id of ["c-lang", "r-lang"]) $(id).textContent = LANG[p.language] || LANG.other;
      for (const id of ["c-mode", "r-mode"]) {
        $(id).textContent = smart ? "Smart mode" : "Basic mode";
        $(id).className = smart ? "chip smart" : "chip";
        $(id).title = smart ? "Gemini picked the real content and skipped the rest" : "Simple rules picked the content (Gemini not used)";
      }
      $("c-min").textContent = `About ${p.minutes} min`;
      $("c-topic").textContent = p.confirm_line;
      $("c-topic").lang = p.language === "other" ? "" : p.language;
      $("c-summary").textContent = p.summary || "";
      $("c-summary").lang = $("c-topic").lang;
      $("c-skipped").textContent = p.skipped ? `Skipping ${p.skipped} bits like menus, ads, links and comments.` : "";
    }

    // reading view
    const reading = S.view === "reading" && !!p;
    $("page").hidden = !(reading || S.view === "confirm") || !p;
    if (p && !$("page").hidden) {
      renderReader();
      $("r-count").textContent = `${p.blocks.length} part${p.blocks.length === 1 ? "" : "s"}`;
      for (const d of document.querySelectorAll(".block")) {
        const i = Number(d.dataset.i);
        d.classList.toggle("now", reading && i === S.idx);
        d.classList.toggle("done", reading && i < S.idx);
        if (reading && i === S.idx) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current");
      }
    }

    // player
    const pl = $("player");
    pl.hidden = !reading;
    if (reading) {
      const n = p.blocks.length;
      $("p-title").textContent = p.topic || p.title || "Sutradhar";
      const voice = S.voice === "gemini" ? (S.voiceName || "Gemini voice") : "Browser voice";
      $("p-sub").textContent = S.ended ? (p.next ? "Finished this page" : "Finished") : `Part ${S.idx + 1} of ${n} · ${voice}`;
      $("p-bar").style.width = `${Math.round(((S.ended ? n : S.idx) / n) * 100)}%`;
      $("p-play-icon").setAttribute("href", S.playing ? "#i-pause" : "#i-play");
      $("p-play").setAttribute("aria-label", S.playing ? "Pause" : "Play");
      $("p-prev").disabled = S.idx === 0;
      $("p-next").disabled = S.idx >= n - 1;
      $("p-speed").textContent = `${SPEEDS[S.speed]}×`;
      $("p-auto").checked = S.auto;
      $("p-page").hidden = !p.next;
      updateMediaSession();
    }
    document.documentElement.style.setProperty("--player-h", reading ? `${pl.offsetHeight}px` : "0px");
  }

  function updateMediaSession() {
    if (!("mediaSession" in navigator) || !S.page) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({ title: S.page.topic || S.page.title || "Sutradhar", artist: "Sutradhar", album: LANG[S.page.language] || "" });
      navigator.mediaSession.playbackState = S.playing ? "playing" : "paused";
    } catch (_) { /* optional feature */ }
  }

  // ---------- events ----------
  function bind() {
    document.addEventListener("pointerdown", unlockAudio, { once: true, capture: true });
    document.addEventListener("keydown", unlockAudio, { once: true, capture: true });

    for (const t of ["samples", "link", "text"]) $(`tab-${t}`).addEventListener("click", () => setTab(t));
    $("pick").querySelector(".tabs").addEventListener("keydown", (e) => {
      const order = ["samples", "link", "text"];
      const k = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!k) return;
      const t = order[(order.indexOf(S.tab) + k + 3) % 3];
      setTab(t); $(`tab-${t}`).focus();
    });
    $("samples").addEventListener("click", (e) => {
      const b = e.target.closest("[data-sample]");
      if (b) { S.chain = false; loadPage({ source: "sample", sample: b.dataset.sample }); }
    });
    $("panel-link").addEventListener("submit", (e) => {
      e.preventDefault();
      let url = $("url").value.trim();
      if (!url) return;
      if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
      S.chain = false;
      loadPage({ source: "url", url });
    });
    $("text").addEventListener("input", () => { $("count").textContent = `${$("text").value.length.toLocaleString()} / ${MAX_TEXT.toLocaleString()}`; });
    $("panel-text").addEventListener("submit", (e) => {
      e.preventDefault();
      const text = $("text").value.trim();
      if (!text) { showBanner("Please paste some text to read.", "warn"); return; }
      S.chain = false;
      loadPage({ source: "text", text });
    });
    $("c-yes").addEventListener("click", () => startReading(0));
    $("c-no").addEventListener("click", goBack);
    $("r-new").addEventListener("click", goBack);
    $("banner-x").addEventListener("click", () => { S.banner = null; render(); });
    $("banner-act").addEventListener("click", () => { const a = S.banner && S.banner.action; S.banner = null; if (a) a.fn(); render(); });
    $("reader").addEventListener("click", (e) => {
      const b = e.target.closest(".block");
      if (!b) return;
      if (S.view === "reading") jump(Number(b.dataset.i)); else if (S.view === "confirm") startReading(Number(b.dataset.i));
    });
    $("reader").addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const b = e.target.closest(".block");
      if (b) { e.preventDefault(); if (S.view === "reading") jump(Number(b.dataset.i)); else startReading(Number(b.dataset.i)); }
    });
    $("p-play").addEventListener("click", () => (S.playing ? pause() : play()));
    $("p-prev").addEventListener("click", () => jump(S.idx - 1));
    $("p-next").addEventListener("click", () => jump(S.idx + 1));
    $("p-speed").addEventListener("click", () => {
      S.speed = (S.speed + 1) % SPEEDS.length;
      audio.playbackRate = SPEEDS[S.speed];
      if (S.voice === "browser" && S.playing) playIdx(S.idx);
      render();
    });
    $("p-auto").addEventListener("change", (e) => { S.auto = e.target.checked; render(); });
    $("p-page").addEventListener("click", () => { const nr = nextRequest(); if (nr) loadPage(nr, { auto: true }); });

    audio.addEventListener("ended", () => { if (audio.dataset.kind === "block" && S.playing) advance(); });
    audio.addEventListener("error", () => {
      if (audio.dataset.kind !== "block" || !S.playing) return;
      S.voice = "browser";
      showBanner("That audio couldn't play. Reading with your browser's own voice for now.", "warn");
      speakBrowser(S.idx);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && S.banner) { S.banner = null; render(); return; }
      if (S.view !== "reading" || e.target.closest("input, textarea, button, [role=button], select")) return;
      if (e.key === " ") { e.preventDefault(); S.playing ? pause() : play(); }
      else if (e.key === "ArrowRight") jump(S.idx + 1);
      else if (e.key === "ArrowLeft") jump(S.idx - 1);
    });

    if ("mediaSession" in navigator) {
      const set = (a, fn) => { try { navigator.mediaSession.setActionHandler(a, fn); } catch (_) { /* unsupported action */ } };
      set("play", play); set("pause", pause);
      set("previoustrack", () => jump(S.idx - 1)); set("nexttrack", () => jump(S.idx + 1));
    }
    if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = () => {}; // loads voice list early
    if ("ResizeObserver" in window) new ResizeObserver(() => render()).observe($("player"));
  }

  function goBack() {
    S.gen++; stopSound(); dropClips();
    S.page = null; S.view = "pick"; S.playing = false; S.chain = false; S.banner = null; renderedPage = "";
    history.replaceState(null, "", location.pathname);
    render();
    window.scrollTo({ top: 0 });
  }

  async function init() {
    bind();
    render();
    try {
      const h = await request("/api/health", null, 10000, false);
      const have = new Set(h.samples || []);
      for (const b of document.querySelectorAll("[data-sample]")) b.hidden = !have.has(b.dataset.sample);
    } catch (e) {
      showBanner("Sutradhar's server isn't answering right now. Please try again in a minute.", "err");
    }
    const q = new URLSearchParams(location.search);
    const sample = q.get("sample");
    if (sample && SAMPLES.concat([{ id: "story-2" }, { id: "story-3" }]).some((s) => s.id === sample)) {
      loadPage({ source: "sample", sample });
    }
  }

  init();
})();
