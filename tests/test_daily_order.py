"""Daily task order must not depend on directory traversal or the executor."""

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from gtd_dashboard.parser import TaskParser


@pytest.mark.parametrize("count", [2, 11, 51], ids=["serial", "thread", "process"])
def test_daily_order_preserves_each_occurrence(tmp_path: Path, count: int) -> None:
    files = [tmp_path / f"{date(2026, 1, 1) + timedelta(days=n)}.md" for n in range(count)]
    for file in files:
        file.write_text("- TODO Repeat\n- DONE Repeat\n", encoding="utf-8")

    parser = TaskParser(tmp_path, max_workers=2)
    with patch.object(Path, "glob", return_value=iter(files)):
        tasks = list(parser.parse_all())
    with patch.object(Path, "glob", return_value=reversed(files)):
        assert tasks == list(parser.parse_all(parallel=False))
    assert [(task.source_file, task.line_number) for task in tasks] == [
        (file, line) for file in reversed(files) for line in (1, 2)
    ]
    assert len({task.id for task in tasks}) == 2 * count
