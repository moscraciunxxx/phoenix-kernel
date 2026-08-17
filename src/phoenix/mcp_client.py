"""CockroachDB Cloud Managed MCP client (HTTP JSON-RPC 2.0, read-only)."""

from __future__ import annotations

import json
from typing import Any

import httpx

MCP_URL = "https://cockroachlabs.cloud/mcp"
PROTOCOL_VERSION = "2025-03-26"

# Official Cloud MCP read tools we may call. Writes are never used.
READ_TOOLS = frozenset(
    {
        "get_table_schema",
        "explain_query",
        "show_running_queries",
        "list_tables",
    }
)

WRITE_TOOLS = frozenset(
    {
        "create_database",
        "create_table",
        "insert_rows",
    }
)


class McpError(RuntimeError):
    """JSON-RPC or transport error from the Managed MCP server."""

    def __init__(self, message: str, payload: Any | None = None) -> None:
        super().__init__(message)
        self.payload = payload


def jsonrpc_request(
    method: str,
    params: dict[str, Any] | None = None,
    *,
    id: int = 1,
    notify: bool = False,
) -> dict[str, Any]:
    """Build a JSON-RPC 2.0 request or notification object."""
    payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if not notify:
        payload["id"] = id
    if params is not None:
        payload["params"] = params
    return payload


def jsonrpc_result(body: Any) -> Any:
    """Extract `result` from a JSON-RPC 2.0 response or raise McpError."""
    if not isinstance(body, dict):
        return body
    if body.get("error") is not None:
        err = body["error"]
        if isinstance(err, dict):
            msg = str(err.get("message") or err)
        else:
            msg = str(err)
        raise McpError(msg, payload=body)
    if "result" in body:
        return body["result"]
    return body


def decode_mcp_body(text: str, content_type: str = "") -> Any:
    """Decode a JSON or SSE (`data:`) MCP HTTP body."""
    raw = (text or "").strip()
    if not raw:
        raise McpError("empty MCP response")
    ctype = (content_type or "").lower()
    if "json" in ctype or raw[:1] in "{[":
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    data_lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("data:"):
            data_lines.append(stripped[5:].strip())
    if data_lines:
        blob = "\n".join(data_lines)
        return json.loads(blob)
    return json.loads(raw)


class McpClient:
    """Bearer + `mcp-cluster-id` client for https://cockroachlabs.cloud/mcp."""

    def __init__(
        self,
        token: str,
        cluster_id: str,
        client: httpx.Client | None = None,
    ) -> None:
        self.token = token
        self.cluster_id = cluster_id
        self._client = client or httpx.Client(timeout=20.0)
        self._rpc_id = 0
        self._session_id: str | None = None

    def headers(self) -> dict[str, str]:
        out = {
            "Authorization": f"Bearer {self.token}",
            "mcp-cluster-id": self.cluster_id,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            out["mcp-session-id"] = self._session_id
        return out

    def _next_id(self) -> int:
        self._rpc_id += 1
        return self._rpc_id

    def _refuse_write_call(self, method: str, params: dict[str, Any] | None) -> None:
        """Refuse write / unknown MCP tools before any HTTP is sent."""
        if method != "tools/call":
            return
        name = ""
        if isinstance(params, dict):
            name = str(params.get("name") or "")
        if name in WRITE_TOOLS or name not in READ_TOOLS:
            raise McpError(f"refusing non-read MCP tool {name!r}")

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """POST one JSON-RPC 2.0 request and return the decoded result."""
        self._refuse_write_call(method, params)
        payload = jsonrpc_request(method, params, id=self._next_id())
        response = self._client.post(MCP_URL, json=payload, headers=self.headers())
        session = response.headers.get("mcp-session-id")
        if session:
            self._session_id = session
        if hasattr(response, "raise_for_status"):
            response.raise_for_status()
        ctype = response.headers.get("content-type") or ""
        try:
            body = response.json()
        except Exception:
            body = decode_mcp_body(getattr(response, "text", "") or "", ctype)
        if isinstance(body, str):
            body = decode_mcp_body(body, ctype)
        return jsonrpc_result(body)

    def initialize(self) -> Any:
        return self.rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "phoenix-auditor", "version": "0.1.0"},
            },
        )

    def tools_list(self) -> Any:
        return self.rpc("tools/list", {})

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        if name in WRITE_TOOLS or name not in READ_TOOLS:
            raise McpError(f"refusing non-read MCP tool {name!r}")
        return self.rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )

    def explain_query(self, sql: str) -> Any:
        return self.call_tool("explain_query", {"sql": sql})

    def get_table_schema(self, table: str) -> Any:
        return self.call_tool("get_table_schema", {"table": table})

    def show_running_queries(self) -> Any:
        return self.call_tool("show_running_queries", {})

    def list_tables(self, database: str | None = None) -> Any:
        arguments: dict[str, Any] = {}
        if database:
            arguments["database"] = database
        return self.call_tool("list_tables", arguments)
