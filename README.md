# Sutradhar

**A narrator that reads the screen aloud like a human: the opposite of dictation.**
Smart mode keeps the real content of a page (the article, the story chapter), skips menus, ads, links and comments, finds the next page, and asks before it starts: *"This is about X. About 4 minutes. Shall I read it?"* English, Hindi and Marathi.

Prototype for the Hack2skill *Build with Google Gemini* hackathon (Open Innovation: Real-World Voice AI), team RyuksOne.

> Status: backend, web demo and automated test/deploy/QA pipeline built (86 automated tests). Chrome extension and real-page evals come next. This README only claims what works today.

## How it works
1. **Segment.** The server splits the page into numbered text segments and links. Password forms and input values are never collected.
2. **Understand once.** Gemini (`gemini-3.5-flash-lite`) picks *which segment IDs* are the main content, in reading order, and which link is the true "next page". It writes a short topic and summary. It never rewrites the page, so the narrator can't invent words. The plan is cached by a content hash: the same page is never understood twice.
3. **Speak.** Gemini TTS (`gemini-3.8-flash-tts`) reads each block in a natural voice.
4. **Never silent.** If Gemini is down, over budget or switched off, a deterministic basic mode still finds the content, and the browser's own voice reads it. The app says so in plain words.

Details: [docs/DECISIONS.md](docs/DECISIONS.md) · What can break: [docs/BREAKING_POINTS.md](docs/BREAKING_POINTS.md)

## Chrome extension (in `extension/`)
Reads any page you're on, or just the text you select, in a side panel. It uses the same server. When a page ends, it follows the real "next page" link in your tab and keeps reading.
Install for testing: open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose the `extension` folder. Then click the Sutradhar button on any article, or right-click selected text and choose **Read selection with Sutradhar**.
The page is cleaned on your computer before it's sent: scripts, media, every form field, and any login form are removed.

## Privacy
Nothing you send is stored. Pages and text are processed in memory for the request and forgotten. The only stored audio is for our own sample pages. Password fields are never read.

## Run the tests
```
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## License
MIT
