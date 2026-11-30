"""用临时数据库重放内置样例，导出可复核的真实产物；不污染 data/。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples"

with tempfile.TemporaryDirectory(prefix="column-map-examples-", ignore_cleanup_errors=True) as temp:
    os.environ["COLUMN_MAP_DB"] = str(Path(temp) / "examples.db")
    from column_map.adapters.db import engine, init_db, store
    from column_map.app.service import (
        configure_store,
        dashboard,
        errors_csv,
        recipe_json,
        run_mapping,
        run_view,
        target_csv,
    )
    from column_map.seed import CONTACTS_SOURCE, ORDERS_SOURCE

    init_db()
    configure_store(store)
    OUT.mkdir(parents=True, exist_ok=True)

    seen = {}
    for mapping_id, run_id, prefix, source, source_name in [
        ("m-contacts", "run-261130-a", "contacts", CONTACTS_SOURCE, "contacts-2611.csv"),
        ("m-orders", "run-261130-b", "orders", ORDERS_SOURCE, "orders-2611.csv"),
    ]:
        run = run_view(run_id)
        if run is None:
            raise SystemExit(f"seed run missing: {run_id}")
        (OUT / f"{prefix}-target.csv").write_text(target_csv(run), encoding="utf-8", newline="")
        (OUT / f"{prefix}-errors.csv").write_text(errors_csv(run), encoding="utf-8", newline="")
        (OUT / f"{prefix}-recipe.json").write_text(recipe_json(run), encoding="utf-8")
        seen[prefix] = {
            "run": run["id"],
            "mapping": run["mapping_name"],
            "revision": run["mapping_revision"],
            "rows": run["row_count"],
            "pass": run["pass_count"],
            "issues": run["issue_count"],
            "output_sha256": run["output_sha256"],
        }

        first = run_view(run_mapping(mapping_id, source, source_name))
        second = run_view(run_mapping(mapping_id, source, source_name))
        if first is None or second is None:
            raise SystemExit("rerun failed")
        if not (first["output_sha256"] == second["output_sha256"] == run["output_sha256"]):
            raise SystemExit(f"determinism check failed for {mapping_id}")

    summary = {
        "product": "column-map",
        "version": "0.1.4",
        "totals": dashboard()["totals"],
        "runs": seen,
        "determinism": "same source + same revision => same output_sha256 (verified twice per mapping)",
    }
    (OUT / "determinism.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("written:", *[str(path.relative_to(ROOT)) for path in sorted(OUT.glob("*")) if path.is_file()], sep="\n- ")
    engine.dispose()

