# Deploying on the NAS

The app runs as one Docker Compose project. A single command updates it:

```sh
./deploy.sh
```

That runs `git pull`, rebuilds, restarts and cleans up old images. Your data
(`./data`, `./models`) and certificates are kept.

## How code reaches the NAS

```
PC ──git push──▶ GitHub (punkKD/AI-Translator, public) ──git pull──▶ NAS
```

The repo is public, so the NAS pulls straight from GitHub with no login or
key. Push from the PC with `git push origin master`.

## First-time setup

On the NAS, over SSH:

```sh
git clone https://github.com/punkKD/AI-Translator.git kd-translate
cd kd-translate
cp .env.example .env
nano .env            # fill in the keys and LAN_IP; see comments in the file
mkdir -p data
```

Copy the files that are never in git into `data/` (from the PC's
`backend/scripts/data/` folder), e.g. via the NAS file manager:

| File | What |
| --- | --- |
| `glossary.json` | private glossary (only used under your own custom setting) |
| `glossary.public.json` | public glossary (used everywhere) |
| `reference_pairs.jsonl` | your own translated pairs, for memory and similar examples (optional) |

Set `EXAMPLE_CONTEXTS` in `.env` to your custom setting, then start
everything and import the reference pairs once:

```sh
./deploy.sh
docker exec kd-translate python scripts/import_reference_pairs.py /app/data/reference_pairs.jsonl
docker compose restart kd-translate
```

The import is safe to re-run with an updated file: pairs already imported are
skipped.

The first start downloads the Whisper model into `./models` (a few minutes).

## Addresses

| | Address | Notes |
| --- | --- | --- |
| Home network | `https://192.168.1.234:8443` | `lan` profile |
| Anywhere (Tailscale) | `https://kd-translate.<tailnet>.ts.net:7443` | `tailscale` profile |

**LAN certificate:** Caddy makes its own. Install its root certificate on each
phone once, or the browser warns and blocks the microphone:

```sh
docker cp kd-caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
```

Send `caddy-root.crt` to the phone, then Settings › Security › Encryption &
credentials › Install a certificate › CA certificate.

**Tailscale certificate:** issued and renewed automatically; nothing to
install. One-time, in the Tailscale admin console › DNS: turn on **MagicDNS**
and **HTTPS Certificates**. The exact address is shown by
`docker exec kd-tailscale tailscale status`.

## Everyday commands

```sh
./deploy.sh                              # update to the latest code
docker compose logs -f kd-translate      # watch the app's logs
docker compose ps                        # what's running, and health
```

Glossary edits: use the app's Glossary screen (book icon on the home screen,
needs `ADMIN_PIN` in `.env`). Changes apply to the next translation, no
restart. `data/glossary.json` and `data/glossary.public.json` on the NAS are
then the up-to-date copies: back them up, and copy them to the PC if you
want it in sync.

## Backups

Everything worth keeping is in `data/` plus `.env`. `models/` re-downloads
by itself.

**Automatic:** the app saves a snapshot of `data/` once a day (glossaries,
reference pairs, History, caches) into `./backups`, as
`kd-translate-<date>_<time>.tar.gz` (UTC time). It keeps the last 14 days
plus the first snapshot of each of the last 6 months, and checks each one
after writing it. Voice recordings are left out unless
`BACKUP_RECORDINGS=1`. Settings are in `.env` (see `.env.example`).

`./backups` is on the same disk as `data/`, so it covers mistakes and bad
updates but not a failed disk. For that, set `BACKUP_DIR` in `.env` to a
folder on another drive, or one the NAS's own backup/sync app copies
elsewhere, then run `./deploy.sh`.

`.env` isn't in the snapshots (it holds the API keys): keep a copy of it
somewhere safe yourself.

```sh
docker compose logs kd-translate | grep Backup     # recent snapshots
docker exec kd-translate python -m functions.backup  # make one now
./restore.sh                                       # list snapshots
./restore.sh backups/kd-translate-2026-12-09_030000.tar.gz
```

`restore.sh` stops the app, swaps in the snapshot's `data/`, and starts it
again. The data from before is moved to `data.before-restore-<date>/`, not
deleted, so a restore can be undone.
