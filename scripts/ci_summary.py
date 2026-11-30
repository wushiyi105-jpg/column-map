"""CI 用：把 pytest JUnit 数字写进 step summary，不改变测试结果。"""

from __future__ import annotations

import os
import platform
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    report = ROOT / "pytest.xml"
    if not report.exists():
        print("pytest.xml 不存在，跳过摘要")
        return 0
    root = ET.parse(report).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    tests = sum(int(s.get("tests", 0)) for s in suites)
    failures = sum(int(s.get("failures", 0)) for s in suites)
    errors = sum(int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    passed = tests - failures - errors - skipped
    line = f"collected={tests} passed={passed} failed={failures} errors={errors} skipped={skipped}"
    print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return 0
    python = platform.python_version()
    sha = os.environ.get("GITHUB_SHA", "local")[:12]
    with open(summary, "a", encoding="utf-8") as out:
        out.write(f"### column-map pytest · Python {python}\n\ncommit `{sha}`\n\n`{line}`\n\n")
        out.write("```xml\n")
        out.write(report.read_text(encoding="utf-8"))
        out.write("\n```\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
