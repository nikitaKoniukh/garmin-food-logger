"""Write Health Hub compatible JSONL files.

This is the separated integration step. The logger stores entries in its own
data directory. Export copies them into the Health Hub layout:

    <out>/data/food/YYYY-MM.jsonl

A later commit step can copy that tree into a training-hub checkout.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from foodlogger.schema import FOOD_FIELDS, normalize_entry


def export_month(food_dir: Path, month: str, out_root: Path) -> Path:
    src = food_dir / f"{month}.jsonl"
    dest_dir = out_root / "data" / "food"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{month}.jsonl"
    if not src.exists():
        dest.write_text("", encoding="utf-8")
        return dest
    lines = []
    for raw in src.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        entry = normalize_entry(json.loads(raw))
        ordered = {key: entry.get(key) for key in FOOD_FIELDS}
        lines.append(json.dumps(ordered, ensure_ascii=False))
    dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return dest


def export_all(food_dir: Path, out_root: Path) -> list[Path]:
    written = []
    if not food_dir.exists():
        return written
    for src in sorted(food_dir.glob("*.jsonl")):
        written.append(export_month(food_dir, src.stem, out_root))
    return written


def copy_export_into_hub(export_root: Path, hub_root: Path) -> list[Path]:
    """Copy exported JSONL files into a Health Hub / training-hub checkout.

    Existing monthly files are appended to, skipping exact duplicate lines.
    This function does not git commit or push.
    """
    src_dir = export_root / "data" / "food"
    dest_dir = hub_root / "data" / "food"
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    if not src_dir.exists():
        return copied
    for src in sorted(src_dir.glob("*.jsonl")):
        dest = dest_dir / src.name
        existing = set()
        if dest.exists():
            existing = {line for line in dest.read_text(encoding="utf-8").splitlines() if line.strip()}
        new_lines = []
        for line in src.read_text(encoding="utf-8").splitlines():
            if line.strip() and line not in existing:
                new_lines.append(line)
        if not dest.exists():
            shutil.copyfile(src, dest)
        elif new_lines:
            with dest.open("a", encoding="utf-8") as fh:
                for line in new_lines:
                    fh.write(line + "\n")
        copied.append(dest)
    return copied
