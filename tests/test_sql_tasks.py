"""Parametrized pytest suite verifying all 15 SQL tasks across reference and flawed_subtle variants."""

from __future__ import annotations

import pytest
from sqleval import TASKS, SqlTask, evaluate_task


@pytest.mark.parametrize("task", TASKS, ids=[t.task_id for t in TASKS])
def test_reference_passes_all_checks(task: SqlTask):
    ok, passed, failed, failed_names = evaluate_task(task, "reference")
    assert ok is True, f"{task.task_id} reference failed: {failed_names}"
    assert passed >= 2 and failed == 0


@pytest.mark.parametrize("task", TASKS, ids=[t.task_id for t in TASKS])
def test_flawed_subtle_is_caught(task: SqlTask):
    ok, _, failed, failed_names = evaluate_task(task, "flawed_subtle")
    assert ok is False, f"{task.task_id} flawed_subtle unexpectedly passed!"
    assert failed >= 1 and len(failed_names) >= 1


def test_task_count_and_unique_ids():
    assert len(TASKS) == 15
    assert len({t.task_id for t in TASKS}) == 15
