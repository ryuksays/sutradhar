# Sutradhar

**A narrator that reads the screen aloud like a human: the opposite of dictation.**
Smart mode keeps the real content of a page (the article, the story chapter), skips menus, ads, links and comments, finds the next page, and asks before it starts: *"This is about X. About 4 minutes. Shall I read it?"* English, Hindi and Marathi.

Prototype for the Hack2skill *Build with Google Gemini* hackathon (Open Innovation: Real-World Voice AI), team RyuksOne.

> Status: **chunk A of 6 built**: backend (page map + voice), sample pages, 83 automated tests. Web demo, Chrome extension and evals come next. This README only claims what works today.

## How it works
1. **Segment.** The server splits the page into numbered text segments and links. Password forms and input values are never collected.
2. **Understand once.** Gemini (`gemini-3.5-flash-lite`) picks *which segment IDs* are the main content, in reading order, and which link is the true "next page". It writes a short topic and summary. It never rewrites the page, so the narrator can't invent words. The plan is cached by a content hash: the same page is never understood twice.
3. **Speak.** Gemini TTS (`gemini-3.8-flash-tts`) reads each block in a natural voice.
4. **Never silent.** If Gemini is down, over budget or switched off, a deterministic basic mode still finds the content, and the browser's own voice reads it. The app says so in plain words.

Details: [docs/DECISIONS.md](docs/DECISIONS.md) · What can break: [docs/BREAKING_POINTS.md](docs/BREAKING_POINTS.md)

## Privacy
Pages are processed for the request only. Only maps of public pages are cached, with no page text in them. Pasted text and pages sent from the extension are never stored. Password fields are never read.

## Run the tests
```
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## License
MIT
