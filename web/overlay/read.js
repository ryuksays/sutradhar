/* The "read your own link or text" page. It hands the overlay what to read and shows the page's
   own words, so the orb can light each sentence here just as it does on a site. Text from the page
   always goes in as text (textContent), never as HTML. */
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const MAX_TEXT = 60000;
  const DRAFT_KEY = "sutradhar:v1:draft";
  let request = null;

  function syncDraftUi() {
    const val = $("text").value;
    $("text-count").textContent = `${val.length.toLocaleString()} / ${MAX_TEXT.toLocaleString()}`;
    const clr = $("clear-text");
    if (clr) clr.disabled = !val.length;
    const go = $("text-go");
    if (go) go.disabled = !val.trim();
  }
  function syncLinkUi() {
    const val = $("url").value;
    const cnt = $("url-count");
    if (cnt) cnt.textContent = `${val.length.toLocaleString()} / 2,048`;
    const go = $("url-go");
    if (go) go.disabled = !val.trim();
  }
  function saveDraft(val) {
    try {
      const clipped = (val || "").slice(0, MAX_TEXT);
      if (clipped) localStorage.setItem(DRAFT_KEY, clipped);
      else localStorage.removeItem(DRAFT_KEY);
    } catch (_) { /* private mode or storage full: draft stays in the textarea */ }
  }
  function loadDraft() {
    try {
      const saved = localStorage.getItem(DRAFT_KEY);
      if (saved) $("text").value = saved.slice(0, MAX_TEXT);
    } catch (_) { /* private mode */ }
    syncDraftUi();
  }

  function showError(id, text) { const el = $(id); el.textContent = text || ""; el.hidden = !text; }

  function render(plan) {
    const art = $("sutradhar-reader");
    art.replaceChildren();
    const lang = plan.lang && plan.lang !== "other" ? plan.lang : "";
    art.lang = lang;
    const title = document.createElement("h1");
    title.textContent = plan.result.title || plan.result.topic || "Your text";
    art.append(title);
    if (request && request.source === "url") {
      const src = document.createElement("p");
      src.className = "source";
      const a = document.createElement("a");
      a.href = request.url; a.rel = "noopener noreferrer"; a.textContent = new URL(request.url).host;
      src.append("From ", a);
      art.append(src);
    }
    plan.blocks.forEach((b, bi) => {
      b.parts.forEach((p, pi) => {
        const el = document.createElement(p.tag === "h" ? "h2" : "p");
        el.textContent = p.text;
        el.setAttribute("data-sutradhar-id", `r${bi}-${pi}`);
        p.anchor = `r${bi}-${pi}`;
        art.append(el);
      });
      for (const s of b.sents) s.anchor = b.parts[s.part] ? b.parts[s.part].anchor : "";
    });
    $("ask").hidden = true;
    art.hidden = false;
    $("again-row").hidden = false;
    window.scrollTo({ top: 0 });
  }

  /** A "one part" answer comes back without anchors here: point its parts at the words already shown. */
  function remap(plan) {
    const byText = new Map();
    for (const el of $("sutradhar-reader").querySelectorAll("[data-sutradhar-id]")) byText.set(el.textContent.trim(), el.getAttribute("data-sutradhar-id"));
    for (const b of plan.blocks) {
      for (const p of b.parts) p.anchor = byText.get(p.text.trim()) || "";
      for (const s of b.sents) s.anchor = b.parts[s.part] ? b.parts[s.part].anchor : "";
    }
  }

  window.SutradharReader = { autostart: false, request: () => request, render, remap };

  function start(req) {
    request = req;
    if (req.source === "url") history.replaceState(null, "", `?url=${encodeURIComponent(req.url)}`);
    if (window.Sutradhar) window.Sutradhar.understand();
  }

  $("f-link").addEventListener("submit", (e) => {
    e.preventDefault();
    let url = $("url").value.trim();
    if (!url) { showError("url-error", "Please paste a web address first."); $("url").focus(); return; }
    if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
    try { new URL(url); } catch (_) { showError("url-error", "That doesn't look like a web address. It should look like https://example.com/page."); $("url").focus(); return; }
    showError("url-error", "");
    start({ source: "url", url });
  });
  $("url").addEventListener("input", () => { showError("url-error", ""); syncLinkUi(); });
  $("text").addEventListener("input", () => {
    saveDraft($("text").value);
    syncDraftUi();
  });
  if ($("clear-text")) {
    $("clear-text").addEventListener("click", () => {
      $("text").value = "";
      saveDraft("");
      showError("text-error", "");
      syncDraftUi();
      $("text").focus();
    });
  }
  loadDraft();
  $("f-text").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("text").value.trim();
    if (!text) { showError("text-error", "Please paste some text to read."); $("text").focus(); return; }
    showError("text-error", "");
    start({ source: "text", text });
  });
  $("again").addEventListener("click", () => {
    if (window.Sutradhar) window.Sutradhar.stop();
    request = null;
    $("sutradhar-reader").hidden = true;
    $("again-row").hidden = true;
    $("ask").hidden = false;
    history.replaceState(null, "", location.pathname);
    $("url").focus();
  });

  // Links arrive as ?url= (our own links) or, from Android's Share menu, as ?url= / ?text= / ?title= (PWA share_target).
  const q = new URLSearchParams(location.search);
  const shared = [q.get("url"), q.get("text"), q.get("title")].filter(Boolean).join(" ").slice(0, 70000);
  const found = shared.match(/https?:\/\/[^\s<>"]+/i);
  if (found) {
    request = { source: "url", url: found[0] }; window.SutradharReader.autostart = true;
    $("url").value = found[0];
  } else if (q.get("text")) {
    $("text").value = q.get("text").slice(0, MAX_TEXT); saveDraft($("text").value); syncDraftUi();
  }
  syncLinkUi();
})();
