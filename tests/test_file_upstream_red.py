# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The filer behind the daily run against dbt's newest files (#48, rulings
9.2 and 9.4; #54).

`scripts/file_upstream_red.py` reads the run's junit output and files one
issue for the reds not already open under `upstream:dbt`. Every case here
hands `main` a `gh` of its own, a stub that records what it was asked and
answers what the case says, so nothing reads or writes the live repository:
a probe that filed a real issue would have done the act it was meant to
observe. What is shown:

- the filer reads what `tests/dbt_spelling.py` writes: its `FINDING` prefix,
  and a `FetchFailed` message as that module words it, keyed on the pin and
  the revision (two tracked files agree);
- a new red files one issue, under `upstream:dbt` and `area:ci`; a red whose
  key is already open files nothing; and a run holding an open finding and a
  new one files the new one alone;
- it fails closed: a red step with no junit, a junit with nothing red in it,
  or one that does not parse, files under the fail-closed key, and a `gh` that cannot read or write
  issues, or answers what is not a list of issues, ends the run non-zero;
- a body over GitHub's limit drops the full reports and keeps every key, and
  a repository without `area:ci`, or whose labels cannot be read, still gets
  its issue;
- the title passes this repository's title rule, judged by the vendored
  checker.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import dbt_spelling

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A frozen dataclass under `from __future__ import annotations` resolves
    # its field types through `sys.modules[cls.__module__]`.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


filer = _load("file_upstream_red")
titles = _load("check_pr_title")


class Gh:
    """A `gh` that answers each subcommand as told, records every call, and
    refuses the subcommands named in `fail` as `_gh` does a failed call."""

    def __init__(self, issues: Any = (), labels: Sequence[str] = ("upstream:dbt", "area:ci"),
                 fail: Sequence[str] = (), listed: str | None = None) -> None:
        self.issues = list(issues)
        self.labels = labels
        self.fail = fail
        self.listed = listed
        self.calls: list[list[str]] = []
        self.bodies: list[str] = []

    def __call__(self, argv: Sequence[str]) -> str:
        argv = list(argv)
        self.calls.append(argv)
        which = " ".join(argv[:2])
        if which in self.fail:
            raise SystemExit(f"gh {which} failed (1)")
        if which == "issue list":
            return self.listed if self.listed is not None else json.dumps(self.issues)
        if which == "label list":
            return json.dumps([{"name": name} for name in self.labels])
        if which == "issue create":
            self.bodies.append(Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8"))
            return "https://example.invalid/issues/1\n"
        raise AssertionError(f"unexpected gh call: {argv}")

    @property
    def created(self) -> list[list[str]]:
        return [call for call in self.calls if call[:2] == ["issue", "create"]]


def _junit(tmp_path: Path, cases: Sequence[tuple[str, str, str]]) -> Path:
    """A junit file holding one testcase per `(name, kind, message)`."""

    suite = ET.Element("testsuite")
    for name, kind, message in cases:
        case = ET.SubElement(suite, "testcase", classname="tests.test_dbt_spelling", name=name)
        ET.SubElement(case, kind, message=message).text = message
    path = tmp_path / "junit.xml"
    ET.ElementTree(ET.Element("testsuites")).getroot().append(suite)
    path.write_bytes(ET.tostring(suite, encoding="utf-8"))
    return path


def _run(tmp_path: Path, junit: Path, gh: Gh) -> int:
    return int(filer.main(["--junit", str(junit), "--run-url", "https://example.invalid/run"], gh=gh))


def _finding(*findings: str) -> tuple[str, str, str]:
    return ("test_every_kept_key_is_allowed", "failure", "AssertionError: " + dbt_spelling.report(findings))


def _open_with(*keys: str) -> list[dict[str, Any]]:
    return [{"number": 7, "body": "".join(f"<!-- {filer.KEY_MARKER} {key} -->\n" for key in keys)}]


# --- What the filer reads, as tests/dbt_spelling.py writes it (contract) ------

def test_the_filer_reads_findings_by_the_prefix_the_checks_write():
    assert filer.FINDING == dbt_spelling.FINDING


def test_a_failed_fetch_as_dbt_spelling_words_it_is_keyed_on_its_pin_and_revision(tmp_path):
    pin = {"name": "latest_fusion", "repository": "dbt-labs/dbt-jsonschema", "path": "schemas/x.json"}
    message = f'failed on setup with "dbt_spelling.FetchFailed: {dbt_spelling._failure(pin, "abc123", OSError("404"))}"'
    reds = filer.classify(filer.parse_junit(_junit(tmp_path, [("test_a", "error", message), ("test_b", "error", message)])))

    assert {red.key for red in reds} == {"fetch::latest_fusion@abc123"}


# --- Whether an issue is filed (governance) -----------------------------------

def test_a_new_red_files_one_issue_under_both_labels(tmp_path):
    gh = Gh()

    assert _run(tmp_path, _junit(tmp_path, [_finding("one", "two")]), gh) == 0
    assert len(gh.created) == 1
    created = gh.created[0]
    assert [created[i + 1] for i, arg in enumerate(created) if arg == "--label"] == ["upstream:dbt", "area:ci"]
    assert ["issue", "list", "--state", "open", "--label", "upstream:dbt"] == gh.calls[0][:6]


def test_a_red_already_open_files_nothing(tmp_path):
    key = "tests.test_dbt_spelling::test_every_kept_key_is_allowed::one"
    gh = Gh(issues=_open_with(key))

    assert _run(tmp_path, _junit(tmp_path, [_finding("one")]), gh) == 0
    assert gh.created == []


def test_a_new_finding_beside_an_open_one_files_the_new_one_alone(tmp_path):
    gh = Gh(issues=_open_with("tests.test_dbt_spelling::test_every_kept_key_is_allowed::one"))

    assert _run(tmp_path, _junit(tmp_path, [_finding("one", "two")]), gh) == 0
    (body,) = gh.bodies
    new, tracked = body.split("## Already tracked")
    assert f"{filer.KEY_MARKER} tests.test_dbt_spelling::test_every_kept_key_is_allowed::two" in new
    assert "::one -->" not in new and "::one -->" in tracked


def _passing(tmp_path: Path) -> Path:
    path = tmp_path / "passing.xml"
    path.write_text('<testsuite><testcase classname="c" name="test_ok"/></testsuite>', encoding="utf-8")
    return path


def _unparseable(tmp_path: Path) -> Path:
    path = tmp_path / "truncated.xml"
    path.write_text('<testsuite><testcase classname="c" name="test_cut"', encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "junit",
    [
        pytest.param(lambda tmp_path: tmp_path / "absent.xml", id="no junit file"),
        pytest.param(_passing, id="a junit with nothing red"),
        pytest.param(_unparseable, id="a junit that does not parse"),
    ],
)
def test_a_red_step_with_no_failing_test_files_under_the_fail_closed_key(tmp_path, junit):
    gh = Gh()

    assert _run(tmp_path, junit(tmp_path), gh) == 0
    (body,) = gh.bodies
    assert f"<!-- {filer.KEY_MARKER} {filer.NO_RESULTS_KEY} -->" in body


def test_a_gh_that_cannot_read_issues_ends_the_run_red(tmp_path):
    gh = Gh(fail=["issue list"])

    assert _run(tmp_path, _junit(tmp_path, [_finding("one")]), gh) == 1
    assert gh.created == []


def test_a_gh_that_answers_no_list_of_issues_ends_the_run_red(tmp_path):
    gh = Gh(listed='{"message": "Bad credentials"}')

    assert _run(tmp_path, _junit(tmp_path, [_finding("one")]), gh) == 1
    assert gh.created == []


def test_a_gh_that_cannot_write_the_issue_ends_the_run_red(tmp_path):
    gh = Gh(fail=["issue create"])

    assert _run(tmp_path, _junit(tmp_path, [_finding("one")]), gh) == 1


def test_a_body_over_the_limit_drops_the_reports_and_keeps_every_key(tmp_path):
    long = "x" * 2000
    cases = [(f"test_{index}", "failure", f"AssertionError: {long}") for index in range(40)]
    gh = Gh()

    assert _run(tmp_path, _junit(tmp_path, cases), gh) == 0
    (body,) = gh.bodies
    assert len(body) <= filer.BODY_MAX
    assert "<details>" not in body
    assert all(f"{filer.KEY_MARKER} tests.test_dbt_spelling::test_{index} -->" in body for index in range(40))


@pytest.mark.parametrize(
    "gh",
    [
        pytest.param(lambda: Gh(labels=["upstream:dbt"]), id="no area label"),
        pytest.param(lambda: Gh(fail=["label list"]), id="a label read that fails"),
    ],
)
def test_a_repository_without_the_area_label_still_gets_its_issue(tmp_path, gh):
    gh = gh()

    assert _run(tmp_path, _junit(tmp_path, [_finding("one")]), gh) == 0
    (created,) = gh.created
    assert [created[i + 1] for i, arg in enumerate(created) if arg == "--label"] == ["upstream:dbt"]


# --- The title (contract with AGENTS.md's title rule) --------------------------

def test_each_title_the_filer_writes_passes_the_title_rule(tmp_path):
    many = [_finding(*(f"finding {index}" for index in range(30)))]
    long = [("test_every_key_the_schemas_allow_where_a_kept_key_is_read_is_on_a_list", "failure", "AssertionError: x")] * 2
    fetch = [("test_a", "error", "dbt_spelling.FetchFailed: pin 'latest': r p at abc: 404")]
    written = [
        filer.title(filer.classify(filer.parse_junit(_junit(tmp_path, cases))))
        for cases in (many, long, fetch, [_finding("one")])
    ]
    written.append(filer.title(filer.parse_junit(tmp_path / "absent.xml")))

    assert [titles.judge(text) for text in written] == [[]] * len(written), written
