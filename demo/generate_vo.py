#!/usr/bin/env python3
"""Render Phoenix VO lines from the Vitalie VoiceBank.

Default (--samples) writes the two proof clips. --full clones every
VIDEO_SCRIPT.md line via Spark-TTS. Never calls macOS `say`.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BANK = Path(os.environ.get("VOICEBANK", Path.home() / "VoiceBank" / "vitalie-cervinschi"))
HERE = Path(__file__).resolve().parent
VO = HERE / "vo"

# (stem, spoken line) — clocks match docs/VIDEO_SCRIPT.md
SAMPLES = [
    ("sample_01_hook", "Phoenix. Kill the agent. The work does not die."),
    ("sample_02_sqlstate", "Two claimers. The loser gets SQLSTATE 23505."),
]

FULL = [
    ("00_hook", "Agents die. The work should not. Memory is the kernel. CockroachDB holds the work."),
    ("01_store", "We store durable work — not a chat session."),
    ("02_vector_index", "On claim we retrieve playbooks and episodes from two VECTOR INDEX paths."),
    ("03_act", "We act under a lease and epoch. Steps are idempotent."),
    ("04_kill", "Kill the agent. The process is cattle. The work row remains."),
    ("05_as_of", "A successor steals, bumps the epoch, reconstructs steps with AS OF SYSTEM TIME, and continues. Resurrection is not a restart."),
    ("06_sqlstate_23505", "Two claimers race. The loser gets SQLSTATE 23505. One live owner. The database enforces it."),
    ("07_managed_mcp", "The Auditor runs Agent Skills against Managed MCP — EXPLAIN, schema, and live queries. Runtime, not Cursor."),
    ("08_ccloud", "ccloud lists managed backups. We stamp the id. We do not invent backup create."),
    ("09_lambda_s3", "Compute on Lambda. Artifacts on S3. Tick on EventBridge. Memory is the kernel."),
    ("10_vision", "Full OS — changefeeds, multi-region, shadow replay — is the roadmap, not in this binary."),
    ("11_close", "Phoenix. Kill the agent. The work does not die."),
]


def _bank_python() -> Path:
    py = BANK / ".venv" / "bin" / "python"
    if not py.is_file():
        raise SystemExit(f"VoiceBank venv missing: {py}")
    return py


def _import_bank() -> None:
    scripts = str(BANK / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)


def render_concat(text: str, dest: Path) -> Path:
    _import_bank()
    from render import render_text

    return render_text(text, dest)


def render_clone(text: str, dest: Path) -> Path:
    _import_bank()
    from clone import clone_text

    return clone_text(text, dest)


def run_lines(lines: list[tuple[str, str]], *, engine: str) -> list[Path]:
    VO.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for stem, text in lines:
        dest = VO / f"{stem}.wav"
        print(f"[{engine}] {stem}: {text}", flush=True)
        if engine == "clone":
            path = render_clone(text, dest)
        else:
            path = render_concat(text, dest)
        print(path)
        written.append(Path(path))
    return written


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Phoenix VoiceBank VO renderer")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--samples", action="store_true", help="two short proof lines (default)")
    g.add_argument("--full", action="store_true", help="all 12 storyboard lines")
    p.add_argument(
        "--engine",
        choices=("concat", "clone"),
        default=None,
        help="concat = vitalie_say units; clone = Spark-TTS (default: concat for --samples, clone for --full)",
    )
    args = p.parse_args(argv)

    if not (BANK / "scripts" / "vitalie_say.py").is_file():
        raise SystemExit(f"VoiceBank not found at {BANK}")
    _bank_python()  # fail fast if venv is gone

    full = bool(args.full)
    engine = args.engine or ("clone" if full else "concat")
    lines = FULL if full else SAMPLES
    run_lines(lines, engine=engine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
