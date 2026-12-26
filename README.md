# Garmin voice food logger

First working prototype: log food from a **Garmin Fenix 8 Pro** by voice, without taking out the phone.

Open the watch app, press **START** (or tap), say what you ate in Russian (Hebrew food names are kept), press **STOP**. The clip is uploaded through the paired phone or watch Wi-Fi to an HTTPS receiver. The server transcribes the audio, turns the transcript into Health Hub food-diary entries, and stores them. Health Hub itself is a later, separate export/commit step.

This repository is public. Do not commit tokens, `.env`, developer keys, audio from real meals, or diary JSONL.

## Architecture

```
Fenix 8 Pro
  Audio.Capture  →  Ogg/Opus 16 kHz mono
  on-watch outbox (offline queue)
        │  HTTPS, chunked upload (phone BLE or watch Wi-Fi)
        ▼
Receiver  (this repo, `server/`)
  POST /chunk  +  POST /done
  speech-to-text  (local faster-whisper, or OpenAI)
  transcript → food entries
  store JSONL in FOODLOGGER_DATA_DIR/food/YYYY-MM.jsonl
        │
        ▼
Export / commit  (manual, later)
  python -m foodlogger export
  python -m foodlogger commit-hub --hub /path/to/training-hub
        │
        ▼
Health Hub  (private repo nikitaKoniukh/training-hub)
  data/food/YYYY-MM.jsonl
```

The watch never talks to Health Hub. The receiver never needs the private training-hub repo.

### Food entry format

Each stored line is one JSON object with the Health Hub fields:

`date`, `meal`, `product`, `portion`, `kcal`, `protein`, `carbs`, `fat`, `satFat`, `fiber`, `na`, `k`, `ca`, `mg`, `fe`, `zn`, `vitC`, `vitD`, `b12`, `folate`, `omega3`, `chol`, `note`, `row`, `dayType`, `source`

- `date` is `YYYY-MM-DD` in the watch local time.
- `meal` is one of `Завтрак`, `Обед`, `Ужин`, `Перекус`, `Тренировка`.
- `source` is `garmin-voice`.
- If nutrition cannot be estimated, numeric fields stay `null`, the transcript is stored as `product`, and `note` contains `needsEstimate`.

The built-in lexicon uses round typical values for a short list of foods (eggs, banana, hummus, pita, and so on). Those figures are prototype estimates, not a personal diary.

### Upload protocol

See [PROTOCOL.md](PROTOCOL.md). The watch uses the same chunked pattern as [wristvoice](https://github.com/wristvoice-app/wristvoice): pieces of at most 16 KB, then `/done`. Garmin `Communications.makeWebRequest` requires HTTPS on a real watch. A block stays on the watch until the server answers `200`.

## What must be deployed, and where

Nothing in this prototype is deployed for you. To use it on the watch you need:

| Piece | Where it runs | Why |
|---|---|---|
| Receiver (`python -m foodlogger serve`) | A machine you control: home PC, VPS, or a small always-on box | Accepts uploads, transcribes, writes JSONL |
| Public HTTPS URL | Cloudflare Tunnel, Tailscale Funnel, Caddy/nginx with a real certificate, or similar, in front of the receiver | The watch refuses plain HTTP |
| Watch app | Fenix 8 Pro | Record and upload |
| Optional Health Hub checkout | Your private `training-hub` clone | Only for the later `commit-hub` step |

The receiver listens on HTTP locally (`127.0.0.1:8787` by default). The tunnel or reverse proxy is what gives the watch `https://…`.

## Secrets and keys

Copy `.env.example` to `.env` and fill it in. Never commit `.env`.

| Name | Where | Purpose |
|---|---|---|
| `FOODLOGGER_TOKEN` | server `.env` **and** watch settings / sideload bake | Shared bearer token, letters and digits, ≥ 16 chars. Generate with `openssl rand -hex 16` |
| `FOODLOGGER_SERVER_URL` | watch settings, or `watch/build.sh --bake` | Public `https://` URL of the receiver |
| `OPENAI_API_KEY` | server `.env`, optional | Only if `STT_PROVIDER=openai` or `FOOD_PARSER=openai` |
| Connect IQ developer key | `watch/developer_key.der` (git-ignored) | Signs the `.prg` / `.iq`. Generate locally; do not commit |
| Garmin developer account | your Garmin login | Download device files and, later, publish to the Connect IQ Store |

`STT_PROVIDER=local` needs no cloud key. It downloads a Whisper model on first run.

## Run the receiver locally

Requirements: Python 3.12+, `ffmpeg`, and the optional STT packages.

```bash
sudo apt-get install -y ffmpeg
python3 -m pip install -r server/requirements.txt
cp .env.example .env
# set FOODLOGGER_TOKEN in .env
cd server
PYTHONPATH=. python3 -m foodlogger serve
```

Health check: `curl -s http://127.0.0.1:8787/health`

Give the watch a public HTTPS address, for example:

```bash
cloudflared tunnel --url http://127.0.0.1:8787
```

Use the printed `https://….trycloudflare.com` URL. For daily use, a named tunnel or your own domain is more stable.

### Export to Health Hub format

```bash
cd server
PYTHONPATH=. python3 -m foodlogger export --out ../export --month 2026-12
```

This writes `export/data/food/2026-12.jsonl`. That directory is git-ignored.

### Later: copy into training-hub

This step is intentionally separate. It does not git commit or push.

```bash
cd server
PYTHONPATH=. python3 -m foodlogger commit-hub --hub /path/to/training-hub --export ../export
```

Review the private repo, then commit there yourself. This cloud environment could not access `nikitaKoniukh/training-hub`.

## Tests

The pipeline test uses a **synthetic** Russian clip (`server/tests/fixtures/breakfast-eggs-banana.ogg`) generated with TTS, not a real meal recording.

```bash
python3 -m pip install -r server/requirements.txt gTTS
python3 scripts/generate_sample_audio.py   # already generated in this prototype
cd server
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

The test starts the receiver, uploads the clip in chunks, and checks that the JSONL rows contain every Health Hub field.

## Build the watch app

Requirements: Java 17+, Connect IQ SDK 9.x (API 6.0.3+), device files for `fenix8pro47mm`.

```bash
# SDK (no Garmin login needed for the compiler itself)
# Use Garmin SDK Manager, or:
#   connect-iq-sdk-manager agreement accept
#   connect-iq-sdk-manager sdk set 9.3.1

# Device files need a Garmin developer login:
connect-iq-sdk-manager login
connect-iq-sdk-manager device download -d fenix8pro47mm

bash watch/build.sh
```

Output: `watch/bin/foodlogger-fenix8pro47mm.prg`

In the environment that prepared this prototype, Connect IQ SDK **9.3.1** and `monkeyc` installed successfully. The compiler then stopped with `Invalid device id specified: 'fenix8pro47mm'` because Garmin device profiles require a developer login, which was not available here. After the two `connect-iq-sdk-manager` login/download commands above, `bash watch/build.sh` is the full device build.

Sideloaded apps cannot read Connect IQ Store settings. For a sideload field test, bake the URL and token into a local build (the values stay out of git):

```bash
export FOODLOGGER_SERVER_URL=https://your-receiver.example
export FOODLOGGER_TOKEN=yourtokenfromopenssl
bash watch/build.sh --bake
```

Store package:

```bash
bash watch/build.sh export
```

## Install on the Fenix 8 Pro

Target device id: `fenix8pro47mm` (covers Fenix 8 Pro 47 mm / 51 mm / MicroLED).

### Option A — sideload (fastest for a prototype)

1. Build the `.prg` as above. Prefer `--bake` so the watch already knows the server URL and token.
2. Connect the watch over USB. On the watch, USB mode should be MTP.
3. Copy `foodlogger-fenix8pro47mm.prg` to `GARMIN/Apps` (or `GARMIN/APPS`) on the watch.
4. Eject and unplug. Open **Apps** and start **Food Logger**.
5. Allow microphone access if the watch asks.
6. Hold **UP** → **Проверить связь**. You want a success line, not “токен отклонён”.

Sideload limitation: Garmin Connect **cannot** edit app settings for a sideloaded `.prg`. Change URL/token by rebuilding with `--bake`, or publish a beta to the store (option B).

### Option B — Connect IQ Store (settings from the phone)

1. Create a Garmin developer account and upload `watch/bin/foodlogger.iq` as a beta / unlisted app.
2. Install the app from the Connect IQ Store onto the Fenix 8 Pro.
3. In the **Garmin Connect** phone app: the watch → Connect IQ apps → Food Logger → Settings.
4. Set **Server URL** to the public `https://` address (no trailing path).
5. Set **Token** to the same letters-and-digits value as `FOODLOGGER_TOKEN`.
6. Sync the watch, open Food Logger, hold **UP** → **Проверить связь**.

Until the app is in the store, use sideload + `--bake`.

## Watch UI

- **START** or tap: start recording. Status **Запись**.
- **STOP** or tap again: save and send. Status **Отправка**.
- If the phone is away: **В очереди**. The clip stays on the watch and sends later.
- After the server finishes: **Сохранено** and a short confirmation of what was understood (for example `2 шт яйцо, 1 шт банан`).

Recording works only while the app is on screen (Garmin microphone rule).

## What this prototype does not do yet

- It does not write into the private Health Hub repo automatically.
- Nutrition estimates cover a small lexicon; unknown or mixed dishes are stored and flagged.
- Hebrew is kept in the product name when the lexicon matches; otherwise the transcript is flagged.
- The watch app has not been run on a physical Fenix 8 Pro in this environment.
