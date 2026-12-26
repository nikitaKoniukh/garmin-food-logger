from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


def load_env() -> None:
    here = Path(__file__).resolve()
    for candidate in (
        Path.cwd() / ".env",
        here.parents[2] / ".env",
        here.parents[1] / ".env",
    ):
        _load_dotenv(candidate)


@dataclass(frozen=True)
class Config:
    token: str
    host: str
    port: int
    data_dir: Path
    stt_provider: str
    stt_model: str
    stt_language: str
    stt_mock_transcript: str
    openai_api_key: str
    openai_stt_model: str
    openai_parse_model: str
    food_parser: str

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    @property
    def parts_dir(self) -> Path:
        return self.data_dir / ".parts"

    @property
    def food_dir(self) -> Path:
        return self.data_dir / "food"

    @property
    def transcripts_dir(self) -> Path:
        return self.data_dir / "transcripts"

    @property
    def notes_dir(self) -> Path:
        return self.data_dir / "notes"


def get_config() -> Config:
    load_env()
    data = Path(os.environ.get("FOODLOGGER_DATA_DIR", "./data")).expanduser().resolve()
    return Config(
        token=os.environ.get("FOODLOGGER_TOKEN", ""),
        host=os.environ.get("FOODLOGGER_HOST", "127.0.0.1"),
        port=int(os.environ.get("FOODLOGGER_PORT", "8787")),
        data_dir=data,
        stt_provider=os.environ.get("STT_PROVIDER", "local").strip().lower(),
        stt_model=os.environ.get("STT_MODEL", "small"),
        stt_language=os.environ.get("STT_LANGUAGE", "ru"),
        stt_mock_transcript=os.environ.get("STT_MOCK_TRANSCRIPT", ""),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        openai_stt_model=os.environ.get("OPENAI_STT_MODEL", "whisper-1"),
        openai_parse_model=os.environ.get("OPENAI_PARSE_MODEL", "gpt-4o-mini"),
        food_parser=os.environ.get("FOOD_PARSER", "rules").strip().lower(),
    )
