#!/usr/bin/env python3
"""Create the synthetic Russian breakfast clip used by the pipeline test."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PHRASE = "На завтрак я съел два яйца и банан"
OUT = Path(__file__).resolve().parents[1] / "server" / "tests" / "fixtures" / "breakfast-eggs-banana.ogg"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    mp3 = OUT.with_suffix(".mp3")
    try:
        from gtts import gTTS
    except ImportError:
        sys.exit("pip install gTTS")
    gTTS(PHRASE, lang="ru").save(str(mp3))
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-c:a", "libopus", str(OUT)],
        check=True,
        capture_output=True,
    )
    mp3.unlink(missing_ok=True)
    print(OUT)


if __name__ == "__main__":
    main()
