"""Exercise the CLI with a disposable home and synthetic graphs."""

import csv
import io
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from gtd_dashboard.cli import app
from gtd_dashboard.config import DashboardConfig


def run_cli(home: Path, *args: str, seed: int = 1) -> str:
    # DashboardConfig's default graph is evaluated when the module is imported.
    result = subprocess.run(
        [sys.executable, "-m", "gtd_dashboard.cli", *args],
        cwd=home,
        env={
            **os.environ,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONHASHSEED": str(seed),
            "COLUMNS": "240",
        },
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout


@pytest.mark.parametrize("relative", [False, True])
def test_init_persists_selected_graph(tmp_path: Path, relative: bool) -> None:
    garden = tmp_path / "Garden"
    for graph in (garden, tmp_path / "Knowledge"):
        daily = graph / "daily"
        daily.mkdir(parents=True)
        (daily / "2026-01-01.md").write_text(f"- TODO {graph.name} task\n", encoding="utf-8")

    message = run_cli(tmp_path, "init", "--path", garden.name if relative else str(garden))
    config_file = tmp_path / ".gtd-dashboard.yaml"
    assert "Garden" in message
    assert DashboardConfig.from_file(config_file).knowledge_graph_path == garden
    # Discovery from a child directory must still read the original graph.
    tasks = json.loads(run_cli(garden, "export"))
    assert [task["content"] for task in tasks] == ["Garden task"]


def test_init_preserves_config_unless_forced(tmp_path: Path) -> None:
    config = tmp_path / ".gtd-dashboard.yaml"
    original = b"# custom settings\ndefault_stale_days: 45\n"
    config.write_bytes(original)
    run_cli(tmp_path, "init", "--path", "Garden")
    assert config.read_bytes() == original
    run_cli(tmp_path, "init", "--force", "--path", "Garden")
    assert DashboardConfig.from_file(config).knowledge_graph_path == tmp_path / "Garden"
    run_cli(tmp_path, "init", "--force")
    assert DashboardConfig.from_file(config).knowledge_graph_path == tmp_path / "Knowledge"


@pytest.mark.parametrize(
    ("fmt", "filename"), [("json", "tasks.json"), ("csv", "tasks.csv"), ("markdown", "tasks.md")]
)
def test_literal_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fmt: str, filename: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COLUMNS", "32")
    monkeypatch.setenv("FORCE_COLOR", "1")
    title = '[draft] Review "résumé", 🌱 ' + "long title " * 20 + "end"
    daily = tmp_path / "daily"
    daily.mkdir()
    (daily / "2026-01-02.md").write_text(f"- TODO {title}\n- DONE Other\n", encoding="utf-8")
    DashboardConfig(knowledge_graph_path=tmp_path).to_file(tmp_path / ".gtd-dashboard.yaml")
    runner = CliRunner()
    args = ["export", "--format", fmt]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    output = tmp_path / filename
    file_args = [*args, "--output", filename]
    readme = Path(__file__).parents[1] / "README.md"
    assert "gtd-dashboard " + " ".join(file_args) in readme.read_text(encoding="utf-8").splitlines()
    saved = runner.invoke(app, file_args)
    assert saved.exit_code == 0, saved.output
    assert result.stdout_bytes == output.read_bytes() + (b"\n" if fmt == "json" else b"")
    if fmt == "json":
        records = json.loads(result.stdout)
        assert [record["content"] for record in records] == [title, "Other"]
        assert records[0]["display_content"] == title
    elif fmt == "csv":
        assert [row["content"] for row in csv.DictReader(io.StringIO(result.stdout))] == [
            title,
            "Other",
        ]
    else:
        assert f"**TODO**: {title}" in result.stdout


def test_m365_export_is_stable_across_processes(tmp_path: Path) -> None:
    (tmp_path / "daily").mkdir()
    context = tmp_path / "work-context" / "daily"
    context.mkdir(parents=True)
    (context / f"{date.today()}.md").write_text(
        "### To Do - Open / In Focus\n- [ ] Review sample\n"
        '### Flagged / Important Emails\n- "Subject" from Sender\n'
        "### Completed Today\n- [x] Sent sample\n",
        encoding="utf-8",
    )
    DashboardConfig(knowledge_graph_path=tmp_path).to_file(tmp_path / ".gtd-dashboard.yaml")
    first = json.loads(run_cli(tmp_path, "export", "--with-m365", seed=1))
    second = json.loads(run_cli(tmp_path, "export", "--with-m365", seed=2))
    prefixes = ["m365-todo", "m365-email", "m365-done"]
    for task, prefix in zip(first, prefixes, strict=True):
        label, suffix = task["id"].rsplit("-", 1)
        assert label == prefix
        assert len(suffix) == 5
        assert suffix.isdigit()
    assert first == second
