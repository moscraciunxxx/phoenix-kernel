"""Tools layer: MCP JSON-RPC, honest ccloud, runtime skills, Auditor stubs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from phoenix.auditor import Auditor, classify_sqlstate, explain as auditor_explain
from phoenix.ccloud_cli import CcloudCli, backup_list, cluster_info, latest_backup_id
from phoenix.mcp_client import MCP_URL, McpClient, McpError, jsonrpc_request, jsonrpc_result
from phoenix.skills_runtime import (
    PLAYBOOK_ANN_SQL,
    TRIAGE_NAME,
    counted,
    list_skills,
    load,
    load_skill,
    plan,
    reset_invocations,
)

SRC = Path(__file__).resolve().parents[1] / "src" / "phoenix"


class FakeResponse:
    def __init__(self, payload, headers=None, status_code=200):
        self._payload = payload
        self.headers = headers or {"content-type": "application/json"}
        self.status_code = status_code
        self.text = json.dumps(payload)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")

    def json(self):
        return self._payload


class RecordingClient:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def post(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.handler(url, json, headers)


def test_jsonrpc_helpers():
    req = jsonrpc_request("tools/list", {}, id=7)
    assert req == {"jsonrpc": "2.0", "method": "tools/list", "id": 7, "params": {}}
    assert jsonrpc_result({"jsonrpc": "2.0", "id": 7, "result": {"tools": []}}) == {"tools": []}
    with pytest.raises(McpError):
        jsonrpc_result({"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "missing"}})


def test_mcp_initialize_tools_list_and_explain(monkeypatch):
    def handler(url, payload, headers):
        assert url == MCP_URL
        assert headers["Authorization"] == "Bearer tok"
        assert headers["mcp-cluster-id"] == "cluster-uuid"
        method = payload["method"]
        if method == "initialize":
            return FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "protocolVersion": "2025-03-26",
                        "serverInfo": {"name": "cockroachdb-cloud"},
                    },
                }
            )
        if method == "tools/list":
            return FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "tools": [
                            {"name": "explain_query"},
                            {"name": "get_table_schema"},
                            {"name": "show_running_queries"},
                            {"name": "list_tables"},
                        ]
                    },
                }
            )
        if method == "tools/call":
            assert payload["params"]["name"] in {
                "explain_query",
                "get_table_schema",
                "show_running_queries",
                "list_tables",
            }
            return FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"content": [{"type": "text", "text": "ok"}]},
                }
            )
        raise AssertionError(method)

    transport = RecordingClient(handler)
    client = McpClient("tok", "cluster-uuid", client=transport)
    init = client.initialize()
    assert init["serverInfo"]["name"] == "cockroachdb-cloud"
    tools = client.tools_list()
    names = {t["name"] for t in tools["tools"]}
    assert "explain_query" in names
    explained = client.explain_query("SELECT 1")
    assert explained["content"][0]["text"] == "ok"
    schema = client.get_table_schema("playbooks")
    assert schema["content"][0]["text"] == "ok"
    call = [c for c in transport.calls if c["json"]["method"] == "tools/call"][0]
    assert call["json"]["params"]["name"] == "explain_query"
    assert call["json"]["params"]["arguments"]["sql"] == "SELECT 1"


def test_mcp_refuses_write_tools():
    transport = RecordingClient(lambda *a: FakeResponse({}))
    client = McpClient("tok", "cid", client=transport)
    with pytest.raises(McpError):
        client.call_tool("insert_rows", {"table": "playbooks"})
    with pytest.raises(McpError):
        client.call_tool("create_table", {})
    with pytest.raises(McpError):
        client.call_tool("create_database", {})
    assert transport.calls == []


def test_mcp_rpc_refuses_write_without_http():
    transport = RecordingClient(lambda *a: FakeResponse({"jsonrpc": "2.0", "id": 1, "result": {}}))
    client = McpClient("tok", "cid", client=transport)
    with pytest.raises(McpError, match="refusing"):
        client.rpc("tools/call", {"name": "insert_rows", "arguments": {}})
    with pytest.raises(McpError, match="refusing"):
        client.rpc("tools/call", {"name": "create_table", "arguments": {}})
    assert transport.calls == []


def test_latest_backup_id_picks_newest():
    parsed = {
        "backups": [
            {"id": "old", "as_of_time": "2026-01-01T00:00:00Z"},
            {"backup_id": "new", "as_of_time": "2026-08-01T10:30:00Z"},
        ]
    }
    assert latest_backup_id(parsed) == "new"
    assert latest_backup_id({"json": parsed}) == "new"
    assert latest_backup_id([{"id": "only"}]) == "only"
    assert latest_backup_id(None) is None


def test_ccloud_backup_list_mocked(monkeypatch):
    class Proc:
        returncode = 0
        stdout = json.dumps(
            {
                "backups": [
                    {"id": "b-old", "as_of_time": "2026-02-01T00:00:00Z"},
                    {"id": "b-new", "as_of_time": "2026-08-01T00:00:00Z"},
                ]
            }
        )
        stderr = ""

    def fake_run(argv, **kwargs):
        assert argv[0] == "ccloud"
        assert argv[1:4] == ["cluster", "backup", "list"]
        assert "-o" in argv and "json" in argv
        assert "create" not in argv
        return Proc()

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", fake_run)
    result = CcloudCli(bin_path="ccloud").run(["cluster", "backup", "list", "-o", "json"])
    assert result["ok"] is True
    assert latest_backup_id(result["json"]) == "b-new"


def test_ccloud_cluster_info_mocked(monkeypatch):
    class Proc:
        returncode = 0
        stdout = json.dumps({"id": "cluster-uuid", "name": "phoenix-demo"})
        stderr = ""

    monkeypatch.setattr(
        "phoenix.ccloud_cli.subprocess.run",
        lambda argv, **kwargs: Proc(),
    )
    out = CcloudCli(bin_path="ccloud", cluster="phoenix-demo").cluster_info()
    assert out["ok"] is True
    assert out["json"]["id"] == "cluster-uuid"


def test_forbidden_create_when_missing(monkeypatch):
    def boom(*_a, **_k):
        raise FileNotFoundError("ccloud")

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", boom)
    out = CcloudCli(bin_path="ccloud").forbidden_create_demo()
    assert out["ok"] is False
    assert out["sqlstate_like"] == "403"
    assert out["error"] == "ccloud not installed or forbidden"


def test_forbidden_create_captures_403(monkeypatch):
    class Proc:
        returncode = 1
        stdout = ""
        stderr = "Error: 403 Forbidden"

    spawned = []

    def fake_run(argv, **kwargs):
        spawned.append(argv)
        return Proc()

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", fake_run)
    out = CcloudCli(bin_path="ccloud").forbidden_create_demo()
    assert spawned == [["ccloud", "cluster", "create"]]
    assert out["ok"] is False
    assert out["sqlstate_like"] == "403"
    assert out["error"] == "ccloud not installed or forbidden"


def test_run_refuses_nonexistent_backup_verb(monkeypatch):
    def fail(*_a, **_k):
        raise AssertionError("subprocess must not run")

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", fail)
    refused = CcloudCli().run(["cluster", "backup", "create"])
    assert refused["ok"] is False
    restore = CcloudCli().run(["cluster", "restore", "create"])
    assert restore["ok"] is False


def test_skills_runtime_loads_triage_playbook():
    assert TRIAGE_NAME in list_skills()
    skill = load("triaging-live-sql-activity")
    assert skill["name"] == TRIAGE_NAME
    assert "EXPLAIN" in skill["description"] or "explain" in skill["body"].lower()
    calls = plan("triaging-live-sql-activity")
    names = [c["name"] for c in calls]
    assert "show_running_queries" in names
    assert "explain_query" in names
    explain = next(c for c in calls if c["name"] == "explain_query")
    sql = explain["arguments"]["sql"]
    assert "tenant_id" in sql and "kind" in sql
    assert "embedding <=> $1" in sql
    assert sql == PLAYBOOK_ANN_SQL


def test_auditor_stub_without_token(monkeypatch):
    monkeypatch.delenv("PHOENIX_MCP_TOKEN", raising=False)
    auditor = Auditor()
    payload = auditor.explain()
    for key in ("ok", "stub", "skill", "tool", "sql", "note"):
        assert key in payload
    assert payload["ok"] is True
    assert payload["stub"] is True
    assert payload["skill"] == TRIAGE_NAME
    assert payload["tool"] == "explain_query"
    assert "embedding <=> $1" in payload["sql"]
    assert payload is auditor.last_explain
    snap = auditor.snapshot_explain()
    assert snap["stub"] is True


def test_auditor_invoke_skill_hits_mcp_when_token_set(monkeypatch):
    monkeypatch.setenv("PHOENIX_MCP_TOKEN", "tok")

    class FakeMcp:
        def explain_query(self, sql: str):
            assert "embedding <=> $1" in sql
            return {"content": [{"type": "text", "text": "vector index"}]}

    auditor = Auditor(mcp=FakeMcp())
    out = auditor.invoke_skill("triaging-live-sql-activity")
    assert out["ok"] is True
    assert out["stub"] is False
    assert out["tool"] == "explain_query"
    assert out["result"]["content"][0]["text"] == "vector index"
    assert any(step["name"] == "explain_query" for step in out["plan"])


def test_backup_posture_uses_list(monkeypatch):
    class Proc:
        def __init__(self, payload):
            self.returncode = 0
            self.stdout = json.dumps(payload)
            self.stderr = ""

    def fake_run(argv, **kwargs):
        if "backup" in argv and "list" in argv:
            return Proc({"backups": [{"id": "bk-9", "as_of_time": "2026-08-17T00:00:00Z"}]})
        if "info" in argv:
            return Proc({"id": "cluster-uuid"})
        raise AssertionError(argv)

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", fake_run)
    posture = Auditor(ccloud=CcloudCli(bin_path="ccloud")).backup_posture()
    assert posture["ok"] is True
    assert posture["latest_backup_id"] == "bk-9"
    assert posture["managed"] is True


def test_source_never_invokes_backup_create():
    for path in SRC.rglob("*.py"):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "backup create" not in line:
                continue
            stripped = line.lstrip()
            assert stripped.startswith("#"), f"{path}:{lineno} must not invoke backup create"
            assert "does not exist" in line.lower(), f"{path}:{lineno} comment must say it does not exist"


def test_unique_sqlstate_is_never_40001():
    unique = classify_sqlstate("23505")
    assert unique["sqlstate"] == "23505"
    assert unique["kind"] == "unique_violation"
    assert unique["not"] == "40001"
    ser = classify_sqlstate("40001")
    assert ser["sqlstate"] == "40001"
    assert ser["kind"] == "serialization_failure"
    assert ser["not"] == "23505"
    auditor = Auditor()
    assert auditor.classify_sqlstate("23505")["sqlstate"] == "23505"
    assert auditor.classify_sqlstate("23505")["not"] == "40001"


def test_source_never_relabels_unique_as_serialization():
    for path in SRC.rglob("*.py"):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "23505" not in line or "40001" not in line:
                continue
            lowered = line.lower()
            assert (
                "not" in lowered
                or "!=" in line
                or "never" in lowered
                or "unclassified" in lowered
            ), f"{path}:{lineno} must not treat 23505 as 40001"


def test_skills_count_only_when_auditor_invokes(monkeypatch):
    reset_invocations()
    assert counted() == []
    assert TRIAGE_NAME in list_skills()
    loaded = load_skill("triaging-live-sql-activity")
    assert loaded["name"] == TRIAGE_NAME
    assert counted() == []
    monkeypatch.delenv("PHOENIX_MCP_TOKEN", raising=False)
    Auditor().explain()
    assert TRIAGE_NAME in counted()


def test_module_backup_list_and_cluster_info(monkeypatch):
    class Proc:
        returncode = 0
        stdout = json.dumps({"backups": [{"id": "bk-mod", "as_of_time": "2026-08-17T00:00:00Z"}]})
        stderr = ""

    monkeypatch.setattr("phoenix.ccloud_cli.subprocess.run", lambda *a, **k: Proc())
    listed = backup_list()
    assert listed["ok"] is True
    assert latest_backup_id(listed["json"]) == "bk-mod"
    info = cluster_info()
    assert info["ok"] is True


def test_auditor_module_explain_is_facade(monkeypatch):
    monkeypatch.delenv("PHOENIX_MCP_TOKEN", raising=False)
    payload = auditor_explain()
    assert payload["stub"] is True
    assert payload["tool"] == "explain_query"
    assert payload["skill"] == TRIAGE_NAME
    race = payload["mcp"]["tools"]["show_running_queries"]["queries"][0]
    assert race["sqlstate_on_race"] == "23505"
    assert race["sqlstate"]["sqlstate"] == "23505"
    assert race["sqlstate"]["not"] == "40001"
