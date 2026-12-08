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
| `glossary.json` | private glossary (only used under the `wmd` setting) |
| `glossary.public.json` | public glossary (used everywhere) |
| `story_pairs_paragraphs.jsonl` | story pairs, for memory and similar examples |

Then start everything and import the story pairs once:

```sh
./deploy.sh
docker exec kd-translate python scripts/import_story_letters.py /app/data/story_pairs_paragraphs.jsonl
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

Everything worth keeping is in `data/` plus `.env`. Back up that folder
(e.g. with the NAS's own backup app). `models/` re-downloads by itself.
