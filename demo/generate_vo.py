#!/usr/bin/env python3
"""Clone Phoenix demo VO from the Vitalie speaker reference.

Do not use VoiceBank clone_text() or concatenative render_text() for the
YouTube take. clone_text() feeds the Cedars Voice Memo transcript as
ref_text, so Spark leaks "museum / pangram / orchestrator". Concatenative
render_text() assembles unknown tokens from leftover syllables, so
"phoenix" becomes projects+having+orchestrator.

This is the CortexLoop / Horizon path: Spark generate with the 22s
speaker-ref and ref_text=None. Missing VoiceBank words are also cloned
into words/cloned/ so concatenative fallback stops Frankensteining.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

BANK = Path.home() / "VoiceBank" / "vitalie-cervinschi"
sys.path.insert(0, str(BANK / "scripts"))

from enhance import compress, de_ess, highpass, lowpass, normalize_peak, trim_silence  # noqa: E402
from extract import INVENTORY, WORD_DIR  # noqa: E402
from lexicon import tokens  # noqa: E402
from render import render_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VO = ROOT / "demo" / "vo"
REN = ROOT / "demo" / "renders"
REF = BANK / "enhanced" / "speaker-ref-22s.wav"
MODEL_ID = "mlx-community/Spark-TTS-0.5B-bf16"
SR_OUT = 24000
CLONE_DIR = WORD_DIR / "cloned"

# Spoken TTS orthography (Spark) + on-screen caption (judges).
# Spoken spelling prevents Spark inventing extra words; captions keep
# official tool names so the picture matches the storyboard.
LINES: list[tuple[str, str, str]] = [
    (
        "00_hook",
        "Agents die. The work should not. Memory is the kernel. Cockroach D B holds the work.",
        "Agents die. The work should not. Memory is the kernel. CockroachDB holds the work.",
    ),
    (
        "01_store",
        "We store durable work, not a chat session.",
        "We store durable work — not a chat session.",
    ),
    (
        "02_vector_index",
        "On claim we retrieve playbooks and episodes from two vector index paths.",
        "On claim we retrieve playbooks and episodes from two VECTOR INDEX paths.",
    ),
    (
        "03_act",
        "We act under a lease. And an epoch. Steps are idempotent.",
        "We act under a lease and epoch. Steps are idempotent.",
    ),
    (
        "04_kill",
        "Kill the agent. The process is cattle. The work row remains.",
        "Kill the agent. The process is cattle. The work row remains.",
    ),
    (
        "05_as_of",
        "A successor steals the work, bumps the epoch, reconstructs steps with as of system time, and continues. Resurrection is not a restart.",
        "A successor steals, bumps the epoch, reconstructs steps with AS OF SYSTEM TIME, and continues. Resurrection is not a restart.",
    ),
    (
        "06_sqlstate_23505",
        "Two claimers race. The loser gets S Q L state two three five zero five. One live owner. The database enforces it.",
        "Two claimers race. The loser gets SQLSTATE 23505. One live owner. The database enforces it.",
    ),
    (
        "07_managed_mcp",
        "The auditor runs agent skills against managed M C P: explain, schema, and live queries. Runtime, not Cursor.",
        "The Auditor runs Agent Skills against Managed MCP — EXPLAIN, schema, and live queries. Runtime, not Cursor.",
    ),
    (
        "08_ccloud",
        "See cloud lists managed backups. We stamp the id. We do not invent backup create.",
        "ccloud lists managed backups. We stamp the id. We do not invent backup create.",
    ),
    (
        "09_lambda_s3",
        "Compute on Lambda. Artifacts on S three. Tick on the function URL. Memory is the kernel.",
        "Compute on Lambda. Artifacts on S3. Tick on the Function URL. Memory is the kernel.",
    ),
    (
        "10_vision",
        "Full O S — change feeds, multi region, shadow replay — is the roadmap, not in this binary.",
        "Full OS — changefeeds, multi-region, shadow replay — is the roadmap, not in this binary.",
    ),
    (
        "11_close",
        "Phoenix. Kill the agent. The work does not die.",
        "Phoenix. Kill the agent. The work does not die.",
    ),
]

# Frankensteined in the Grok TUI concatenative take (see demo/vo/sample_*.json).
SEED_WORDS = [
    "phoenix",
    "kill",
    "die",
    "does",
    "claimers",
    "loser",
    "gets",
    "sqlstate",
    "kernel",
    "memory",
    "cockroachdb",
    "retrieve",
    "playbooks",
    "episodes",
    "vector",
    "epoch",
    "idempotent",
    "cattle",
    "successor",
    "reconstructs",
    "resurrection",
    "auditor",
    "mcp",
    "ccloud",
    "lambda",
    "eventbridge",
    "changefeeds",
    "durable",
    "lease",
    "enforces",
]

LEAK_NEEDLES = (
    "museum of the work",
    "quick brown fox",
    "untitled document",
    "seven rooms",
    "agent orchestrator",
    "talk naturally",
    "do not read",
    "you can trim",
    "vitalie cervinschi",
    "kanban",
    "worktree",
    "girovok",
    "chervinsky",
)

MUST_HEAR = {
    "00_hook": ("die", "work", "memory", "kernel"),
    "01_store": ("store", "work"),
    "02_vector_index": ("retrieve", "playbook"),
    "03_act": ("we", "lease", "epoch"),
    "04_kill": ("kill", "agent"),
    "05_as_of": ("successor", "epoch", "steal"),
    "06_sqlstate_23505": ("claimer", "sql"),
    "07_managed_mcp": ("auditor", "skill"),
    "08_ccloud": ("backup",),
    "09_lambda_s3": ("lambda", "memory"),
    "10_vision": ("roadmap",),
    "11_close": ("phoenix", "kill", "die"),
}


def resample(audio: np.ndarray, sr: int, dest: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr == dest:
        return audio
    n = int(round(len(audio) * dest / sr))
    t0 = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    t1 = np.linspace(0.0, 1.0, num=n, endpoint=False)
    return np.interp(t1, t0, audio).astype(np.float32)


def fade_edges(x: np.ndarray, sr: int, ms: float = 18.0) -> np.ndarray:
    n = max(1, int(sr * ms / 1000.0))
    if len(x) < n * 2:
        return x
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    y = x.copy()
    y[:n] *= ramp
    y[-n:] *= ramp[::-1]
    return y


def engineer(x: np.ndarray, sr: int) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    x = highpass(x, sr, 70.0)
    x = lowpass(x, sr, min(12000.0, 0.46 * sr))
    x = de_ess(x, sr, reduce=0.28)
    x = compress(x, sr, threshold=0.22, ratio=2.0)
    x = trim_silence(x, sr, floor_db=-50.0, pad_ms=180)
    x = normalize_peak(x, peak_db=-2.4)
    return fade_edges(x.astype(np.float32), sr)


def clone_line(model, text: str, dest: Path) -> None:
    audio = None
    sr = 16000
    for result in model.generate(
        text=text,
        ref_audio=str(REF),
        ref_text=None,
        gender=None,
        verbose=False,
        max_tokens=3000,
        temperature=0.72,
        top_p=0.9,
        top_k=40,
        split_pattern="\n",
        repetition_penalty=1.08,
        repetition_context_size=20,
    ):
        audio = np.asarray(result.audio)
        sr = int(result.sample_rate)
    if audio is None or audio.size < 100:
        raise RuntimeError(f"clone produced no audio for {text!r}")
    audio = engineer(resample(audio, sr, SR_OUT), SR_OUT)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        dest.unlink()
    sf.write(dest, audio, SR_OUT)
    if not dest.is_file() or dest.stat().st_size < 1000:
        raise RuntimeError(f"clone did not write {dest}")


def heard_text(path: Path) -> str:
    import mlx_whisper

    result = mlx_whisper.transcribe(
        str(path),
        path_or_hf_repo="mlx-community/whisper-small-mlx",
        language="en",
        verbose=False,
    )
    return (result.get("text") or "").strip()


def _leaked(text: str) -> list[str]:
    blob = text.lower()
    return [n for n in LEAK_NEEDLES if n in blob]


def _missing_must(stem: str, text: str) -> list[str]:
    blob = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    missing: list[str] = []
    for w in MUST_HEAR.get(stem, ()):
        if w == "lease" and " release " in blob and not re.search(r"(?<![a-z])lease", blob.replace("release", " ")):
            missing.append(w)
            continue
        if w == "sql" and (" sql " in blob or "23505" in blob or "two three five" in blob):
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(w)}[a-z0-9]*", blob):
            continue
        missing.append(w)
    return missing


def _line_ok(stem: str, dest: Path) -> bool:
    meta = dest.with_suffix(".json")
    if not dest.is_file() or dest.stat().st_size < 1000 or not meta.is_file():
        return False
    heard = json.loads(meta.read_text(encoding="utf-8")).get("heard") or ""
    return bool(heard) and not _leaked(heard) and not _missing_must(stem, heard)


def register_cloned_word(word: str, wav: Path) -> None:
    CLONE_DIR.mkdir(parents=True, exist_ok=True)
    dest = CLONE_DIR / f"{word}.wav"
    audio, sr = sf.read(wav, always_2d=False)
    audio = engineer(resample(np.asarray(audio, dtype=np.float32), sr, SR_OUT), SR_OUT)
    sf.write(dest, audio, SR_OUT, subtype="PCM_16")
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))
    unit = {
        "path": str(dest),
        "start": 0.0,
        "end": float(len(audio) / SR_OUT),
        "probability": 1.0,
        "source": "cloned",
    }
    disk = inv.setdefault("words_on_disk", {})
    existing = [u for u in disk.get(word, []) if Path(u.get("path", "")).resolve() != dest.resolve()]
    disk[word] = [unit, *existing]
    inv["unique_words"] = sorted(set(inv.get("unique_words") or []) | {word})
    counts = inv.setdefault("word_count", {})
    counts[word] = len(disk[word])
    INVENTORY.write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")


def seed_words(model) -> list[str]:
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))
    disk = inv.get("words_on_disk") or {}
    written: list[str] = []
    for word in SEED_WORDS:
        units = disk.get(word) or []
        if any((u.get("source") == "cloned") or ("/cloned/" in str(u.get("path", ""))) for u in units):
            print(f"[seed] keep {word}", flush=True)
            continue
        dest = CLONE_DIR / f"{word}.wav"
        print(f"[seed] clone {word}", flush=True)
        clone_line(model, f"{word}.", dest)
        register_cloned_word(word, dest)
        written.append(word)
    return written


def prove_concat_uses_words() -> Path:
    """Re-render the old proof lines; every token must be a real word unit."""
    dest = VO / "sample_01_hook.wav"
    render_text("Phoenix. Kill the agent. The work does not die.", dest)
    plan = json.loads(dest.with_suffix(".json").read_text(encoding="utf-8"))
    assembled = [p["token"] for p in plan["plan"] if p.get("how") == "assembled"]
    dest2 = VO / "sample_02_sqlstate.wav"
    render_text("Two claimers. The loser gets SQLSTATE 23505.", dest2)
    plan2 = json.loads(dest2.with_suffix(".json").read_text(encoding="utf-8"))
    assembled += [p["token"] for p in plan2["plan"] if p.get("how") == "assembled"]
    critical = {"phoenix", "kill", "die", "claimers", "loser", "gets", "sqlstate"}
    bad = [t for t in assembled if t in critical]
    report = VO / "concat_proof.json"
    report.write_text(
        json.dumps({"assembled_critical": bad, "ok": not bad}, indent=2) + "\n",
        encoding="utf-8",
    )
    if bad:
        raise SystemExit(f"concat still assembles {bad}; seed those words")
    return report


def stitch() -> Path:
    REN.mkdir(parents=True, exist_ok=True)
    chunks: list[np.ndarray] = []
    captions: list[dict] = []
    t = 0.0
    for stem, _spoken, caption in LINES:
        path = REN / f"{stem}.wav"
        audio, sr = sf.read(path, always_2d=False)
        audio = resample(np.asarray(audio, dtype=np.float32), sr, SR_OUT)
        dur = len(audio) / SR_OUT
        captions.append(
            {
                "stem": stem,
                "caption": caption,
                "start": t,
                "end": t + dur,
                "wav": str(path),
            }
        )
        chunks.append(audio)
        gap = np.zeros(int(SR_OUT * 0.45), dtype=np.float32)
        chunks.append(gap)
        t += dur + 0.45
    master = np.concatenate(chunks)
    dest = REN / "phoenix-vo.wav"
    sf.write(dest, master, SR_OUT)
    (REN / "captions.json").write_text(json.dumps(captions, indent=2) + "\n", encoding="utf-8")
    print("wrote", dest, "seconds", round(len(master) / SR_OUT, 2), flush=True)
    return dest


def generate_lines(model, *, verify: bool, resume: bool = False) -> None:
    REN.mkdir(parents=True, exist_ok=True)
    for stem, spoken, caption in LINES:
        dest = REN / f"{stem}.wav"
        if resume and _line_ok(stem, dest):
            print("keep", stem, flush=True)
            continue
        print("clone", stem, flush=True)
        ok = False
        last_heard = ""
        for attempt in range(3):
            try:
                clone_line(model, spoken, dest)
                if verify:
                    last_heard = heard_text(dest)
                    leaks = _leaked(last_heard)
                    missing = _missing_must(stem, last_heard)
                    print(f"  heard: {last_heard}", flush=True)
                    if leaks or missing:
                        print(f"  retry leaks={leaks} missing={missing}", flush=True)
                        continue
                meta = {
                    "stem": stem,
                    "spoken": spoken,
                    "caption": caption,
                    "heard": last_heard,
                }
                dest.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")
                ok = True
                break
            except Exception:
                traceback.print_exc()
                if attempt < 2:
                    print(stem, "retry", flush=True)
        if not ok:
            raise SystemExit(f"{stem} FAILED heard={last_heard!r}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Phoenix VoiceBank clone + word seed")
    p.add_argument("--seed-words-only", action="store_true")
    p.add_argument("--lines-only", action="store_true")
    p.add_argument("--no-verify", action="store_true", help="skip whisper wording check")
    p.add_argument("--skip-seed", action="store_true")
    p.add_argument("--resume", action="store_true", help="keep line wavs that already pass wording checks")
    args = p.parse_args(argv)

    if not REF.is_file():
        print("missing speaker ref", REF, file=sys.stderr)
        return 1

    from mlx_audio.tts.utils import load_model

    print(f"loading {MODEL_ID}", flush=True)
    model = load_model(MODEL_ID)

    if not args.skip_seed and not args.lines_only:
        seeded = seed_words(model)
        print("seeded", seeded, flush=True)
        prove_concat_uses_words()
        print("concat proof ok", flush=True)
        if args.seed_words_only:
            return 0

    generate_lines(model, verify=not args.no_verify, resume=args.resume)
    stitch()
    script = ROOT / "demo" / "vo_script.txt"
    script.write_text("\n".join(cap for _s, _sp, cap in LINES) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
