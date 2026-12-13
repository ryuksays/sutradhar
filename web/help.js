(() => {
  const form = document.getElementById("suggest"), text = document.getElementById("s-text"),
        name = document.getElementById("s-name"), send = document.getElementById("s-send"),
        status = document.getElementById("s-status"), count = document.getElementById("s-count");
  const say = (msg) => { status.textContent = msg; };
  const sync = () => { count.textContent = `${text.value.length.toLocaleString()} / 1,500`; send.disabled = !text.value.trim(); };
  text.addEventListener("input", sync);
  sync();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!text.value.trim()) { say("Please write a suggestion first."); text.focus(); return; }
    if (!navigator.onLine) { say("You're offline, so it wasn't sent. Your words are still here; send again when you're back online."); return; }
    send.disabled = true; say("Sending…");
    try {
      const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 10000);
      const r = await fetch("/api/suggest", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text.value.trim(), name: name.value.trim() }), signal: ctl.signal });
      clearTimeout(timer);
      if (r.ok) { form.reset(); sync(); status.className = "status-ok"; say("Thank you. Your suggestion reached us, and the team reads every one."); }
      else if (r.status === 429) { say("That's a lot of suggestions in a short time, so this one wasn't sent. Please try again in about 10 minutes; your words are still here."); }
      else { say("It wasn't sent: our server had a problem. Your words are still here; please try again in a minute."); }
    } catch (_) {
      say("It wasn't sent: the server didn't answer in time. Your words are still here; please try again.");
    } finally { send.disabled = !text.value.trim(); }
  });
})();
