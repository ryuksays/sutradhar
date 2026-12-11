# Competition and positioning (research notes, 12 Dec 2026)

Honest baseline: reading a page aloud is not new. What is new is a narrator that understands the page and the listener.

| Tool | What it does well | Cost | Gap Sutradhar fills |
|---|---|---|---|
| Chrome "Listen to this page" / Reading mode | Built in; 25 languages incl. Hindi and Marathi; podcast-style controls | Free | Standard playback reads all the words; it doesn't ask what you want, read only one part, or guide you step by step |
| Microsoft Edge Read Aloud | Free neural voices, word highlighting, PDFs | Free (Edge only) | Same as above; tied to Edge |
| Speechify | Many voices, fast playback, skips clutter well | about $29/month or $139/year | Price; no page-understanding confirm step; Indian languages not its focus |
| ElevenReader | Most natural AI voices | 10 free hours/month, then paid | Price beyond the free hours; app-first |
| Read Aloud (open-source extension) | Free, configurable | Free | Browser voices; reads what it finds |

Sources (read on 12 Dec 2026): moondeskmedia.com/blog/chrome-read-pages-aloud, speak4me.io/blog/chrome-read-aloud, speechlyapp.com/blog/best-text-to-speech-chrome-extensions, tech.yahoo.com (Speechify vs Edge test), audeus.com (student TTS comparison).

## What Sutradhar adds (built in this prototype)
1. **Understands, then asks.** "This is about X, about 4 minutes. Shall I read it?" The next page, a summary, or only one section is one tap away.
2. **Reads only what you want.** Section chips, or "just the ingredients" in your own words. It still uses the page's own words.
3. **Turns real pages.** Multi-page stories and docs continue on their own; fake "next story" links are ignored.
4. **Hands-free step mode.** Recipes and how-tos: one step at a time, voice commands (next, wait, repeat, time left, one more minute) in English, Hindi and Marathi, and timers that announce "3 minutes are up, check: …".
5. **Never silent.** Basic mode without AI, a second Google voice, then the browser voice, each said out loud.
6. **Stores nothing a user sends.** Near-zero cost per page: a page is understood once, and its audio is reused.

## Real-world use cases
- People with low vision or dyslexia, and older readers: the main content only, in a human voice, in their language.
- Cooking, repairs, crafts: hands busy, eyes away.
- Commuters and students: long articles, docs and multi-page stories as audio.
- Tired eyes at night: listen instead of read.

## Roadmap (not built; shown as "Coming next")
Android floating button over any app; Gemini Live for natural conversation ("go back to where she found the matchstick"); on-device models (Gemma) so pages never leave the phone; a different voice for each character in stories and comics; reading text inside images.
