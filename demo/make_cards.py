#!/usr/bin/env python3
"""Title cards for beats that are not a single UI plate."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SHOTS = Path(__file__).resolve().parents[1] / "demo" / "renders" / "shots"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"

CARDS = {
    "08-ccloud.png": ("ccloud backup list", "We stamp the managed id.", "We do not invent backup create."),
    "09-aws.png": ("AWS Lambda  ·  S3  ·  Function URL", "Compute is cattle.", "Memory is CockroachDB."),
    "10-vision.png": ("VISION — NOT SHIPPED", "changefeeds as scheduler", "multi-region  ·  shadow replay"),
    "11-close.png": ("PHOENIX", "Kill the agent.", "The work does not die."),
}


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    font_lg = ImageFont.truetype(FONT, 56) if Path(FONT).is_file() else ImageFont.load_default()
    font_sm = ImageFont.truetype(FONT, 36) if Path(FONT).is_file() else ImageFont.load_default()
    for name, lines in CARDS.items():
        img = Image.new("RGB", (1920, 1080), (5, 6, 10))
        draw = ImageDraw.Draw(img)
        y = 380
        for i, line in enumerate(lines):
            font = font_lg if i == 0 else font_sm
            bbox = draw.textbbox((0, 0), line, font=font)
            w = bbox[2] - bbox[0]
            draw.text(((1920 - w) / 2, y), line, font=font, fill=(232, 237, 244))
            y += 78 if i == 0 else 58
        dest = SHOTS / name
        img.save(dest)
        print("wrote", dest)


if __name__ == "__main__":
    main()
