# KD Translate

Mobile-first translate app: text, documents, face-to-face conversation,
live speech interpretation, dictation, menu and image scanning, a phrasebook,
translation memory, private and public glossaries, and history (with audio).
Vue 3 PWA frontend, FastAPI backend, DeepL and Cohere for translation,
faster-whisper for local speech-to-text.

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

## Production (NAS)

See [DEPLOY.md](DEPLOY.md). In short: one `docker-compose.yml`, settings in
`.env`, and `./deploy.sh` to update. HTTPS is required (microphone and app
install), via Caddy on the LAN and/or Tailscale from anywhere.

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
- **Similar examples**: under the settings in `EXAMPLE_CONTEXTS` (default
  `wmd`), the most similar past translations (imported story pairs and your
  own verified ones) are shown to the AI as reference for terminology and
  style, even when they're too different to reuse directly.
- **Conversation mode**: split screen for two people, one mic each; turns
  are translated with the fast path and read aloud.
- **Under every translation**: tap a word for its meaning (glossary terms
  are underlined), Listen, pronunciation (Korean romanization, pinyin),
  back-translation check, save to the phrasebook (offline, on the device).
  A Formal / Casual switch sets the register.
- **Documents**: Word, PowerPoint, Excel, PDF and text files translated by
  DeepL with the layout kept.
- **Glossary screen**: add, edit and remove private and public glossary
  words from the phone (book icon on the home screen), behind `ADMIN_PIN`.
  Tap a word in a translation to add it.
- **Share to the app**: the installed app appears in Android's share sheet.
- **History**: text translations and realtime sessions (with actual
  recorded audio, replayable and shareable) each have their own page,
  reachable via the history icon in each view's header.

For everything else — why each of these exists, what was tried, what was
explicitly *not* built and why — see `INTEGRATION_NOTES.md`.
