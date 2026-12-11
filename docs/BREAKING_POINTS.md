# Breaking points sheet

Check this list on every update. Each row: what can break → how we'd notice → what the user sees → where to fix.

| # | Breaking point | Detected by | User sees | Fix in |
|---|---|---|---|---|
| BP1 | A Gemini model ID is renamed or retired | smoke_live (tts/map FAIL), logs `gemini_fail` with `api error 404` | Basic mode notice / browser voice | env `MAP_MODEL*`, `TTS_MODEL*`; docs/DECISIONS.md D1 |
| BP2 | SDK request shape changes (e.g. TTS moves to the Interactions API only) | smoke_live tts FAIL, `no audio in response` | Browser voice + plain notice | `backend/app/gemini.py` only |
| BP3 | TTS audio format changes (new mime) | `AudioError unsupported audio type` in logs | Browser voice | `backend/app/audio.py` `to_pcm` |
| BP4 | Model returns IDs that don't exist / too little content | `map_invalid` log; tests `test_junk_*` | Second model, then basic mode | `pagemap.validate_selection` |
| BP5 | Gemini outage / 429 / timeout | `gemini_fail` logs | Basic mode / browser voice, plain words | `call_with_fallback`, timeouts in config |
| BP6 | Daily cap reached | `DAILY_CAP` code; `/api/limits` | "Today's free demo limit is used up…" | env `DAILY_*_CAP` |
| BP7 | Bucket unreachable (cache/budget) | `cache_*_error`, `budget_store_degraded` logs | Nothing (slower, smaller cap) | `store.py` |
| BP8 | Site blocks server fetch (403, bot wall, JS-only page) | `FETCH_FAILED` | "That site needs a login or blocks automatic readers… paste the text or use the extension" | By design; extension path sends the page |
| BP9 | SSRF bypass attempt | tests `test_fetcher.py`; smoke "metadata server blocked" | Plain refusal | `fetcher.py` |
| BP10 | Page bigger than limits | `TOO_LARGE`/`too large` messages | Plain refusal | config `MAX_*` |
| BP11 | New HTML pattern hides content (e.g. content inside `<form>` with a password field, shadow DOM) | eval misses in chunk D | Content skipped | `segmenter.py` |
| BP12 | Hindi vs Marathi mis-detected in basic mode | tests `test_language_guess`; evals | Wrong confirm-line language | `pagemap.guess_language` word lists |
| BP13 | Python base image / dependency update breaks build | Cloud Build test step fails, no deploy | Nothing (old revision keeps serving) | `Dockerfile`, `requirements.txt` (pinned) |
| BP14 | Prompt changed without bumping `PROMPT_VERSION` | stale cached maps | Old reading plan | `config.PROMPT_VERSION` |
| BP15 | Secret committed | `scripts/check_secrets.sh` before every push | n/a | remove + rotate |
| BP16 | Cost surge (abuse) | budget alert email, `/api/limits`, Cloud Run request graph | Caps / rate limits kick in | env caps, `SUTRADHAR_BACKEND=offline` kill switch |
| BP17 | Gemini TTS style text gets read aloud | listening test in smoke_live | Odd first words | env `TTS_STYLE` (empty by default) |
| BP18 | Keyless GitHub login (WIF) misconfigured or the repo renamed | CI deploy job fails at auth | Nothing (old revision keeps serving) | `scripts/setup_gcp.sh` step 7, `deploy/gcp.env` |
| BP19 | A GitHub Action major version retired | CI fails at that step | Nothing | `.github/workflows/ci.yml` |
| BP20 | Browser blocks autoplay (Safari, iOS) | "Tap play to start listening" banner | One extra tap | `web/app.js` `unlockAudio` |
| BP21 | Browser has no Hindi/Marathi voice for the fallback | fallback uses the closest voice (mr→hi) or says no voice | Fallback voice quality | `web/app.js` `pickVoice` |
| BP22 | Narrator QA rater model renamed | QA report shows errors | Nothing (QA only) | `evals/voice_qa.json` |
