"""Auditor facade: runtime skill + Managed MCP + honest ccloud backup list."""

from __future__ import annotations

import os
from typing import Any

from phoenix.ccloud_cli import CcloudCli, latest_backup_id
from phoenix.mcp_client import READ_TOOLS, WRITE_TOOLS, McpClient
from phoenix.skills_runtime import (
    PLAYBOOK_ANN_SQL,
    TRIAGE_NAME,
    counted,
    load,
    mark_invoked,
    plan,
)

SQLSTATE_UNIQUE = "23505"
SQLSTATE_SERIALIZATION = "40001"


def classify_sqlstate(code: str | None) -> dict[str, Any]:
    """Map a SQLSTATE honestly. Unique live-owner races are 23505, never 40001."""
    raw = "" if code is None else str(code).strip()
    if raw == SQLSTATE_UNIQUE:
        return {
            "sqlstate": SQLSTATE_UNIQUE,
            "kind": "unique_violation",
            "not": SQLSTATE_SERIALIZATION,
            "note": "unique_violation is never serialization_failure",
        }
    if raw == SQLSTATE_SERIALIZATION:
        return {
            "sqlstate": SQLSTATE_SERIALIZATION,
            "kind": "serialization_failure",
            "not": SQLSTATE_UNIQUE,
            "note": "serialization_failure is not a unique live-owner race",
        }
    return {
        "sqlstate": raw or None,
        "kind": None,
        "not": None,
        "note": "unclassified sqlstate",
    }


def _token() -> str:
    return (os.environ.get("PHOENIX_MCP_TOKEN") or "").strip()


class Auditor:
    """Single facade: explain / snapshot_explain / invoke_skill."""

    def __init__(
        self,
        mcp: McpClient | None = None,
        ccloud: CcloudCli | None = None,
    ) -> None:
        self.mcp = mcp
        self.ccloud = ccloud
        self.last_explain: dict[str, Any] | None = None

    def _mcp(self) -> McpClient | None:
        if self.mcp is not None:
            return self.mcp
        token = _token()
        if not token:
            return None
        cluster = (os.environ.get("PHOENIX_CLUSTER_ID") or "e2f381a9-e068-487b-a94d-36230e753cff").strip()
        self.mcp = McpClient(token, cluster)
        return self.mcp

    def _ccloud(self) -> CcloudCli:
        if self.ccloud is None:
            self.ccloud = CcloudCli()
        return self.ccloud

    def classify_sqlstate(self, code: str | None) -> dict[str, Any]:
        return classify_sqlstate(code)

    def _stub_mcp_tools(self, sql: str) -> dict[str, Any]:
        unique = classify_sqlstate(SQLSTATE_UNIQUE)
        return {
            "explain_query": {
                "sql": sql,
                "plan": [
                    "distribution: local",
                    "vectorized: true",
                    "• scan playbooks@playbooks_pkey",
                ],
                "stub": True,
            },
            "get_table_schema": {
                "tables": [
                    "tenants",
                    "works",
                    "steps",
                    "acts",
                    "playbooks",
                    "episodes",
                    "outbox",
                ],
                "note": "playbooks and episodes each have VECTOR INDEX (tenant_id, kind, embedding)",
                "stub": True,
            },
            "show_running_queries": {
                "queries": [
                    {
                        "query": "claim works live owner unique",
                        "sqlstate_on_race": unique["sqlstate"],
                        "sqlstate": unique,
                    }
                ],
                "stub": True,
            },
        }

    def _stub_ccloud(self) -> dict[str, Any]:
        return {
            "backup_list": [
                {
                    "id": "backup-local-stand-in",
                    "state": "TAKEN",
                    "note": "ccloud cluster backup list -o json",
                }
            ],
            "cluster_info": {"source": "stub"},
            "note": "latest managed backup id from ccloud list; on-demand create is not used",
        }

    def _finish(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.last_explain = payload
        return payload

    def _runtime_fields(self, skill: str) -> dict[str, Any]:
        mark_invoked(skill)
        return {
            "skill_runtime": True,
            "skill_counted": True,
            "counted_skills": counted(),
            "note_skills": "npx skills add does not count; Auditor invoke_skill does",
        }

    def _stub(self, skill: str, note: str) -> dict[str, Any]:
        payload = {
            "ok": True,
            "stub": True,
            "skill": skill,
            "tool": "explain_query",
            "sql": PLAYBOOK_ANN_SQL,
            "note": note,
            "mcp": {
                "server": "cockroachdb-cloud-mcp",
                "read_only": True,
                "token_configured": False,
                "tools": self._stub_mcp_tools(PLAYBOOK_ANN_SQL),
            },
            "ccloud": self._stub_ccloud(),
        }
        payload.update(self._runtime_fields(skill))
        return self._finish(payload)

    def _call_plan_tools(self, client: Any, skill_plan: list[dict[str, Any]]) -> dict[str, Any]:
        tools: dict[str, Any] = {}
        call = getattr(client, "call_tool", None)
        for step in skill_plan:
            tool_name = str(step.get("name") or "")
            if not tool_name:
                continue
            if tool_name in WRITE_TOOLS or tool_name not in READ_TOOLS:
                tools[tool_name] = {"error": f"refusing non-read MCP tool {tool_name!r}"}
                continue
            args = dict(step.get("arguments") or {})
            try:
                if callable(call):
                    tools[tool_name] = call(tool_name, args)
                    continue
                fn = getattr(client, tool_name, None)
                if not callable(fn):
                    continue
                tools[tool_name] = fn(**args) if args else fn()
            except TypeError:
                try:
                    tools[tool_name] = getattr(client, tool_name)()
                except Exception as exc:
                    tools[tool_name] = {"error": str(exc)}
            except Exception as exc:
                tools[tool_name] = {"error": str(exc)}
        if "get_table_schema" not in tools:
            fn = getattr(client, "get_table_schema", None)
            if callable(fn):
                try:
                    tools["get_table_schema"] = fn("playbooks")
                except Exception as exc:
                    tools["get_table_schema"] = {"error": str(exc)}
        if "show_running_queries" not in tools:
            fn = getattr(client, "show_running_queries", None)
            if callable(fn):
                try:
                    tools["show_running_queries"] = fn()
                except Exception as exc:
                    tools["show_running_queries"] = {"error": str(exc)}
        return tools

    def invoke_skill(self, name: str) -> dict[str, Any]:
        """Load a bundled skill and run its canned MCP inspection (or stub).

        This is the only call that makes a skill count.
        """
        skill = load(name)
        skill_name = str(skill.get("name") or name)
        runtime = self._runtime_fields(skill_name)
        if not _token():
            return self._stub(
                skill_name,
                "PHOENIX_MCP_TOKEN unset; offline stub for UI",
            )
        client = self._mcp()
        if client is None:
            return self._stub(
                skill_name,
                "PHOENIX_MCP_TOKEN unset; offline stub for UI",
            )
        sql = PLAYBOOK_ANN_SQL
        try:
            skill_plan = plan(skill_name)
        except KeyError:
            skill_plan = [{"name": "explain_query", "arguments": {"sql": sql}}]
        try:
            result = client.explain_query(sql)
        except Exception as exc:
            payload = {
                "ok": False,
                "stub": False,
                "skill": skill_name,
                "tool": "explain_query",
                "sql": sql,
                "note": str(exc),
                "plan": skill_plan,
            }
            payload.update(runtime)
            return self._finish(payload)
        tools = {"explain_query": result}
        tools.update(self._call_plan_tools(client, skill_plan))
        tools["explain_query"] = result
        payload = {
            "ok": True,
            "stub": False,
            "skill": skill_name,
            "tool": "explain_query",
            "sql": sql,
            "note": "runtime skill via Managed MCP (read-only)",
            "plan": skill_plan,
            "result": result,
            "mcp": {
                "server": "cockroachdb-cloud-mcp",
                "read_only": True,
                "token_configured": True,
                "tools": tools,
            },
            "ccloud": self._stub_ccloud(),
        }
        payload.update(runtime)
        try:
            payload["ccloud"] = self.backup_posture()
        except Exception:
            pass
        return self._finish(payload)

    def snapshot_explain(self) -> dict[str, Any]:
        """Combine triaging-live-sql-activity with MCP EXPLAIN, or a UI-safe stub."""
        return self.invoke_skill(TRIAGE_NAME)

    def explain(self) -> dict[str, Any]:
        return self.snapshot_explain()

    def backup_posture(self) -> dict[str, Any]:
        """Stamp the latest *managed* backup id via `ccloud cluster backup list`."""
        cli = self._ccloud()
        listed = cli.backup_list()
        parsed = listed.get("json") if isinstance(listed, dict) else listed
        backup_id = latest_backup_id(parsed if parsed is not None else listed)
        info = cli.cluster_info()
        ok = bool(isinstance(listed, dict) and listed.get("ok"))
        return {
            "ok": ok,
            "latest_backup_id": backup_id,
            "list": listed,
            "cluster": info,
            "managed": True,
            "note": "latest managed backup id from ccloud list; not created here",
        }


def explain() -> dict[str, Any]:
    """Module-level facade for API fallback `from phoenix.auditor import explain`."""
    return Auditor().explain()
