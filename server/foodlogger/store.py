from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from foodlogger.schema import normalize_entry


def month_path(food_dir: Path, date: str) -> Path:
    return food_dir / f"{date[:7]}.jsonl"


def next_row(food_dir: Path, date: str) -> int:
    path = month_path(food_dir, date)
    if not path.exists():
        return 1
    last = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("date") == date:
            try:
                last = max(last, int(entry.get("row") or 0))
            except (TypeError, ValueError):
                pass
    return last + 1


def append_entries(food_dir: Path, entries: list[dict[str, Any]]) -> Path:
    if not entries:
        raise ValueError("no entries to store")
    food_dir.mkdir(parents=True, exist_ok=True)
    date = str(entries[0]["date"])
    path = month_path(food_dir, date)
    with path.open("a", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps(normalize_entry(entry), ensure_ascii=False) + "\n")
    return path


def read_month(food_dir: Path, month: str) -> list[dict[str, Any]]:
    path = food_dir / f"{month}.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def save_note_meta(notes_dir: Path, note_id: str, payload: dict[str, Any]) -> None:
    notes_dir.mkdir(parents=True, exist_ok=True)
    (notes_dir / f"{note_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_note_meta(notes_dir: Path, note_id: str) -> dict[str, Any] | None:
    path = notes_dir / f"{note_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def recorded_at(note_id: str, offset_min: int) -> datetime:
    from datetime import timedelta, timezone

    secs = int(note_id.split("-")[0])
    tz = timezone(timedelta(minutes=offset_min))
    return datetime.fromtimestamp(secs, tz)
