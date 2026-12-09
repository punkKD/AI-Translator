# KD Translate

A mobile-first translator that runs on your own server (a home NAS) and
installs on your phone as an app.

- **Text**: translate, with notes on nuance, a Formal / Casual switch,
  and tools under every result
- **Camera**: point at a sign or menu and see the translation laid over
  the photo; menus come back as a list of dishes with diet tags
- **Talk**: a split screen for two people, one mic each, translated and
  read aloud
- **Real-time**: live interpretation of someone speaking, with a saved
  transcript
- **Documents**: Word, PowerPoint, Excel, PDF and text files, with the
  layout kept
- **Saved**: a phrasebook, words you looked up, and flashcards, all kept
  on the phone and usable offline

Vue 3 PWA frontend, FastAPI backend. DeepL and Cohere translate, and
faster-whisper turns speech into text on the server itself.

Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Features worth knowing

**Translating**
- **Translation memory** reuses an earlier translation of the same or
  nearly the same text (92% or closer), per language pair and setting,
  instead of asking the AI again.
- **Glossary**: force specific terms to a fixed translation. Private
  entries apply only under a matching setting; public ones apply
  everywhere. Edit them in the app (book icon on Home), behind
  `ADMIN_PIN`, or tap a word in a translation to add it.
- **Similar examples**: under the settings in `EXAMPLE_CONTEXTS`, the most
  similar past translations (imported reference pairs and verified ones) are
  shown to the AI as a guide for wording and style.
- **Under every result**: tap any word for its meaning in that sentence,
  Listen, pronunciation (Korean romanization, pinyin), a back-translation
  check, Show (full screen, large type, flipped for the person across),
  and save to the phrasebook.
- **Check my sentence**: write something in the language you're learning
  and get the natural version, what yours actually says, and why.

**Speech**
- **Real-time** shows a running translation of a long sentence (updated
  every 10 seconds) and finalizes it when the speaker pauses.
- **Noise handling**: speech is picked out with a speech detector (Silero),
  mains hum and rumble are filtered out, steady background noise is gently
  reduced, and quiet voices are raised before Whisper hears them.
- **Talk** has listening help: their words in their language, replay,
  slower, and tappable words.
- **Voice recordings** in Talk and Real-time are off unless switched on.

**Everyday use**
- **Offline mode**: the phrasebook, word list and recent translations
  keep working without a connection; a banner shows when the server
  can't be reached.
- **Travel mode** hides the glossary and setting tools for a plain
  tourist translator.
- **Share to the app**: the installed app appears in Android's share
  sheet.
- **History** of text translations and Real-time/Talk sessions (with
  audio, if recorded), each replayable, exportable and deletable.

**Privacy and safety**
- History is kept per phone (an anonymous device ID), deleted
  automatically after `HISTORY_KEEP_DAYS`, and can all be removed at once
  with **Your data › Delete all my data** on Home. Photos aren't stored.
- Only the app's own pages may call the API (`ALLOWED_ORIGINS` opens it
  to other sites), and per-visitor rate limits cap the calls that cost
  money.
- Daily backups of the server's data, with a restore script (see
  [DEPLOY.md](DEPLOY.md#backups)).

## Project structure

```
backend/
├── main.py                 # FastAPI app: text, image, regions, check, word, document routes
├── functions/
│   ├── textTranslator.py   # Cohere prompts (detailed text and fast speech)
│   ├── deeplClient.py      # DeepL: the fast path, and documents
│   ├── cohereCall.py       # every Cohere call: retries and a concurrency cap
│   ├── translationMemory.py, examples.py, glossary.py, settingNames.py
│   ├── sentenceCheck.py, wordLookup.py
│   ├── imageTextGrabber.py, googleVision.py, imageOcr.py, dishStore.py, enrichment.py
│   ├── realtimeSocket.py   # /translate/realtime WebSocket (Real-time, Talk, dictation)
│   ├── audioBuffer.py      # splits the mic stream into sentences
│   ├── speechCleanup.py    # speech detection, hum filter, denoise, level
│   ├── speechToText.py     # faster-whisper
│   ├── audioStore.py, sessions.py, storage.py   # recordings, sessions, translation log
│   ├── historyRoutes.py, glossaryRoutes.py
│   ├── retention.py        # automatic deletion, Delete all my data
│   ├── backup.py           # daily snapshots of data/
│   ├── originCheck.py, rateLimit.py, friendlyErrors.py
│   └── languages.py, tokenize.py, textFormatter.py
├── scripts/                # import_reference_pairs, manage_glossary, align_corpus, ...
└── requirements.txt

frontend/
├── public/pcm-processor.js # mic -> 16 kHz PCM (with an anti-alias filter)
└── src/
    ├── views/              # Home, Text, Camera, Menu, Talk, Real-time, Documents,
    │                       # Phrasebook, Glossary, and the two History screens
    ├── components/         # result tools, word sheet, overlays, tab bar, ...
    ├── composables/        # state and API calls for each screen
    ├── lib/                # quick translate, word lookup, offline store, errors
    └── constants/          # languages, settings, food types
```

## Local development

Copy `.env.example` to `.env` in the project folder and fill in at least
`COHERE_API_KEY`. Then:

```bash
# Terminal 1: backend
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000 --env-file ../.env

# Terminal 2: frontend
cd frontend
npm install
npm run dev
```

Open the Vite dev URL. `/translate/*` (including the WebSocket) is
proxied to the backend on port 8000; see `vite.config.js`.

Data is written to `/app/data` by default, which on Windows is
`C:\app\data`.

## Production (NAS)

See [DEPLOY.md](DEPLOY.md). In short: one `docker-compose.yml`, settings in
`.env`, `./deploy.sh` to update and `./restore.sh` to restore a backup.
HTTPS is required (for the microphone and app install), through Caddy on
the home network and/or Tailscale from anywhere.

## Installing on a phone

Open the HTTPS address on the phone. Android/Chrome shows an "Install app"
button. On iOS, use Share › Add to Home Screen, as Safari never offers to
install.

## Private data

The glossaries, reference pairs and everything in `data/` stay on the server
and are never committed to this repository.
