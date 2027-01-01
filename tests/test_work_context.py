"""Snapshot selection for offline work-context notes."""

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from gtd_dashboard.aggregator import TaskAggregator
from gtd_dashboard.models import TaskStatus
from gtd_dashboard.parser import TaskParser
from gtd_dashboard.work_context import WorkContextMerger, WorkContextParser

OPEN = "### To Do - Open / In Focus\n- [ ] "
CHECKED = "### To Do - Open / In Focus\n- [x] "
COMPLETED = "### Completed Today\n- [x] "


def test_both_parsers_skip_a_missing_note(tmp_path: Path) -> None:
    missing = tmp_path / "2026-01-01.md"
    assert TaskParser(tmp_path).parse_single(missing) == []
    assert WorkContextParser(tmp_path).parse_file(missing) == []


@pytest.mark.parametrize(
    ("before", "after", "status"),
    [
        (OPEN, CHECKED, TaskStatus.DONE),
        (CHECKED, OPEN, TaskStatus.TODO),
        (OPEN, COMPLETED, TaskStatus.DONE),
        (COMPLETED, OPEN, TaskStatus.TODO),
    ],
    ids=["checked", "unchecked", "completed", "reopened"],
)
def test_newest_snapshot_wins_in_either_file_order(
    tmp_path: Path, before: str, after: str, status: TaskStatus
) -> None:
    older = tmp_path / "2025-12-31.md"
    newer = tmp_path / "2026-01-01.md"
    older.write_text(f"{before}Review   SAMPLE\n", encoding="utf-8")
    newer.write_text(f"{after}Review sample\n", encoding="utf-8")
    for order in ([older, newer], [newer, older]):
        with patch.object(Path, "glob", return_value=iter(order)):
            tasks = WorkContextMerger([], tmp_path, days=None).merge()
        assert len(tasks) == 1
        assert tasks[0].status == status
        assert tasks[0].source_file == newer
        assert tasks[0].date.isoformat() == "2026-01-01T00:00:00"
        assert tasks[0].content == "[M365 todo] Review sample"
        assert TaskAggregator(tasks).active() == (tasks if status == TaskStatus.TODO else [])


def test_keep_local_tasks_and_existing_match_boundaries(tmp_path: Path) -> None:
    note = tmp_path / "2026-01-01.md"
    note.write_text("- TODO File report\n- TODO File report\n", encoding="utf-8")
    local = TaskParser(tmp_path).parse_single(note)
    context = tmp_path / "context"
    context.mkdir()
    today = date.today()
    (context / f"{today}.md").write_text(
        f"{OPEN}File report draft\n{COMPLETED}File report\n- [x] File report draft\n",
        encoding="utf-8",
    )
    (context / f"{today - timedelta(days=10)}.md").write_text(
        f"{OPEN}Outside the window\n", encoding="utf-8"
    )

    tasks = WorkContextMerger(local, context).merge()
    assert len(tasks) == 3
    assert tasks[:2] == local
    assert tasks[0].id != tasks[1].id
    assert tasks[2].content == "[M365 todo] File report draft"
    # Within one snapshot, keep the existing first occurrence.
    assert all(task.status == TaskStatus.TODO for task in tasks)
