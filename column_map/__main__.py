"""CLI 入口：python -m column_map web / demo / doctor。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import typer
import uvicorn

from column_map.adapters.db import DB_PATH, init_db, store
from column_map.app.service import configure_store, dashboard, mapping_view, run_view
from column_map.iface.settings_store import SettingsStore

ROOT = Path(__file__).resolve().parents[1]
settings_store = SettingsStore(
    Path(os.getenv("COLUMN_MAP_SETTINGS", str(ROOT / "data" / "settings.json"))),
    default_unit="行",
    secret_env="COLUMN_MAP_SECRET",
)

app = typer.Typer(help="Column Map：源列到目标列的可重跑映射")


def _boot() -> None:
    init_db()
    configure_store(store)


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    _boot()
    uvicorn.run("column_map.iface.web:app", host=host, port=port, reload=False)


@app.command()
def demo(json_out: bool = False) -> None:
    """用内置联系人样例跑一次映射。"""
    _boot()
    mapping = mapping_view("m-contacts")
    if mapping is None or mapping.get("latest_run") is None:
        raise typer.Exit(code=1)
    run = run_view(mapping["latest_run"]["id"])
    if run is None:
        raise typer.Exit(code=1)
    if json_out:
        payload = {
            "mapping": run["mapping_name"],
            "revision": run["mapping_revision"],
            "summary": {
                "rows": run["row_count"],
                "pass": run["pass_count"],
                "issues": run["issue_count"],
                "output_sha256": run["output_sha256"],
            },
            "issues": run["issues"],
        }
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    typer.echo(
        f"{run['mapping_name']}（revision {run['mapping_revision']}）："
        f"{run['row_count']} 行，{run['pass_count']} 行通过，{len(run['issues'])} 条问题"
    )
    for issue in run["issues"]:
        typer.echo(
            f"- 第 {issue['source_row']} 行 {issue['target_label']}：{issue['message']}"
        )


@app.command()
def doctor(json_out: bool = False) -> None:
    """检查数据库、样例和模型配置；不发送模型请求。"""
    _boot()
    data = dashboard()
    ai = settings_store.ai_view()
    checks = {
        "database": str(DB_PATH),
        "database_exists": DB_PATH.exists(),
        "mappings": data["totals"]["mapping_count"],
        "runs": data["totals"]["run_count"],
        "seed_run": data["runs"][0]["id"] if data["runs"] else None,
        "model_configured": ai["configured"],
        "model_verified": ai["verified"],
        "prompt_exists": (ROOT / "prompts" / "column-map_extract.md").exists(),
    }
    if json_out:
        typer.echo(json.dumps(checks, ensure_ascii=False, indent=2))
    else:
        for key, value in checks.items():
            typer.echo(f"{key}: {value}")


if __name__ == "__main__":
    app()
