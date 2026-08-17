"""Phoenix HTTP API + static cinematic UI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _load_dotenv() -> None:
    path = Path(__file__).resolve().parents[2] / ".env"
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from phoenix.worker import DemoRuntime, TENANT_DEMO, jsonable, work_view, _get_work, _list_steps

_runtime: DemoRuntime | None = None


def get_runtime() -> DemoRuntime:
    global _runtime
    if _runtime is None:
        _runtime = DemoRuntime()
    return _runtime


def reset_state() -> DemoRuntime:
    global _runtime
    _runtime = DemoRuntime()
    return _runtime


def _web_dir() -> Path:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[2] / "web",  # repo: phoenix/src/phoenix/api.py → phoenix/web
        here.parents[1] / "web",  # lambda zip: /var/task/phoenix/api.py → /var/task/web
        Path.cwd() / "web",
        Path("/var/task/web"),
    ]
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return here.parents[2] / "web"


class WorkIn(BaseModel):
    kind: str = "refund"
    payload: dict[str, Any] = Field(default_factory=dict)


def stub_explain(runtime: DemoRuntime) -> dict[str, Any]:
    cluster = os.environ.get("PHOENIX_CLUSTER_ID") or "local-stand-in"
    token_set = bool(os.environ.get("PHOENIX_MCP_TOKEN"))
    works = runtime.snapshot().get("works") or []
    sample = works[0]["id"] if works else "00000000-0000-4000-8000-000000000001"
    return {
        "ok": True,
        "source": "stub",
        "mode": "local stand-in",
        "skill": {
            "name": "triaging-live-sql-activity",
            "loaded": True,
            "runtime": True,
            "note": "Auditor invokes the skill at runtime; npx skills add does not count.",
        },
        "mcp": {
            "server": "cockroachdb-cloud-mcp",
            "cluster_id": cluster,
            "token_configured": token_set,
            "read_only": True,
            "tools": {
                "explain_query": {
                    "sql": (
                        "SELECT id, owner_id, epoch, lease_expires_at, last_commit_ts "
                        "FROM works AS OF SYSTEM TIME last_commit_ts "
                        f"WHERE id = '{sample}'"
                    ),
                    "plan": [
                        "distribution: local",
                        "vectorized: true",
                        "• scan works@works_pkey",
                        "• filter unique live owner (works_one_live_owner)",
                    ],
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
                },
                "show_running_queries": {
                    "queries": [
                        {
                            "query": "INSERT INTO works … live owner unique",
                            "status": "executed",
                            "sqlstate_on_race": "23505",
                        }
                    ]
                },
            },
        },
        "ccloud": {
            "backup_list": [
                {
                    "id": "backup-local-stand-in",
                    "state": "TAKEN",
                    "note": "ccloud cluster backup list -o json",
                }
            ],
            "cluster_info": {"id": cluster, "source": "stub"},
            "cluster_create": {
                "http_status": 403,
                "note": "weak SA denied; managed backups are list-only (no on-demand create verb)",
            },
        },
        "tenant_id": TENANT_DEMO,
    }


def run_explain(runtime: DemoRuntime) -> dict[str, Any]:
    """Prefer Auditor().explain(); keep stub fallback for offline / UI."""
    try:
        from phoenix.auditor import Auditor

        auditor = Auditor()
        result = auditor.explain()
        if isinstance(result, dict):
            result.setdefault("ok", True)
            result.setdefault("source", "stub" if result.get("stub") else "auditor")
            if "ccloud" not in result:
                try:
                    result["ccloud"] = auditor.backup_posture()
                except Exception:
                    result["ccloud"] = stub_explain(runtime).get("ccloud")
            if "mcp" not in result:
                result["mcp"] = stub_explain(runtime).get("mcp")
            return result
        return {"ok": True, "source": "auditor", "result": jsonable(result)}
    except Exception:
        return stub_explain(runtime)


def create_app() -> FastAPI:
    app = FastAPI(title="Phoenix", version="0.1.0", docs_url="/api/docs")
    web = _web_dir()

    @app.get("/health")
    def health() -> dict[str, Any]:
        rt = get_runtime()
        return {
            "ok": True,
            "service": "phoenix",
            "store": rt.mode,
            "mcp": "live" if os.environ.get("PHOENIX_MCP_TOKEN") else "local stand-in",
        }

    @app.get("/api/snapshot")
    def snapshot() -> dict[str, Any]:
        return get_runtime().snapshot()

    @app.post("/api/work")
    def spawn_work(body: WorkIn | None = None) -> dict[str, Any]:
        body = body or WorkIn()
        rt = get_runtime()
        work = rt.create_work(kind=body.kind, payload=body.payload)
        return {"ok": True, "work": work_view(work, _list_steps(rt.store))}

    @app.post("/api/tick")
    def tick() -> dict[str, Any]:
        result = get_runtime().tick()
        return {"ok": True, **result}

    @app.post("/api/kill/{work_id}")
    def kill(work_id: str) -> dict[str, Any]:
        rt = get_runtime()
        if _get_work(rt.store, work_id) is None:
            raise HTTPException(status_code=404, detail="work not found")
        work = rt.kill(work_id)
        return {
            "ok": True,
            "killed": True,
            "work": work_view(work, _list_steps(rt.store)) if work is not None else None,
        }

    @app.post("/api/double-claim/{work_id}")
    def double_claim(work_id: str) -> dict[str, Any]:
        rt = get_runtime()
        if _get_work(rt.store, work_id) is None:
            raise HTTPException(status_code=404, detail="work not found")
        result = rt.double_claim(work_id)
        return result

    @app.post("/api/explain")
    def explain() -> dict[str, Any]:
        rt = get_runtime()
        payload = run_explain(rt)
        rt.last_explain = payload
        skill = payload.get("skill") if isinstance(payload, dict) else None
        skill_name = skill.get("name") if isinstance(skill, dict) else skill
        rt.emit("explain", f"EXPLAIN source={payload.get('source')} skill={skill_name}")
        return payload

    def _static(name: str, media: str) -> Response:
        data = (web / name).read_bytes()
        return Response(
            content=data,
            media_type=media,
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    @app.get("/", include_in_schema=False)
    def index() -> Response:
        return _static("index.html", "text/html; charset=utf-8")

    @app.get("/app.js", include_in_schema=False)
    def app_js() -> Response:
        return _static("app.js", "application/javascript; charset=utf-8")

    @app.get("/styles.css", include_in_schema=False)
    def styles_css() -> Response:
        return _static("styles.css", "text/css; charset=utf-8")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> JSONResponse:
        return JSONResponse(status_code=204, content=None)

    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run("phoenix.api:app", host="127.0.0.1", port=8787, reload=False)


if __name__ == "__main__":
    main()
