# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The advisory job on the daily run's schedule (#48, rulings 9.5 and 9.6; #54).

`scripts/schedule_state.py` reads `.github/workflows/dbt-newest.yml`'s
`state` and the time of its latest run, and is red when the state is not
`active` or no scheduled run has been created in two days (#48, rulings 9.5
and 9.6). Each case hands `main` a `gh` of its own that answers as the
workflows API does, filtering by event as it does, so nothing here reads the
live repository. Its arms: red on a state other than `active`, on a latest
scheduled run older than two days, on no run at all, and on a history of
dispatches alone; red on a read that fails or answers what is not the shape
read; and quiet on an active workflow scheduled a day ago. The quiet arm on
the workflow as it runs is read after the merge, after its first scheduled
run.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

#: The time every case reads as now.
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


schedule_state = _load("schedule_state")


def _gh(workflow: Any, runs: Any) -> Any:
    """A `gh api` answering the workflow and its runs, newest first, keeping
    only those of the event the query names, as the API does; `None` refuses
    the read."""

    def gh(argv: Sequence[str]) -> str:
        path = argv[1]
        if workflow is None:
            raise SystemExit(f"gh {' '.join(argv)} failed (1):\ngh: Not Found (HTTP 404)")
        if "/runs" not in path:
            return json.dumps(workflow)
        event = parse_qs(urlsplit(path).query).get("event", [None])[0]
        kept = [{"created_at": at, "event": kind} for at, kind in runs if event in (None, kind)]
        return json.dumps({"total_count": len(kept), "workflow_runs": kept[:1]})

    return gh


def _runs(*created: str, event: str = "schedule") -> list[tuple[str, str]]:
    return [(at, event) for at in created]


def _main(workflow: Any, runs: Any) -> int:
    argv = ["--repo", "o/r", "--workflow", "dbt-newest.yml"]
    return int(schedule_state.main(argv, gh=_gh(workflow, runs), now=NOW))


@pytest.mark.parametrize(
    ("workflow", "runs"),
    [
        pytest.param({"state": "disabled_inactivity"}, _runs("2026-12-10T06:23:00Z"), id="a state other than active"),
        pytest.param({"state": "active"}, _runs("2026-12-08T11:59:00Z"), id="a latest run older than two days"),
        pytest.param({"state": "active"}, _runs(), id="no run on record"),
        pytest.param({"state": "active"}, _runs("2026-12-10T11:00:00Z", event="workflow_dispatch"), id="dispatches alone"),
        pytest.param(None, _runs("2026-12-10T06:23:00Z"), id="a read that fails"),
        pytest.param({"message": "Not Found"}, _runs("2026-12-10T06:23:00Z"), id="an answer with no state"),
    ],
)
def test_the_schedule_is_red_when_it_is_not_shown_to_be_running(workflow, runs):
    assert _main(workflow, runs) == 1


def test_the_schedule_is_quiet_when_it_is_active_and_scheduled_a_day_ago():
    assert _main({"state": "active"}, _runs("2026-12-09T12:00:00Z")) == 0
