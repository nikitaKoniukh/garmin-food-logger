# Watch ↔ server protocol

The watch records Ogg/Opus, 16 kHz mono, then uploads the clip in pieces.
Every request goes to the **Server URL** from app settings (or from a sideload
build that baked the URL in). The URL must be public `https://` with a valid
certificate. Garmin refuses plain HTTP on a real watch.

The phone (Garmin Connect) or the watch Wi-Fi stack is the HTTP client.
The server never talks to the watch directly.

## Auth

Every request except `GET /health` carries:

| Header | Value |
|---|---|
| `Authorization` | `Bearer <token>` — same token as `FOODLOGGER_TOKEN` |
| `X-Utc-Offset` | watch offset from UTC in minutes, e.g. `120` |

`GET /ping` returns `200` when the token is right and `401` when it is not.

## `POST /chunk?note=<id>&seq=<n>`

Body: raw bytes (`application/octet-stream`), one piece of the Ogg stream,
at most 16 KB. `seq` starts at 0.

Answer `200` with `{"seq": n}` once the piece is stored. A piece may arrive
more than once; the server keeps one copy per `seq`. Any other status, or no
answer, and the watch keeps the piece and retries.

## `POST /done?note=<id>&count=<n>`

Body: `{}`. Pieces `0 … n-1` have been accepted. The server joins them into
one `.ogg`, transcribes the audio, converts the transcript into food diary
entries, and stores the result.

Answer `200` with JSON:

```json
{
  "line": "2 яйца, банан",
  "transcript": "На завтрак я съел два яйца и банан.",
  "needsEstimate": false,
  "entries": 2
}
```

`line` is a short confirmation for the watch screen. Answer `409` if pieces
are missing.

## Note ids

`<unix seconds>-<random 0–9999>`, e.g. `1796162765-42`. The first part is
when recording started (UTC). Combined with `X-Utc-Offset` this yields the
local date written on each food entry.

## Offline queue

The watch writes every audio block to app storage first and deletes a block
only after the server answers `200`. If the phone is out of range, notes stay
on the watch and send later.
