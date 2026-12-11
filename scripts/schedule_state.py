#!/usr/bin/env python3
# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""Whether a scheduled workflow is still running: red when it is not.

Run on every pull request by the `schedule state` job in
`.github/workflows/checks.yml`, about `.github/workflows/dbt-newest.yml`
(#48, ruling 9.5; #54):

    python3 scripts/schedule_state.py --repo <owner>/<repo> --workflow dbt-newest.yml

**Why it exists.** GitHub disables a public repository's scheduled workflows
when no repository activity has occurred in 60 days, and names no notice. A
disabled schedule files nothing, which is also what a quiet dbt looks like,
so without this the daily run could stop unseen. A disable shows on the first
pull request after it.

**Red** when the workflow's `state`, as the workflows API reports it, is not
`active`, or when no scheduled run of it has been created in the last
`MAX_AGE` (#48, ruling 9.6). Only a run of the `schedule` event counts: a
dispatch, forced reds included, shows nothing about whether the schedule
fires. A workflow with no scheduled run on record has had none in that
window, so the job is red on the pull request that adds the workflow and
after the merge until its first scheduled run.

**Fail closed.** A read that fails, or answers what is not the shape read
here, is red, naming what could not be read: a token that cannot see the
workflow gets the same refusal as a workflow that is not there, and neither
is a schedule shown to be running.

**The rulesets and the token.** Whether the job can stop a merge is the
organisation's rulesets' to say (#48, ruling 9.5), and
`gh api repos/catincloud-labs/crosslink/rules/branches/main` reads them. It
reads with the run's own token, and the job is granted `contents: read` for
the checkout and `actions: read` for the workflows API, and nothing else.

`judge` is a pure function of what is read, and `main` takes `gh` as a
callable, so `tests/test_schedule_state.py` shows each arm against a `gh` it
hands in, without a token.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

#: The longest a schedule may go without a run before this is red (#48,
#: ruling 9.5: "no run has happened in two days").
MAX_AGE = timedelta(days=2)

#: The one `state` the workflows API reports for a workflow that runs.
ACTIVE = "active"

#: The only event whose runs count (#48, ruling 9.6).
EVENT = "schedule"

GhRunner = Callable[[Sequence[str]], str]


def judge(state: str, latest_run: datetime | None, now: datetime) -> list[str]:
    """Each reason the schedule is not shown to be running; none when it is."""

    reasons: list[str] = []
    if state != ACTIVE:
        reasons.append(f"its state is {state!r}, not {ACTIVE!r}")
    if latest_run is None:
        reasons.append(f"no run of it by the {EVENT!r} event is on record")
    elif now - latest_run > MAX_AGE:
        reasons.append(
            f"its latest {EVENT!r} run was created at {latest_run.isoformat()}, more than {MAX_AGE} before {now.isoformat()}"
        )
    return reasons


def _gh(argv: Sequence[str]) -> str:
    result = subprocess.run(["gh", *argv], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"gh {' '.join(argv)} failed ({result.returncode}):\n{result.stderr.strip()}")
    return result.stdout


def _object(answer: str, what: str) -> dict[str, Any]:
    try:
        found = json.loads(answer)
    except ValueError as exc:
        raise SystemExit(f"{what} answered what is not JSON: {exc}") from exc
    if not isinstance(found, dict):
        raise SystemExit(f"{what} answered what is not an object: {answer[:200]!r}")
    return found


def _when(value: Any, what: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise SystemExit(f"{what} answered a time that does not read: {value!r}") from exc


def read(gh: GhRunner, repo: str, workflow: str) -> tuple[str, datetime | None]:
    """The workflow's `state` and when its latest scheduled run was created,
    if it has one."""

    found = _object(gh(["api", f"repos/{repo}/actions/workflows/{workflow}"]), "the workflow")
    if not isinstance(found.get("state"), str):
        raise SystemExit(f"the workflow answered no state: {sorted(found)}")
    runs = _object(gh(["api", f"repos/{repo}/actions/workflows/{workflow}/runs?event={EVENT}&per_page=1"]), "its runs")
    listed = runs.get("workflow_runs")
    if not isinstance(listed, list) or not isinstance(runs.get("total_count"), int):
        raise SystemExit(f"its runs answered no list of runs and no count: {sorted(runs)}")
    if not listed:
        return found["state"], None
    first = listed[0]
    created = first.get("created_at") if isinstance(first, dict) else None
    return found["state"], _when(created, "its latest run")


def main(argv: Sequence[str] | None = None, gh: GhRunner = _gh, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--workflow", required=True, help="the workflow's file name")
    args = parser.parse_args(argv)
    at = now or datetime.now(timezone.utc)
    try:
        state, latest = read(gh, args.repo, args.workflow)
    except SystemExit as exc:
        print(f"::error::{args.workflow} could not be read, so its schedule is not shown to be running: {exc}", file=sys.stderr)
        return 1
    reasons = judge(state, latest, at)
    for reason in reasons:
        print(f"::error::{args.workflow}: {reason}", file=sys.stderr)
    if reasons:
        return 1
    print(f"{args.workflow}: state {state}, latest {EVENT!r} run created at {latest.isoformat() if latest else '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
