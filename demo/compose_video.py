#!/usr/bin/env python3
"""Compose the Phoenix demo mp4: one UI plate per VO line + matching caption."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REN = ROOT / "demo" / "renders"
SHOTS = REN / "shots"
OUT = REN / "phoenix-demo.mp4"
FFMPEG = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
FONT = next(
    (
        Path(p)
        for p in (
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        )
        if Path(p).is_file()
    ),
    None,
)

BEAT_SHOT = {
    "00_hook": "00-empty.png",
    "01_store": "01-store.png",
    "02_vector_index": "02-retrieve.png",
    "03_act": "03-act.png",
    "04_kill": "04-kill.png",
    "05_as_of": "05-asof.png",
    "06_sqlstate_23505": "06-race.png",
    "07_managed_mcp": "07-explain.png",
    "08_ccloud": "08-ccloud.png",
    "09_lambda_s3": "09-aws.png",
    "10_vision": "10-vision.png",
    "11_close": "11-close.png",
}

TITLE_FALLBACK = {
    "00_hook": "PHOENIX\\nKill the agent. The work does not die.",
    "01_store": "STORE\\nworks row · kind=refund",
    "02_vector_index": "RETRIEVE · VECTOR INDEX\\nplaybooks + episodes",
    "03_act": "ACT · epoch fence\\nidempotent steps",
    "04_kill": "KILL\\nprocess is cattle · row remains",
    "05_as_of": "AS OF SYSTEM TIME\\nsteal · epoch++ · continue",
    "06_sqlstate_23505": "SQLSTATE 23505\\nunique_violation · not 40001",
    "07_managed_mcp": "Managed MCP + Skills\\nruntime Auditor · not Cursor",
    "08_ccloud": "ccloud backup list\\nno backup create",
    "09_lambda_s3": "AWS Lambda · S3 · Function URL\\nmemory is the kernel",
    "10_vision": "VISION — NOT SHIPPED\\nchangefeeds · multi-region · shadow replay",
    "11_close": "PHOENIX\\nKill the agent. The work does not die.",
}


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-4000:])
        raise SystemExit(f"ffmpeg failed: {cmd[:6]}")


def _title_card(stem: str, dest: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1920, 1080), (5, 6, 10))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT), 48) if FONT and FONT.suffix == ".ttf" else ImageFont.load_default()
    lines = TITLE_FALLBACK[stem].split("\\n")
    y = 430
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        w = bbox[2] - bbox[0]
        draw.text(((1920 - w) / 2, y), line, font=font, fill=(232, 237, 244))
        y += 70
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)


def _caption_plate(shot: Path, caption: str, dest: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(shot).convert("RGB")
    img = img.resize((1920, 1080))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT), 28) if FONT and FONT.suffix == ".ttf" else ImageFont.load_default()
    bbox = draw.textbbox((0, 0), caption, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = 16
    x = max(24, (1920 - tw) // 2)
    y = 1080 - th - 36
    draw.rectangle((x - pad, y - pad, x + tw + pad, y + th + pad), fill=(5, 6, 10))
    draw.text((x, y), caption, font=font, fill=(232, 237, 244))
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)


def _duration(wav: Path) -> float:
    import soundfile as sf

    x, sr = sf.read(wav)
    return float(len(x) / sr)


def compose() -> Path:
    captions = json.loads((REN / "captions.json").read_text(encoding="utf-8"))
    SHOTS.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    list_path = REN / "concat.txt"
    lines: list[str] = []
    for i, row in enumerate(captions):
        stem = row["stem"]
        wav = Path(row["wav"])
        dur = max(2.2, _duration(wav) + 0.35)
        shot = SHOTS / BEAT_SHOT[stem]
        if not shot.is_file():
            shot = SHOTS / f"{stem}-card.png"
            _title_card(stem, shot)
        plated = REN / f"plate-{i:02d}.png"
        _caption_plate(shot, row["caption"], plated)
        clip = REN / f"clip-{i:02d}.mp4"
        fade_out = max(0.15, dur - 0.35)
        vf = (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=05060a,format=yuv420p,"
            f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.2f}:d=0.3"
        )
        _run(
            [
                FFMPEG,
                "-y",
                "-loop",
                "1",
                "-i",
                str(plated),
                "-i",
                str(wav),
                "-t",
                f"{dur:.2f}",
                "-vf",
                vf,
                "-r",
                "24",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                "-movflags",
                "+faststart",
                str(clip),
            ]
        )
        clips.append(clip)
        lines.append(f"file '{clip}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _run(
        [
            FFMPEG,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c",
            "copy",
            str(OUT),
        ]
    )
    print("WROTE", OUT)
    return OUT


if __name__ == "__main__":
    compose()
