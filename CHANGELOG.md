# Changelog

Notable changes to KD Translate, newest first. Add new changes under
**Unreleased** as they're made; when they go out, give that section the
date (or a version) and start a new empty one.

## Unreleased

## 2026-12-25

### Added
- Scanned menus show which dishes are sets, what they include, and every
  size with its price, only where the menu prints them. When a set word such
  as 定食 is printed but it isn't clear, the app asks whether it's a set.
- Dishes with several sizes: add the size you want to the order. The size
  shows in the order and on the screen for the staff.
- First automated tests: `pip install -r backend/requirements-dev.txt`, then
  `cd backend && python -m pytest`.

### Changed
- Scanning with **Menu** selected goes straight to the dish list with prices
  and ordering, instead of asking which text blocks to translate. **Auto**
  still offers the block picker.
- Private material is kept out of the public code: imported translation
  pairs are now called reference pairs (`scripts/import_reference_pairs.py`), the
  private setting name is read only from `.env` (`EXAMPLE_CONTEXTS`, no
  longer defaulting to it), and code examples that came from the private
  glossary were replaced with neutral ones.

## 2026-12-09

### Added
- Daily backups of the server's data (glossaries, reference pairs, History),
  keeping 14 days plus one a month for 6 months, and `restore.sh` to put
  one back.
- Automatic deletion of History after `HISTORY_KEEP_DAYS`, and
  **Your data › Delete all my data** on Home.
- The API refuses calls made from other websites (`ALLOWED_ORIGINS` allows
  listed ones).
- Caution notes on menu diet tags, the Medical setting and AI accuracy.
- Voice recordings in Talk and Real-time are opt-in.
- Per-visitor rate limits on the calls that cost money.
- Other names for a custom setting (`SETTING_NAMES`).
- Flashcards for kept words.
- Travel mode: hides the glossary-building tools.
- Listening help in Talk: their words, replay, slower, tappable words.

### Fixed
- Real-time and Talk in noisy places: background noise no longer counts
  as speech (which held translations back for up to 30 seconds). Adds a
  speech detector, a mains hum and rumble filter, mild noise reduction and
  level correction for quiet voices.
- The last words were sometimes cut off when stopping the mic; Talk shows
  "Finishing…" until everything said is in.
- Errors show a short, plain message instead of the raw error from the
  translation service.
- History without a device ID no longer lists everyone's records.

### Removed
- Optional accounts with invite codes and roles (added and reverted the
  same day); the glossary stays behind the PIN.

## 2026-12-08

### Added
- Tap any word for its meaning in that sentence, and a list of words
  you've looked up.
- Offline mode and a connection status banner.
- Check my sentence.
- Camera translation laid over the photo; the country and currency are
  read from the photo.
- Result-first text layout and a redesigned menu list.
- Show mode (full screen, large type, flipped for the other person) and
  a bottom tab bar.
- Glossary screen in the app, behind `ADMIN_PIN`.
- Similar past translations shown to the AI as a guide; conversation mode
  (Talk); document translation through DeepL; the phrasebook; a Formal /
  Casual switch; sharing text into the app from other apps.
- Simpler NAS deployment: one `docker-compose.yml`, `deploy.sh`, and
  HTTPS through Caddy and/or Tailscale.

### Changed
- Glossary words and examples work in every language direction, not only
  from Korean.
- Deployment pulls from the public GitHub repository.

### Beta release
- DeepL as the fast translation path, the glossary, menu scanning with
  dish caching, Google Vision text regions, and place lookups.

## 2026-09-19

### Alpha release
- First version: text translation, Real-time interpretation, image
  translation, translation memory, and History with recorded audio.
