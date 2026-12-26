from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from foodlogger.config import Config

_model = None
_model_lock = threading.Lock()


class TranscriptionError(RuntimeError):
    pass


def ogg_to_wav(src: Path, dst: Path) -> None:
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-ac", "1", "-ar", "16000", "-f", "wav", str(dst),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except FileNotFoundError as exc:
        raise TranscriptionError("ffmpeg is required to decode watch audio") from exc
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode("utf-8", "replace")[-400:]
        raise TranscriptionError(f"ffmpeg failed: {err}") from exc


def transcribe_local(wav: Path, model_name: str, language: str) -> str:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionError(
            "faster-whisper is not installed. pip install -r server/requirements.txt"
        ) from exc
    with _model_lock:
        if _model is None:
            _model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, _info = _model.transcribe(str(wav), language=language or None, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments).strip()


def transcribe_openai(wav: Path, api_key: str, model: str, language: str) -> str:
    if not api_key:
        raise TranscriptionError("OPENAI_API_KEY is required for STT_PROVIDER=openai")
    boundary = "----FoodLoggerBoundary"
    body = bytearray()

    def add_field(name: str, value: str) -> None:
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(value.encode())
        body.extend(b"\r\n")

    add_field("model", model)
    if language:
        add_field("language", language)
    audio = wav.read_bytes()
    body.extend(f"--{boundary}\r\n".encode())
    body.extend(b'Content-Disposition: form-data; name="file"; filename="clip.wav"\r\n')
    body.extend(b"Content-Type: audio/wav\r\n\r\n")
    body.extend(audio)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())

    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.URLError as exc:
        raise TranscriptionError(f"OpenAI transcription failed: {exc}") from exc
    return str(payload.get("text") or "").strip()


def transcribe_file(path: Path, cfg: Config) -> str:
    provider = cfg.stt_provider
    if provider == "mock":
        return cfg.stt_mock_transcript.strip()

    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "clip.wav"
        ogg_to_wav(path, wav)
        if provider == "openai":
            return transcribe_openai(wav, cfg.openai_api_key, cfg.openai_stt_model, cfg.stt_language)
        if provider in ("local", "auto", ""):
            return transcribe_local(wav, cfg.stt_model, cfg.stt_language)
        raise TranscriptionError(f"unknown STT_PROVIDER: {provider}")


def preload(cfg: Config) -> None:
    if cfg.stt_provider in ("local", "auto", ""):
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            return
        global _model
        with _model_lock:
            if _model is None:
                _model = WhisperModel(cfg.stt_model, device="cpu", compute_type="int8")
