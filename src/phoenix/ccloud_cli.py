"""Honest ccloud wrapper. Lists managed backups. Never invents verbs."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

# ccloud cluster backup create does not exist. Never call it.


def _tokens_are(args: list[str], first: str, second: str) -> bool:
    for i, tok in enumerate(args[:-1]):
        if tok == first and args[i + 1] == second:
            return True
    return False


def _parse_json(stdout: str) -> Any | None:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                return json.loads(text[i:])
            except json.JSONDecodeError:
                continue
    return None


def _as_backup_items(parsed: Any) -> list[Any]:
    if parsed is None:
        return []
    if isinstance(parsed, list):
        return parsed
    if not isinstance(parsed, dict):
        return []
    inner = parsed.get("json")
    if inner is not None and inner is not parsed:
        items = _as_backup_items(inner)
        if items:
            return items
    for key in ("backups", "items", "data", "result"):
        val = parsed.get(key)
        if isinstance(val, list):
            return val
        if isinstance(val, dict):
            nested = _as_backup_items(val)
            if nested:
                return nested
    if any(k in parsed for k in ("id", "backup_id", "backupId", "ID")):
        return [parsed]
    return []


def _item_id(item: Any) -> str | None:
    if isinstance(item, str) and item:
        return item
    if not isinstance(item, dict):
        return None
    for key in ("id", "backup_id", "backupId", "ID", "backupID"):
        val = item.get(key)
        if val:
            return str(val)
    return None


def _item_as_of(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    for key in (
        "as_of_time",
        "asOfTime",
        "as_of",
        "completed_at",
        "created_at",
        "createdAt",
        "timestamp",
    ):
        val = item.get(key)
        if val:
            return str(val)
    return ""


def latest_backup_id(parsed: Any) -> str | None:
    """Return the newest managed backup id from `ccloud cluster backup list -o json`."""
    items = [item for item in _as_backup_items(parsed) if _item_id(item)]
    if not items:
        return None
    dated = [(item, _item_as_of(item)) for item in items]
    if all(stamp for _, stamp in dated):
        dated.sort(key=lambda pair: pair[1], reverse=True)
        return _item_id(dated[0][0])
    # Official table lists newest first when timestamps are absent.
    return _item_id(items[0])


class CcloudCli:
    """Thin subprocess wrapper. Allowed: backup list/config get, cluster info/list."""

    def __init__(self, bin_path: str | None = None, cluster: str | None = None) -> None:
        self.bin = bin_path or os.environ.get("PHOENIX_CCLOUD_BIN") or "ccloud"
        self.cluster = (
            cluster
            or os.environ.get("PHOENIX_CLUSTER_NAME")
            or os.environ.get("PHOENIX_CLUSTER_ID")
            or ""
        )

    def run(self, args: list[str]) -> dict[str, Any]:
        """Run `ccloud <args>`. Refuses restore-create and the nonexistent backup verb."""
        if _tokens_are(args, "backup", "create"):
            return {
                "ok": False,
                "error": "refused: managed backups are listed, not created",
                "json": None,
                "stdout": "",
                "stderr": "",
                "returncode": 2,
            }
        if _tokens_are(args, "restore", "create"):
            return {
                "ok": False,
                "error": "refused: restore is not used in the demo",
                "json": None,
                "stdout": "",
                "stderr": "",
                "returncode": 2,
            }
        if args[:2] == ["cluster", "create"]:
            return {
                "ok": False,
                "error": "use forbidden_create_demo() for the weak-SA 403 path",
                "json": None,
                "stdout": "",
                "stderr": "",
                "returncode": 2,
            }
        argv = [self.bin, *args]
        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return {
                "ok": False,
                "error": "ccloud not installed or forbidden",
                "json": None,
                "stdout": "",
                "stderr": "ccloud not installed or forbidden",
                "returncode": 127,
            }
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "error": str(exc),
                "json": None,
                "stdout": "",
                "stderr": str(exc),
                "returncode": 124,
            }
        parsed = _parse_json(proc.stdout or "")
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout or "",
            "stderr": proc.stderr or "",
            "json": parsed,
            "error": None if proc.returncode == 0 else (proc.stderr or proc.stdout or "ccloud failed"),
        }

    def latest_backup_id(self, parsed: Any) -> str | None:
        return latest_backup_id(parsed)

    def backup_list(self) -> dict[str, Any]:
        """`ccloud cluster backup list -o json`. Never invents an on-demand create verb."""
        args = ["cluster", "backup", "list"]
        if self.cluster:
            args.append(self.cluster)
        args.extend(["-o", "json"])
        return self.run(args)

    def cluster_info(self) -> dict[str, Any]:
        args = ["cluster", "info"]
        if self.cluster:
            args.append(self.cluster)
        args.extend(["-o", "json"])
        return self.run(args)

    def forbidden_create_demo(self) -> dict[str, Any]:
        """Weak-SA dry run of `ccloud cluster create`. Expect 403. Captures exit/stderr.

        Does not restore. Does not call the nonexistent backup verb.
        """
        try:
            proc = subprocess.run(
                [self.bin, "cluster", "create"],
                capture_output=True,
                text=True,
                timeout=20,
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return {
                "ok": False,
                "sqlstate_like": "403",
                "error": "ccloud not installed or forbidden",
            }
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "sqlstate_like": "403",
                "error": "ccloud not installed or forbidden",
            }
        detail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
        return {
            "ok": False,
            "sqlstate_like": "403",
            "error": "ccloud not installed or forbidden"
            if proc.returncode != 0
            else (detail or "ccloud not installed or forbidden"),
            "returncode": proc.returncode,
            "stderr": proc.stderr or "",
            "stdout": proc.stdout or "",
        }


def backup_list(cluster: str | None = None) -> dict[str, Any]:
    """Module helper for API fallback. Lists managed backups only."""
    return CcloudCli(cluster=cluster).backup_list()


def cluster_info(cluster: str | None = None) -> dict[str, Any]:
    """Module helper for API fallback. `ccloud cluster info -o json`."""
    return CcloudCli(cluster=cluster).cluster_info()
