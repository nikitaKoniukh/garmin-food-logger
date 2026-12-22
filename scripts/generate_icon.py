#!/usr/bin/env python3
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "watch" / "resources" / "drawables" / "launcher_icon.png"


def main() -> None:
    size = 65
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((2, 2, size - 3, size - 3), fill=(28, 122, 72, 255))
    # Simple microphone mark
    draw.rounded_rectangle((26, 14, 39, 36), radius=6, fill=(255, 255, 255, 255))
    draw.arc((20, 24, 45, 46), start=0, end=180, fill=(255, 255, 255, 255), width=3)
    draw.line((32, 46, 32, 52), fill=(255, 255, 255, 255), width=3)
    draw.line((24, 52, 41, 52), fill=(255, 255, 255, 255), width=3)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
