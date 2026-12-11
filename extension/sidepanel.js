/* Sutradhar side panel: same server as the web demo. Reads a request left by the background
 * worker, asks "Shall I read it?", reads part by part, and follows the real next-page link in the
 * tab. Every failure ends in plain words; if the server voice fails, the browser's voice reads. */
"use strict";
(() => {
  const API = "https://sutradhar-r4hz5pd4ra-el.a.run.app";
  const BCP = { en: "en-IN", hi: "hi-IN", mr: "mr-IN", other: "" };
  const LANG = { en: "English", hi: "हिन्दी", mr: "मराठी", other: "Other language" };
  const $ = (id) => document.getElementById(id);
  const audio = $("audio");
  const S = { page: null, tabId: null, idx: 0, playing: false, voice: "server", voiceName: "", gen: 0, lastAt: 0, chain: false };
  let clips = new Map();

  async function call(path, body, wantAudio) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), wantAudio ? 60000 : 45000);
    let res;
    try {
      res = await fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctl.signal });
    } catch (e) {
      throw new Error(e.name === "AbortError" ? "That took too long. Please try again." : "Couldn't reach Sutradhar. Check your internet connection.");
    } finally { clearTimeout(timer); }
    if (!res.ok) {
      let msg = "Something went wrong on our side. Please try again.";
      try { msg = (await res.json()).error.message || msg; } catch (_) { /* not JSON */ }
      throw new Error(msg);
    }
    if (wantAudio) { S.voiceName = (res.headers.get("X-Sutradhar-Model") || "").startsWith("chirp") ? "Google Chirp voice" : "Gemini voice"; return URL.createObjectURL(await res.blob()); }
    return res.json();
  }

  function status(text, busy) { $("status-text").textContent = text; $("status").classList.toggle("busy", !!busy); }
  function banner(text) { $("banner").hidden = !text; $("banner").textContent = text || ""; }
  function stop() { audio.pause(); audio.removeAttribute("src"); speechSynthesis.cancel(); }
  function dropClips() { for (const p of clips.values()) p.then((u) => URL.revokeObjectURL(u), () => {}); clips = new Map(); }

  async function handle(req) {
    if (!req || req.at <= S.lastAt) return;
    S.lastAt = req.at;
    const g = ++S.gen;
    stop(); dropClips(); banner("");
    $("confirm").hidden = true; $("player").hidden = true;
    S.tabId = req.tabId; S.page = null; S.voice = "server";
    if (req.error) { status(""); banner(req.error); return; }
    if (!req.body) { status("Reading the page…", true); return; } // capture still running; a second update follows
    status(req.auto ? "Turning the page…" : "Understanding the page…", true);
    let page;
    try { page = await call("/api/map", req.body); } catch (e) { if (g === S.gen) { status(""); banner(e.message); } return; }
    if (g !== S.gen) return;
    S.page = page; S.idx = 0;
    if (page.notice) banner(page.notice);
    status("");
    if (req.auto && S.chain) { startReading(); return; }
    $("lang").textContent = LANG[page.language] || LANG.other;
    $("mode").textContent = page.mode === "smart" ? "Smart mode" : "Basic mode";
    $("min").textContent = `About ${page.minutes} min`;
    $("question").textContent = page.confirm_line;
    $("question").lang = page.language === "other" ? "" : page.language;
    $("skipped").textContent = page.skipped ? `Skipping ${page.skipped} bits like menus, ads and comments.` : "";
    $("confirm").hidden = false;
    clip(0);
    try { const u = await call("/api/tts", { text: page.confirm_line, lang: page.language }, true); if (g === S.gen && !S.playing) { audio.src = u; audio.dataset.kind = "q"; await audio.play(); } }
    catch (_) { /* the question is on screen */ }
  }

  function clip(i) {
    if (!clips.has(i)) { const p = call("/api/tts", { text: S.page.blocks[i].speak, lang: S.page.language }, true); p.catch(() => {}); clips.set(i, p); }
    return clips.get(i);
  }

  function startReading() { S.chain = true; $("confirm").hidden = true; $("player").hidden = false; S.playing = true; play(0); }

  async function play(i) {
    const g = S.gen;
    S.idx = i; S.playing = true; stop(); render();
    if (i + 1 < S.page.blocks.length && S.voice === "server") clip(i + 1);
    if (S.voice === "browser") { sayBrowser(i); return; }
    try {
      const u = await clip(i);
      if (g !== S.gen || S.idx !== i || !S.playing) return;
      audio.src = u; audio.dataset.kind = "block"; await audio.play();
    } catch (e) {
      if (g !== S.gen || S.idx !== i) return;
      S.voice = "browser"; banner(`${e.message} Reading with your browser's own voice for now.`); sayBrowser(i);
    }
  }

  function sayBrowser(i) {
    const u = new SpeechSynthesisUtterance(S.page.blocks[i].speak);
    const want = BCP[S.page.language] || "";
    const v = speechSynthesis.getVoices().find((x) => x.lang === want) || speechSynthesis.getVoices().find((x) => want && x.lang.startsWith(want.slice(0, 2)));
    if (v) u.voice = v;
    u.lang = (v && v.lang) || want;
    const g = S.gen;
    u.onend = () => { if (g === S.gen && S.playing && S.idx === i) advance(); };
    speechSynthesis.speak(u);
  }

  async function advance() {
    if (S.idx + 1 < S.page.blocks.length) { play(S.idx + 1); return; }
    S.playing = false; render();
    if (S.page.next && $("auto").checked) goNextPage();
  }

  async function goNextPage() {
    const next = S.page && S.page.next;
    if (!next || !next.url || !S.tabId) return;
    const g = ++S.gen;
    stop();
    status("Turning the page…", true);
    try {
      await chrome.tabs.update(S.tabId, { url: next.url });
      await new Promise((resolve, reject) => {
        const t = setTimeout(() => { chrome.tabs.onUpdated.removeListener(fn); reject(new Error("The next page took too long to load.")); }, 20000);
        function fn(id, info) { if (id === S.tabId && info.status === "complete") { clearTimeout(t); chrome.tabs.onUpdated.removeListener(fn); resolve(); } }
        chrome.tabs.onUpdated.addListener(fn);
      });
      const res = await chrome.runtime.sendMessage({ type: "capture", tabId: S.tabId });
      if (g !== S.gen) return;
      if (!res || !res.ok || !res.page) throw new Error("Couldn't read the next page.");
      const p = res.page;
      const body = p.html.length <= 1400000 ? { source: "html", html: p.html, page_url: p.url } : { source: "text", text: p.text };
      S.lastAt = 0;
      handle({ body, tabId: S.tabId, at: Date.now(), auto: true });
    } catch (e) {
      if (g === S.gen) { status(""); banner(e.message); }
    }
  }

  function render() {
    if (!S.page) return;
    const n = S.page.blocks.length;
    $("part").textContent = S.playing ? `Part ${S.idx + 1} of ${n} · ${S.voice === "server" ? (S.voiceName || "Gemini voice") : "Browser voice"}` : (S.idx + 1 >= n ? "Finished this page" : "Paused");
    $("nowtext").textContent = S.page.blocks[S.idx].speak;
    $("nowtext").lang = S.page.language === "other" ? "" : S.page.language;
    $("play").textContent = S.playing ? "Pause" : "Play";
    $("prev").disabled = S.idx === 0;
    $("next").disabled = S.idx + 1 >= n;
    $("nextpage").hidden = !S.page.next;
  }

  $("yes").addEventListener("click", startReading);
  $("no").addEventListener("click", () => { ++S.gen; stop(); $("confirm").hidden = true; status("Okay. Click the Sutradhar button on another page."); });
  $("play").addEventListener("click", () => { if (S.playing) { S.playing = false; stop(); render(); } else play(S.idx); });
  $("prev").addEventListener("click", () => play(Math.max(0, S.idx - 1)));
  $("next").addEventListener("click", () => play(Math.min(S.page.blocks.length - 1, S.idx + 1)));
  $("nextpage").addEventListener("click", goNextPage);
  audio.addEventListener("ended", () => { if (audio.dataset.kind === "block" && S.playing) advance(); });

  chrome.storage.session.get("request").then((v) => handle(v.request));
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "session" && changes.request) handle(changes.request.newValue); });
})();
