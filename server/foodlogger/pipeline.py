from __future__ import annotations

from pathlib import Path
from typing import Any

from foodlogger.config import Config
from foodlogger.parse import confirmation_line, parse_transcript
from foodlogger.schema import is_complete_format
from foodlogger.store import append_entries, next_row, recorded_at, save_note_meta
from foodlogger.stt import TranscriptionError, transcribe_file


def process_note(cfg: Config, note_id: str, ogg_path: Path, offset_min: int) -> dict[str, Any]:
    when = recorded_at(note_id, offset_min)
    transcript = ""
    stt_error = ""
    try:
        transcript = transcribe_file(ogg_path, cfg)
    except TranscriptionError as exc:
        stt_error = str(exc)
        transcript = ""

    cfg.transcripts_dir.mkdir(parents=True, exist_ok=True)
    (cfg.transcripts_dir / f"{note_id}.txt").write_text((transcript or stt_error) + "\n", encoding="utf-8")

    start_row = next_row(cfg.food_dir, when.strftime("%Y-%m-%d"))
    if transcript:
        entries = parse_transcript(
            transcript,
            when,
            parser=cfg.food_parser,
            api_key=cfg.openai_api_key,
            model=cfg.openai_parse_model,
            start_row=start_row,
        )
    else:
        from foodlogger.parse import flagged_entry

        entries = [flagged_entry(stt_error or "transcription failed", when, row=start_row)]
        entries[0]["note"] = "needsEstimate: transcription failed"
        entries[0]["product"] = "voice log"

    for i, entry in enumerate(entries):
        entry["row"] = start_row + i
        if not is_complete_format(entry):
            raise RuntimeError("parser produced an incomplete food entry")

    jsonl = append_entries(cfg.food_dir, entries)
    needs = any("needsEstimate" in str(e.get("note") or "") for e in entries)
    result = {
        "note": note_id,
        "recorded_at": when.isoformat(),
        "transcript": transcript,
        "stt_error": stt_error,
        "needsEstimate": needs,
        "entries": entries,
        "jsonl": str(jsonl),
        "line": confirmation_line(entries, transcript or "Saved, estimate later"),
    }
    save_note_meta(cfg.notes_dir, note_id, result)
    return result
