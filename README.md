# KD Translate

Mobile-first translate app: text, live speech interpretation, dictation,
translation memory, a user-defined glossary, and history (with audio) for
both text and realtime sessions. Vue 3 PWA frontend, FastAPI backend,
Cohere for translation, faster-whisper for local speech-to-text.

> The `README.md` previously in this repo was a leftover from the very
> first scaffold, before any of the features below existed. This one
> reflects the actual current state. See `INTEGRATION_NOTES.md` for the
> full round-by-round history of what was built and why.

## Project structure

```
backend/
├── main.py                    # FastAPI app, /translate/text, /translate/image
├── functions/
│   ├── textTranslator.py      # Cohere prompts (nuanced text + fast speech)
│   ├── speechToText.py        # faster-whisper singleton
│   ├── audioBuffer.py         # VAD chunking + 10s interim re-translate
│   ├── realtimeSocket.py      # /translate/realtime WebSocket
│   ├── audioStore.py          # persists realtime session audio to WAV
│   ├── sessions.py            # realtime session metadata (turns, timing)
│   ├── storage.py             # append-only JSONL translation log
│   ├── translationMemory.py   # exact/fuzzy reuse of past translations
│   ├── glossary.py            # user-defined forced translations
│   ├── historyRoutes.py       # REST endpoints for both History pages
│   ├── tokenize.py            # language-aware tokenization
│   └── languages.py           # ISO code <-> language name mapping
├── scripts/
│   ├── align_corpus.py        # IBM Model 1 word alignment (offline, manual)
│   ├── manage_glossary.py     # CLI to add/list/remove glossary entries
│   └── sync_to_s3.py          # optional, syncs the local log to S3
└── requirements.txt

frontend/
├── public/
│   ├── pcm-processor.js       # AudioWorklet: mic -> 16kHz Int16 PCM
│   └── icons/                 # PWA icons
└── src/
    ├── composables/
    │   ├── useTranslate.js        # text translate state + API call
    │   ├── useDictation.js        # text view's mic (transcribes in place)
    │   ├── useRealtimeStream.js   # realtime interpretation session
    │   ├── audioSocket.js         # shared mic-capture + WebSocket plumbing
    │   └── useInstallPrompt.js    # native "Install app" button
    ├── components/    # LanguageBar, TranslateInput, OutputCard,
    │                  # SettingSelect, FeatureCard, RealtimeSessionDetail
    └── views/         # HomeView, TextTranslateView, RealtimeView,
                        # TextHistoryView, RealtimeHistoryView
```

## Local development

```bash
# Terminal 1 — backend
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2 — frontend
cd frontend
npm install
npm run dev
```

Open the Vite dev URL. `/translate/*` (including the `/translate/realtime`
WebSocket) is proxied to FastAPI on :8000 — see `vite.config.js`.

Set `COHERE_API_KEY` in your environment (or a `.env` file) before starting
the backend.

## Production (NAS, single container + HTTPS)

```bash
echo "COHERE_API_KEY=your-key" > .env
docker compose -f docker-compose.https.yml up --build
```

**HTTPS is required**, not optional — the microphone (`getUserMedia`) and
PWA install both need a secure context, and Android/iOS block them silently
on plain HTTP. `docker-compose.https.yml` puts Caddy in front; see the
`Caddyfile` for the three certificate options (self-signed, DNS challenge,
or Tailscale).

First start downloads the Whisper model — cached in `./models` via a volume
so rebuilds don't re-fetch it. Translation history, glossary entries, and
realtime session audio all persist under `./data`.

## Installing as a mobile app

Open the HTTPS URL on your phone. Android/Chrome shows a real "Install app"
button (via `beforeinstallprompt`); iOS/Safari needs the manual Share → Add
to Home Screen flow, since iOS never fires an automatic install prompt.

## Key behaviors worth knowing

- **Realtime interpretation** re-translates a long utterance every 10
  seconds while the speaker is still going, replacing the previous result
  rather than appending — a real pause closes the turn for good.
- **Translation memory** reuses exact or near-identical (≥92% similarity)
  past translations, scoped by language pair *and* setting, before calling
  Cohere again.
- **Glossary** (`scripts/manage_glossary.py`) lets you force specific terms
  to a fixed translation, scoped to a language pair and/or a custom
  setting — bypasses translation memory in both directions so a rule
  change always takes effect immediately.
- **Word alignment** (`scripts/align_corpus.py`) is a manual, offline
  analysis step over the accumulated corpus — not triggered automatically,
  and not meaningful until you have real volume (a few hundred+ pairs per
  language pair).
- **History**: text translations and realtime sessions (with actual
  recorded audio, replayable and shareable) each have their own page,
  reachable via the history icon in each view's header.

For everything else — why each of these exists, what was tried, what was
explicitly *not* built and why — see `INTEGRATION_NOTES.md`.
