#!/usr/bin/env python3
"""Drive the local Phoenix API, then screenshot the UI after each beat."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "demo" / "renders" / "shots"
BASE = os.environ.get("PHOENIX_DEMO_URL", "http://127.0.0.1:8787")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def wait_up(client: httpx.Client) -> None:
    for _ in range(40):
        try:
            r = client.get("/health", timeout=2.0)
            if r.status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.25)
    raise SystemExit(f"API not up at {BASE}")


def screenshot(name: str) -> Path:
    dest = SHOTS / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp.png")
    cmd = [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--window-size=1920,1080",
        f"--screenshot={tmp}",
        BASE + "/",
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    tmp.replace(dest)
    print("shot", dest)
    return dest


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=BASE, timeout=20.0) as client:
        wait_up(client)
        screenshot("00-empty.png")
        spawned = client.post("/api/work", json={"kind": "refund", "payload": {"checkout_id": "chk_demo"}}).json()
        work_id = spawned["work"]["id"]
        screenshot("01-store.png")
        t1 = client.post("/api/tick").json()
        screenshot("02-retrieve.png")
        screenshot("03-act.png")
        killed = client.post(f"/api/kill/{work_id}").json()
        screenshot("04-kill.png")
        t2 = client.post("/api/tick").json()
        screenshot("05-asof.png")
        race = client.post(f"/api/double-claim/{work_id}").json()
        screenshot("06-race.png")
        expl = client.post("/api/explain").json()
        screenshot("07-explain.png")
    report = {
        "work_id": work_id,
        "t1_step": (t1.get("step") or {}).get("step_no"),
        "t2_step": (t2.get("step") or {}).get("step_no"),
        "resurrected": t2.get("resurrected"),
        "sqlstates": race.get("sqlstates"),
        "killed": killed.get("killed"),
        "explain_ok": expl.get("ok"),
    }
    (SHOTS / "drive.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
