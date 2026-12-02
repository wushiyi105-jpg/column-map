"""用真实 Uvicorn + Playwright 抓取 v0.1.4 页面证据，并录制一段实际操作 GIF。

运行：uv run python scripts/capture_ui.py
产物：assets/shots/column-map-*.png、assets/demo.gif
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "assets" / "shots"
ARTIFACTS = ROOT / "artifacts"
BASE = "http://127.0.0.1:8027"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait(proc: subprocess.Popen) -> None:
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"server exited early: {proc.returncode}")
        try:
            if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise SystemExit("server did not become healthy")


def _shot(page: Page, name: str, *, full: bool = False) -> None:
    page.wait_for_timeout(600)
    page.screenshot(path=str(SHOTS / name), full_page=full, animations="disabled")
    print("shot", name)


def _assert_no_overflow(page: Page) -> None:
    width = page.evaluate("document.body.scrollWidth")
    view = page.evaluate("window.innerWidth")
    page.evaluate("window.scrollTo(9999, 0)")
    moved = page.evaluate("window.scrollX")
    if width > view + 1 or moved != 0:
        raise AssertionError(f"horizontal overflow: {page.url} body={width} viewport={view} scrollX={moved}")


def _submit_form(page: Page, action: str) -> None:
    page.locator(f'form[action="{action}"]').first.evaluate("form => form.submit()")
    page.wait_for_load_state("networkidle")


def main() -> None:
    global BASE
    SHOTS.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for old in SHOTS.glob("column-map-*.png"):
        if "v0.1.6-review" in old.name:
            continue
        old.unlink()
    port = _free_port()
    BASE = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    temp_dir = tempfile.mkdtemp(prefix="column-map-ui-")
    env["COLUMN_MAP_DB"] = str(Path(temp_dir) / "ui.db")
    env["COLUMN_MAP_SETTINGS"] = str(Path(temp_dir) / "settings.json")
    env["COLUMN_MAP_SECRET"] = Fernet.generate_key().decode("utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "column_map", "web", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait(proc)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
            page = context.new_page()

            page.goto(f"{BASE}/")
            _shot(page, "column-map-landing-1280.png", full=True)

            page.goto(f"{BASE}/app")
            _shot(page, "column-map-workbench-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings")
            _shot(page, "column-map-mappings-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings/m-contacts")
            _shot(page, "column-map-mapping-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings/m-contacts/edit")
            _shot(page, "column-map-edit-1280.png", full=True)

            page.goto(f"{BASE}/app/runs/run-261130-a")
            _shot(page, "column-map-run-1280.png", full=True)

            page.goto(f"{BASE}/app/runs")
            _shot(page, "column-map-runs-1280.png", full=True)

            page.goto(f"{BASE}/app/imports/new")
            _shot(page, "column-map-import-1280.png", full=False)
            page.fill('input[name="name"]', "联系人导入 · 12 月批次")
            page.fill('input[name="source_name"]', "contacts-2612.csv")
            page.click('button[type="submit"]')
            page.wait_for_url("**/app/imports/preview")
            assert "电话#2" in page.content()
            _shot(page, "column-map-import-preview-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings/m-contacts/run")
            page.click('button:has-text("试跑前 5 行")')
            page.wait_for_load_state("networkidle")
            assert "哪些值能过" in page.content()
            _shot(page, "column-map-preview-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings/m-contacts/edit")
            page.evaluate("document.querySelector('input[name=base_revision]').value='0'")
            _submit_form(page, "/app/mappings/m-contacts")
            assert "409" in page.content()
            _shot(page, "column-map-conflict-1280.png", full=True)

            page.goto(f"{BASE}/app/mappings/m-contacts/run")
            page.fill('textarea[name="text"]', "姓名,电话\n张三,138")
            page.click('button:has-text("试跑前 5 行")')
            page.wait_for_load_state("networkidle")
            assert "源列不存在" in page.content()
            _shot(page, "column-map-error-1280.png", full=True)

            page.goto(f"{BASE}/app/schemas")
            _shot(page, "column-map-schemas-1280.png", full=True)

            page.goto(f"{BASE}/app/assistant")
            _shot(page, "column-map-assistant-1280.png", full=True)

            page.goto(f"{BASE}/app/settings")
            _shot(page, "column-map-settings-1280.png", full=True)

            page.goto(f"{BASE}/no-such-page")
            _shot(page, "column-map-404-1280.png", full=False)
            context.close()

            mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
            mpage = mobile.new_page()
            for path, name in (
                ("/", "column-map-landing-390.png"),
                ("/app", "column-map-workbench-390.png"),
                ("/app/mappings/m-contacts", "column-map-mapping-390.png"),
                ("/app/runs/run-261130-a", "column-map-run-390.png"),
            ):
                mpage.goto(f"{BASE}{path}")
                _assert_no_overflow(mpage)
                _shot(mpage, name, full=True)
            mobile.close()

            tablet = browser.new_context(viewport={"width": 768, "height": 900}, device_scale_factor=1)
            tpage = tablet.new_page()
            for path, name in (
                ("/app", "column-map-workbench-768.png"),
                ("/app/runs/run-261130-a", "column-map-run-768.png"),
            ):
                tpage.goto(f"{BASE}{path}")
                _assert_no_overflow(tpage)
                _shot(tpage, name, full=True)
            tablet.close()

            small = browser.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=1)
            spage = small.new_page()
            for path, name in (
                ("/app", "column-map-workbench-360.png"),
                ("/app/runs/run-261130-a", "column-map-run-360.png"),
            ):
                spage.goto(f"{BASE}{path}")
                _assert_no_overflow(spage)
                _shot(spage, name, full=True)
            small.close()

            # 真实操作录屏：工作台 -> 编辑接线 -> 试跑五行 -> 错误行 -> 运行结果。
            video_dir = ARTIFACTS / "video"
            video_dir.mkdir(exist_ok=True)
            rec = browser.new_context(
                viewport={"width": 1280, "height": 800},
                record_video_dir=str(video_dir),
                record_video_size={"width": 1280, "height": 800},
            )
            rp = rec.new_page()
            rp.goto(f"{BASE}/app")
            rp.wait_for_timeout(1200)
            rp.click("text=编辑映射")
            rp.wait_for_timeout(1400)
            rp.fill('input[name="note"]', "录屏：把生日固定为 mdy")
            rp.select_option('select[name="transform__birthday"]', "date")
            rp.fill('input[name="params__birthday"]', "format=mdy")
            rp.wait_for_timeout(1400)
            rp.goto(f"{BASE}/app/mappings/m-contacts/run")
            rp.wait_for_timeout(800)
            rp.click('button:has-text("试跑前 5 行")')
            rp.wait_for_url("**/app/mappings/m-contacts/preview")
            rp.wait_for_timeout(1800)
            rp.locator("#row-4").scroll_into_view_if_needed()
            rp.wait_for_timeout(1800)
            rp.goto(f"{BASE}/app/runs/run-261130-a")
            rp.wait_for_timeout(1200)
            rp.locator("#row-4").scroll_into_view_if_needed()
            rp.wait_for_timeout(2200)
            video_path = rp.video.path()
            rec.close()
            browser.close()
        _make_gif(Path(video_path))
        print("done")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()


def _make_gif(video: Path) -> None:
    target = ROOT / "assets" / "demo.gif"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video),
            "-vf", "fps=2.5,scale=960:-1:flags=lanczos",
            "-t", "20",
            "-loop", "0", str(target),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("gif", target, target.stat().st_size)


if __name__ == "__main__":
    main()

