import json

from typer.testing import CliRunner

from column_map.__main__ import app

runner = CliRunner()


def test_doctor_outputs_real_counts():
    result = runner.invoke(app, ["doctor", "--json-out"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["mappings"] == 2
    assert payload["runs"] >= 2
    assert payload["prompt_exists"] is True
    assert payload["database_exists"] is True


def test_demo_reports_seed_run_issues():
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0
    assert "联系人导入 · 每月 CRM" in result.stdout
    assert "12 行" in result.stdout
    assert "7 行通过" in result.stdout
    assert "第 4 行" in result.stdout
    assert "日期有歧义" in result.stdout


def test_demo_json_has_reproducible_sha():
    result = runner.invoke(app, ["demo", "--json-out"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["summary"]["rows"] == 12
    assert payload["summary"]["pass"] == 7
    assert len(payload["summary"]["output_sha256"]) == 64
    assert len(payload["issues"]) == 6
