"""End-to-end: synthetic Ogg/Opus clip -> chunked upload -> food JSONL."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from foodlogger.config import Config
from foodlogger.schema import FOOD_FIELDS, is_complete_format
from foodlogger.server import Handler

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "breakfast-eggs-banana.ogg"
TOKEN = "testtoken12345678"
NOTE = "1797926400-7"  # 2026-12-22 00:00:00 UTC; offset +120 -> local morning


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FIXTURE.exists():
            raise unittest.SkipTest(f"missing fixture {FIXTURE}")
        cls.tmp = tempfile.TemporaryDirectory()
        data = Path(cls.tmp.name)
        cls.cfg = Config(
            token=TOKEN,
            host="127.0.0.1",
            port=_free_port(),
            data_dir=data,
            stt_provider="local",
            stt_model=os.environ.get("STT_MODEL", "tiny"),
            stt_language="ru",
            stt_mock_transcript="",
            openai_api_key="",
            openai_stt_model="whisper-1",
            openai_parse_model="gpt-4o-mini",
            food_parser="rules",
        )
        Handler.cfg = cls.cfg
        cls.httpd = ThreadingHTTPServer((cls.cfg.host, cls.cfg.port), Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.cfg.port}/health", timeout=0.5)
                break
            except Exception:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def _req(self, method: str, path: str, body: bytes | None = None, content_type: str = "application/json"):
        url = f"http://127.0.0.1:{self.cfg.port}{path}"
        headers = {
            "Authorization": f"Bearer {TOKEN}",
            "X-Utc-Offset": "120",
        }
        if body is not None:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode()
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                data = {"error": payload}
            return exc.code, data

    def test_ping_requires_token(self) -> None:
        req = urllib.request.Request(f"http://127.0.0.1:{self.cfg.port}/ping")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)
        status, data = self._req("GET", "/ping")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

    def test_audio_becomes_food_entries(self) -> None:
        audio = FIXTURE.read_bytes()
        chunk_size = 4096
        chunks = [audio[i:i + chunk_size] for i in range(0, len(audio), chunk_size)]
        for seq, chunk in enumerate(chunks):
            status, data = self._req(
                "POST",
                f"/chunk?note={NOTE}&seq={seq}",
                body=chunk,
                content_type="application/octet-stream",
            )
            self.assertEqual(status, 200, data)
            self.assertEqual(data["seq"], seq)

        status, done = self._req("POST", f"/done?note={NOTE}&count={len(chunks)}", body=b"{}")
        self.assertEqual(status, 200, done)
        self.assertTrue(done.get("line"))
        self.assertGreaterEqual(done.get("entries", 0), 1)

        jsonl = self.cfg.food_dir / "2026-12.jsonl"
        self.assertTrue(jsonl.exists(), "monthly JSONL was not written")
        rows = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertGreaterEqual(len(rows), 1)
        for row in rows:
            self.assertTrue(is_complete_format(row), row)
            self.assertEqual(list(row.keys()), FOOD_FIELDS)
            self.assertEqual(row["date"], "2026-12-22")
            self.assertEqual(row["source"], "garmin-voice")
            self.assertIn(row["meal"], ["Завтрак", "Обед", "Ужин", "Перекус", "Тренировка"])

        transcript = done.get("transcript") or ""
        self.assertTrue(transcript, "speech-to-text returned an empty transcript")
        products = " ".join(str(r.get("product") or "") for r in rows).lower()
        notes = " ".join(str(r.get("note") or "") for r in rows)
        recognized = ("яйц" in products or "банан" in products or "завтрак" in transcript.lower())
        flagged = "needsEstimate" in notes
        self.assertTrue(
            recognized or flagged,
            f"expected recognized foods or a flagged entry; transcript={transcript!r} rows={rows!r}",
        )
        # With the synthetic gTTS clip, Whisper should hear the breakfast phrase.
        self.assertIn("банан", transcript.lower())
        self.assertTrue(any("банан" in str(r.get("product") or "") for r in rows))
        self.assertTrue(any("яйц" in str(r.get("product") or "") for r in rows))
        self.assertFalse(any("needsEstimate" in str(r.get("note") or "") for r in rows))

        export_dir = Path(self.tmp.name) / "export"
        env = os.environ.copy()
        env["FOODLOGGER_DATA_DIR"] = str(self.cfg.data_dir)
        env["FOODLOGGER_TOKEN"] = TOKEN
        proc = subprocess.run(
            [sys.executable, "-m", "foodlogger", "export", "--out", str(export_dir), "--month", "2026-12"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        exported = export_dir / "data" / "food" / "2026-12.jsonl"
        self.assertTrue(exported.exists())
        exported_rows = [json.loads(line) for line in exported.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(exported_rows), len(rows))
        self.assertEqual(list(exported_rows[0].keys()), FOOD_FIELDS)


if __name__ == "__main__":
    unittest.main()
