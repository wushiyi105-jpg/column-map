"""Capture Column Map v0.1.6 AI review UI evidence with local stub + Chromium.

Starts the app and scripts/local_openai_stub.py, then drives the real HTTP
adapter, tool planning, judgment, explanation, memo save and 409 conflict.

    uv run python scripts/capture_review_v016.py
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "assets" / "shots"
EVIDENCE = ROOT / "assets" / "evidence"
SEED_RUN = "run-261130-a"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_app(proc: subprocess.Popen, base: str) -> None:
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"server exited early: {proc.returncode}")
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise SystemExit("server did not become healthy")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shot(page, name: str) -> dict:
    path = SHOTS / f"column-map-v0.1.6-{name}.png"
    page.wait_for_timeout(500)
    page.screenshot(path=str(path), full_page=True, animations="disabled")
    box = page.evaluate(
        "() => ({w: window.innerWidth, h: document.documentElement.scrollHeight, "
        "dw: document.documentElement.scrollWidth, bw: document.body.scrollWidth, "
        "cw: document.documentElement.clientWidth})"
    )
    return {
        "name": name,
        "file": str(path.relative_to(ROOT)).replace("\\", "/"),
        "width": box["w"],
        "height": box["h"],
        "doc_scroll_width": box["dw"],
        "body_scroll_width": box["bw"],
        "client_width": box["cw"],
        "no_horizontal_overflow": box["dw"] <= box["cw"] and box["bw"] <= box["cw"],
        "bytes": path.stat().st_size,
        "sha256": _sha(path),
    }


def main() -> dict:
    SHOTS.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    app_port = _free_port()
    stub_port = _free_port()
    base = f"http://127.0.0.1:{app_port}"
    temp_dir = Path(tempfile.mkdtemp(prefix="column-map-review-"))
    env = os.environ.copy()
    env["COLUMN_MAP_DB"] = str(temp_dir / "review.db")
    env["COLUMN_MAP_SETTINGS"] = str(temp_dir / "settings.json")
    env["COLUMN_MAP_SECRET"] = Fernet.generate_key().decode("utf-8")

    app_proc = subprocess.Popen(
        [sys.executable, "-m", "column_map", "web", "--port", str(app_port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    stub_log = EVIDENCE / "column-map-v0.1.6-stub-trace.jsonl"
    stub_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "local_openai_stub.py"),
         "--port", str(stub_port), "--log", str(stub_log)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    checks: dict = {}
    shots: list[dict] = []
    try:
        _wait_app(app_proc, base)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            desktop = browser.new_context(viewport={"width": 1280, "height": 900})
            page = desktop.new_page()

            page.goto(f"{base}/app/settings/ai")
            page.locator("input[name=base_url]").fill(f"http://127.0.0.1:{stub_port}/v1")
            page.locator("input[name=model]").fill("stub-model")
            page.locator("input[name=api_key]").fill("sk-test-ui")
            with page.expect_navigation():
                page.locator("button:has-text('保存')").click()
            page.wait_for_load_state("networkidle")
            checks["model_configured"] = "待验证" in page.locator("body").inner_text()

            page.goto(f"{base}/app/runs/{SEED_RUN}/review")
            checks["consent_visible"] = "复核前确认" in page.locator("body").inner_text()
            checks["consent_has_scope"] = "源表名" in page.locator("body").inner_text()
            shots.append(shot(page, "review-consent-1280"))

            page.locator("input[name=confirm_send]").check()
            with page.expect_navigation():
                page.locator("button:has-text('开始 AI 复核')").click()
            page.wait_for_load_state("networkidle")
            review_url = page.url
            review_id = review_url.split("/app/reviews/")[1].split("?")[0]
            body = page.locator("body").inner_text()
            checks["review_url"] = review_url
            checks["risk_high"] = "高风险" in body
            checks["has_judgment"] = "判断" in body
            checks["has_explanation"] = "解释" in body
            checks["has_tool_trace"] = "工具轨迹" in body
            checks["has_issue_context"] = "issue_context" in body
            checks["has_mapping_basis"] = "mapping_basis" in body
            checks["has_memo"] = "处置说明" in body
            checks["pending_notice"] = "待核实" in body
            checks["tool_step_count"] = page.locator(".review-table.trace tbody tr").count()
            shots.append(shot(page, "review-1280"))

            stale = desktop.new_page()
            stale.goto(review_url)
            checks["stale_initial_revision"] = stale.locator("input[name=expected_revision]").get_attribute("value")

            memo = page.locator("textarea[name=memo_body]")
            original = memo.input_value()
            memo.fill(original + "\n\n人工复核：先补齐必填缺失行，再核对日期与枚举后复跑。")
            with page.expect_navigation():
                page.locator("button:has-text('保存处置说明')").click()
            page.wait_for_load_state("networkidle")
            checks["saved_banner"] = "处置说明已保存" in page.locator("body").inner_text()
            checks["saved_body"] = "人工复核" in page.locator("textarea[name=memo_body]").input_value()
            shots.append(shot(page, "review-saved-1280"))

            stale.locator("textarea[name=memo_body]").fill("旧页面这次编辑不能丢。")
            with stale.expect_navigation() as nav:
                stale.locator("button:has-text('保存处置说明')").click()
            response = nav.value
            stale.wait_for_load_state("networkidle")
            checks["conflict_http_status"] = response.status if response else None
            checks["conflict_preserved_input"] = "旧页面这次编辑不能丢" in stale.locator("textarea[name=memo_body]").input_value()
            checks["conflict_message"] = "可直接再次保存" in stale.locator("body").inner_text()
            checks["conflict_current_revision"] = stale.locator("input[name=expected_revision]").get_attribute("value")
            shots.append(shot(stale, "review-conflict-409-1280"))

            with stale.expect_navigation():
                stale.locator("button:has-text('保存处置说明')").click()
            stale.wait_for_load_state("networkidle")
            checks["recovered_saved_banner"] = "处置说明已保存" in stale.locator("body").inner_text()
            checks["recovered_body"] = "旧页面这次编辑不能丢" in stale.locator("textarea[name=memo_body]").input_value()
            shots.append(shot(stale, "review-recovered-1280"))

            mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
            mp = mobile.new_page()
            mp.goto(review_url)
            checks["mobile_pending_notice"] = "待核实" in mp.locator("body").inner_text()
            shots.append(shot(mp, "review-390"))

            exported = desktop.request.get(f"{base}/app/reviews/{review_id}.md")
            assert exported.status == 200, exported.status
            (EVIDENCE / "column-map-v0.1.6-review.md").write_bytes(exported.body())
            checks["review_md_status"] = exported.status
            checks["review_md_bytes"] = len(exported.body())
            checks["review_md_sha256"] = hashlib.sha256(exported.body()).hexdigest()
            checks["review_md_has_body"] = "旧页面这次编辑不能丢" in exported.text()
            checks["review_md_has_source"] = "metric:问题条数" in exported.text()

            browser.close()

        out = {
            "version": "v0.1.6",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "base_url": base,
            "seed_run": SEED_RUN,
            "review_id": review_id,
            "checks": checks,
            "shots": shots,
            "shot_count": len(shots),
        }
        (EVIDENCE / "column-map-v0.1.6-review-ui.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return out
    finally:
        stub_proc.terminate()
        app_proc.terminate()
        try:
            stub_proc.wait(timeout=8)
            app_proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            stub_proc.kill()
            app_proc.kill()


if __name__ == "__main__":
    result = main()
    print(json.dumps({k: v for k, v in result.items() if k not in {"shots", "checks"}}, ensure_ascii=False, indent=2))
    print(json.dumps(result["checks"], ensure_ascii=False, indent=2))
