from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from foodlogger.config import Config, get_config
from foodlogger.pipeline import process_note
from foodlogger.store import load_note_meta
from foodlogger.stt import preload

NOTE_ID = re.compile(r"^\d{9,11}-\d{1,4}$")
MAX_PIECE = 64 * 1024
MAX_SEQ = 9999
MIN_TOKEN = 16


class Handler(BaseHTTPRequestHandler):
    server_version = "garmin-food-logger"
    sys_version = ""
    timeout = 120
    cfg: Config

    def reply(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorised(self) -> bool:
        given = self.headers.get("Authorization", "")
        expected = f"Bearer {self.cfg.token}"
        return hmac.compare_digest(given.encode(), expected.encode())

    def params(self) -> tuple[str, dict[str, str]]:
        parsed = urlparse(self.path)
        return parsed.path.rstrip("/") or "/", {k: v[0] for k, v in parse_qs(parsed.query).items()}

    def offset_min(self) -> int:
        try:
            offset = int(self.headers.get("X-Utc-Offset", "0"))
        except ValueError:
            offset = 0
        if not -1439 <= offset <= 1439:
            return 0
        return offset

    def do_GET(self) -> None:
        path, _query = self.params()
        if path.endswith("/health"):
            return self.reply(200, {"ok": True})
        if path.endswith("/ping"):
            if not self.authorised():
                return self.reply(401, {"error": "token"})
            return self.reply(200, {"ok": True})
        self.reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        if not self.authorised():
            return self.reply(401, {"error": "token"})
        path, query = self.params()
        note = query.get("note", "")
        if not NOTE_ID.match(note):
            return self.reply(400, {"error": "bad note id"})
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return self.reply(400, {"error": "bad length"})
        if length < 0:
            return self.reply(400, {"error": "bad length"})
        if length > MAX_PIECE:
            return self.reply(413, {"error": "piece too large"})
        body = self.rfile.read(length) if length else b""
        parts = self.cfg.parts_dir / note

        if path.endswith("/chunk"):
            try:
                seq = int(query.get("seq", ""))
            except ValueError:
                return self.reply(400, {"error": "bad seq"})
            if not 0 <= seq <= MAX_SEQ or not body:
                return self.reply(400, {"error": "bad seq or empty body"})
            parts.mkdir(parents=True, exist_ok=True)
            tmp = parts / f"{seq:05d}.tmp"
            tmp.write_bytes(body)
            tmp.replace(parts / f"{seq:05d}.part")
            return self.reply(200, {"seq": seq})

        if path.endswith("/done"):
            existing = load_note_meta(self.cfg.notes_dir, note)
            final = self.cfg.audio_dir / f"{note}.ogg"
            if existing and final.exists() and not parts.exists():
                return self.reply(200, {
                    "line": existing.get("line", "Saved"),
                    "transcript": existing.get("transcript", ""),
                    "needsEstimate": existing.get("needsEstimate", False),
                    "entries": len(existing.get("entries") or []),
                    "duplicate": True,
                })
            try:
                count = int(query.get("count", ""))
            except ValueError:
                return self.reply(400, {"error": "bad count"})
            if not 1 <= count <= MAX_SEQ + 1:
                return self.reply(400, {"error": "bad count"})
            missing = [i for i in range(count) if not (parts / f"{i:05d}.part").exists()]
            if missing:
                return self.reply(409, {"error": "missing pieces", "missing": missing[:20]})
            self.cfg.audio_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.cfg.audio_dir / f".{note}.ogg.tmp"
            with tmp.open("wb") as out:
                for i in range(count):
                    out.write((parts / f"{i:05d}.part").read_bytes())
            tmp.replace(final)
            shutil.rmtree(parts, ignore_errors=True)
            try:
                result = process_note(self.cfg, note, final, self.offset_min())
            except Exception as exc:  # keep the audio even if conversion fails
                print(f"processing failed for {note}: {exc}", file=sys.stderr)
                return self.reply(200, {
                    "line": "Saved, estimate later",
                    "needsEstimate": True,
                    "error": "processing failed",
                })
            print(f"note {note}: {result['line']}")
            return self.reply(200, {
                "line": result["line"],
                "transcript": result["transcript"],
                "needsEstimate": result["needsEstimate"],
                "entries": len(result["entries"]),
            })

        self.reply(404, {"error": "not found"})

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("FOODLOGGER_VERBOSE"):
            super().log_message(fmt, *args)


def serve(cfg: Config | None = None) -> None:
    cfg = cfg or get_config()
    if not cfg.token or not cfg.token.isalnum() or len(cfg.token) < MIN_TOKEN:
        sys.exit(
            f"Set FOODLOGGER_TOKEN to at least {MIN_TOKEN} letters and digits, "
            "the same value as in the watch app. Make one with: openssl rand -hex 16"
        )
    os.umask(0o077)
    for folder in (cfg.data_dir, cfg.audio_dir, cfg.parts_dir, cfg.food_dir, cfg.transcripts_dir, cfg.notes_dir):
        folder.mkdir(parents=True, exist_ok=True)
    Handler.cfg = cfg
    print(f"Preloading speech-to-text ({cfg.stt_provider}/{cfg.stt_model})...")
    preload(cfg)
    print(f"Listening on {cfg.host}:{cfg.port}, data in {cfg.data_dir}")
    ThreadingHTTPServer((cfg.host, cfg.port), Handler).serve_forever()
