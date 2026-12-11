#!/usr/bin/env python3
# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""Turn a red run against dbt's newest files into ONE issue here, or nothing.

Run by `.github/workflows/dbt-newest.yml` after the dbt checks have failed
against the newest of dbt's published files (#48, rulings 9.2 and 9.4; #54).
Never by a green run: green is reported nowhere, and this script is not
reached.

    python3 scripts/file_upstream_red.py --junit junit.xml \\
        --revisions dbt-revisions.json --run-url <url> [--dry-run]

**Where it came from.** Ported from catincloud-labs/dagster-dex's
`scripts/file_upstream_red.py` at `2ba28ee`, as this tree's own file (#48,
ruling 9.2): it is not one of the vendored `check_*.py` copies, and a later
change to dagster-dex's file reaches this one only as a port ruled here. The
port keeps the dbt run alone. The run against another repository's `main`,
its label and its coverage guard's key (`_DETAIL` there) have no counterpart
here and were left out.

**The keys.** A fetch that failed is keyed on the pin and the revision it
names, `fetch::<pin>@<revision>` (`mismatch::` for a `PinMismatch`), however
many tests it stopped; the revision keeps an open red at one revision from
absorbing a red at another. A check that found disagreements writes each on
its own line opening with `FINDING`, and each finding is a key of its own,
`<test id>::<finding>`: a second disagreement arriving while the first one's
issue is open is news, and keyed on the test id it would be absorbed. Any
other red is keyed on its test id, which for a parametrised test carries its
parameter.

**Fail closed.** A red step that produced no junit file, or a junit file with
no failing testcase, is not "nothing to report": it is the resolve, the
install or the collection breaking before pytest could judge anything, and
that is the case a red-only run most needs to surface. It is filed under its
own key, `NO_RESULTS_KEY`. A `gh` call that fails, or answers what is not a
list of issues, ends this script non-zero, so the run stays red and says why.

**What is de-duplicated against.** Every OPEN issue carrying `LABEL`, read by
the marker lines this script writes into each body. The issue is also created
with `AREA_LABEL`, which is never read back, so a hand-filed red carrying
`LABEL` alone still counts. A closed issue stops counting: a red that returns
after its issue was closed is news again.

The `gh` calls live in `main` and `_file` alone; everything else is a pure
function of its inputs, so `tests/test_file_upstream_red.py` can show the
keying, the de-duplication and the fail-closed arms against a `gh` it hands
in, without a token and without the live repository.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

#: The label every issue this script files carries, and the label it reads back
#: to find the open ones (#48, ruling 9.4). Its description says the fix lands
#: here. It must exist in the repository, or `gh issue create` refuses the
#: issue and the step's log says so.
LABEL = "upstream:dbt"

#: The area label every issue here carries, added when the issue is created
#: and NEVER read back: de-duplication stays on `LABEL` alone. Optional where
#: `LABEL` is not: a repository without it gets the issue without it, and the
#: run log says so, because a missed label must not cost a red its issue.
AREA_LABEL = "area:ci"

#: The first line of every body, then a blank line. Issues here open with a
#: `Feeds:` line; a red against dbt's newest feeds no epic.
FEEDS_LINE = "Feeds: none (chore)"

#: What opens each line a dbt check writes for one finding.
#: `tests/dbt_spelling.py` holds the same string as `FINDING`, and
#: `tests/test_file_upstream_red.py` holds the two equal.
FINDING = "dbt finding:"
_FINDING_LINE = re.compile(re.escape(FINDING) + r" (.+?)\s*$", re.MULTILINE)

#: A failure to read one of dbt's published files, as `tests/dbt_spelling.py`
#: raises it: either exception's message opens with the pin's name, its
#: repository, its path and the revision read.
_FETCH = re.compile(r"\b(FetchFailed|PinMismatch): pin '([^']+)': \S+ \S+ at (\S+?)(?::| has).*$", re.MULTILINE)

#: The marker line that carries a key in an issue body. An HTML comment renders
#: as nothing, so a reader sees prose and `gh issue list --json body` sees keys.
KEY_MARKER = "dbt-newest-key:"
_KEY_LINE = re.compile(r"<!--\s*" + re.escape(KEY_MARKER) + r"\s*(\S.*?)\s*-->")

#: The key a red run gets when pytest left nothing to key on. Free of any
#: revision, so a persistent failure to resolve is one issue rather than one
#: a day.
NO_RESULTS_KEY = "run::failed-without-a-failing-test"

#: Issue titles take the commit form `type(scope): summary`, at most this long
#: (`AGENTS.md`, *Change workflow*). `scripts/check_pr_title.py` holds the same
#: number for pull requests; the test for this file judges the generated title
#: with that checker rather than trusting the two to agree.
_TITLE_MAX = 100

#: The longest body GitHub accepts for an issue, in characters. A body over it
#: is refused, and the refusal would cost the red its issue, so `body` drops
#: the full reports and cuts each headline to its first line, at most
#: `HEADLINE_MAX` characters, keeping every key.
BODY_MAX = 65536
HEADLINE_MAX = 300

GhRunner = Callable[[Sequence[str]], str]


@dataclass(frozen=True)
class Red:
    """One failing or erroring testcase, or the run itself when there is none.

    `pin` names the pin a failed fetch of dbt's files names, `revision` the
    revision it was read at and `failure` which exception said so, and
    `finding` one finding a dbt check wrote; `classify` sets them.
    """

    test_id: str
    kind: str
    message: str
    text: str
    pin: str = ""
    revision: str = ""
    failure: str = ""
    finding: str = ""

    @property
    def key(self) -> str:
        """The de-duplication key: the id, plus the news when the id hides it."""

        if self.pin:
            prefix = "mismatch" if self.failure == "PinMismatch" else "fetch"
            return f"{prefix}::{self.pin}@{self.revision}"
        if self.finding:
            return f"{self.test_id}::{self.finding}"
        return self.test_id

    @property
    def short_name(self) -> str:
        return self.test_id.rsplit("::", 1)[-1]


@dataclass(frozen=True)
class Plan:
    """What a run's reds mean against the issues already open."""

    new: tuple[Red, ...]
    tracked: tuple[tuple[Red, int], ...]


def parse_junit(path: Path) -> list[Red]:
    """Every failing or erroring testcase in a junit file, in document order.

    A missing file, an unparseable one, or one with nothing red in it yields the
    single fail-closed `Red` under `NO_RESULTS_KEY`: the step was red, so
    something has to be filed, and "pytest reported no failure" is the report.
    """

    if not path.is_file():
        return [_no_results(f"no junit file at {path}: pytest did not get as far as writing one")]
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        return [_no_results(f"junit file at {path} is not well-formed XML: {exc}")]

    reds: list[Red] = []
    for case in root.iter("testcase"):
        classname = case.get("classname", "")
        name = case.get("name", "")
        test_id = f"{classname}::{name}" if classname else name
        for kind in ("failure", "error"):
            node = case.find(kind)
            if node is not None:
                reds.append(Red(test_id, kind, node.get("message", "") or "", (node.text or "").strip()))
    if not reds:
        return [_no_results("the step failed but no testcase in the junit file reports a failure or an error")]
    return reds


def _no_results(why: str) -> Red:
    return Red(NO_RESULTS_KEY, "run", why, "")


def classify(reds: Sequence[Red]) -> list[Red]:
    """`reds`, each failed fetch of dbt's files given its pin, and each
    check's findings one red apiece."""

    found: list[Red] = []
    for red in reds:
        fetch = _FETCH.search(red.message)
        findings = _FINDING_LINE.findall(red.message)
        if fetch:
            found.append(replace(
                red, failure=fetch.group(1), pin=fetch.group(2), revision=fetch.group(3),
                message=fetch.group(0).strip().rstrip('"'),
            ))
        elif findings:
            found.extend(replace(red, finding=finding) for finding in findings)
        else:
            found.append(red)
    return found


def open_issue_keys(issues: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Key -> issue number, read from the marker lines in every open body.

    The lowest issue number wins a key that appears in two bodies, so the
    tracked line points at the issue that was filed first.
    """

    keys: dict[str, int] = {}
    for issue in sorted(issues, key=lambda i: int(str(i.get("number", 0)))):
        number = int(str(issue.get("number", 0)))
        body = str(issue.get("body") or "")
        for found in _KEY_LINE.findall(body):
            keys.setdefault(found, number)
    return keys


def plan(reds: Sequence[Red], open_keys: dict[str, int]) -> Plan:
    """The new reds and the tracked ones, each key once: a failed fetch stops
    every test that reads the file, and is one red."""

    unique = list({r.key: r for r in reversed(reds)}.values())[::-1]
    new = tuple(r for r in unique if r.key not in open_keys)
    tracked = tuple((r, open_keys[r.key]) for r in unique if r.key in open_keys)
    return Plan(new, tracked)


def title(reds: Sequence[Red]) -> str:
    """`type(scope): summary`, at most `_TITLE_MAX` characters. A count
    counts failing tests, not the findings they wrote."""

    first = reds[0]
    tests = {red.test_id for red in reds}
    where = "dbt's newest spelling"
    if first.pin:
        how = "did not match its pin" if first.failure == "PinMismatch" else "could not be read"
        summary = f"dbt's published file for the pin {first.pin} {how}"
    elif first.kind == "run":
        summary = f"the run against {where} failed before pytest reported a test"
    elif len(tests) == 1:
        summary = f"{where} fails {first.short_name}"
    else:
        summary = f"{where} fails {len(tests)} checks, first {first.short_name}"
    # Cut, never elided: `...` reads as a trailing period to the title rule,
    # and the body carries the whole id anyway.
    return f"test(dbt): {summary}"[:_TITLE_MAX].rstrip(" .")


def body(the_plan: Plan, revisions: dict[str, dict[str, str]], run_url: str) -> str:
    """The issue body: what failed, at which of dbt's revisions, and the keys.

    A body longer than `BODY_MAX` is written again without the full reports
    and with each headline cut, saying so, since every key it carries is what
    the next run reads back. One still too long is refused by `gh`, and the
    run ends red saying so.
    """

    full = _body(the_plan, revisions, run_url, reports=True)
    if len(full) <= BODY_MAX:
        return full
    return _body(the_plan, revisions, run_url, reports=False)


def _body(the_plan: Plan, revisions: dict[str, dict[str, str]], run_url: str, reports: bool) -> str:
    omitted = [] if reports else [
        "",
        f"The full reports are left out, and each headline is cut to its first line: whole, "
        f"this body was over the {BODY_MAX} characters GitHub accepts. The run's log holds them.",
    ]
    lines = [
        FEEDS_LINE,
        "",
        "Red-only run of `tests/test_dbt_spelling.py` and `tests/test_dbt_spelling_writes.py` "
        "against the newest of dbt's published files, by `.github/workflows/dbt-newest.yml`. "
        "Filed by `scripts/file_upstream_red.py`, which #54 built.",
        "",
        *_revision_lines(revisions),
        f"- run: {run_url}",
        "",
        "Each red here is a case the owner rules on this issue, on a session's proposal "
        "(#48, ruling 8.4). A pin moves in the change that applies the ruling, to the "
        "revision the red was read at (#48, ruling 10.3).",
        *omitted,
        "",
        "## Failing assertions",
    ]
    for red in the_plan.new:
        lines += _red_section(red, reports)
    if the_plan.tracked:
        lines += ["", "## Already tracked", ""]
        for red, number in the_plan.tracked:
            lines.append(f"- `{red.test_id}` is open as #{number}")
            lines.append(f"<!-- {KEY_MARKER} {red.key} -->")
    return "\n".join(lines) + "\n"


def _revision_lines(revisions: dict[str, dict[str, str]]) -> list[str]:
    """Each pin's revision read, beside the one it is pinned at."""

    if not revisions:
        return ["- dbt's revisions: unknown (the run resolved none). Nothing is inferred in their place."]
    lines = []
    for name, at in sorted(revisions.items()):
        read, pinned = at.get("revision", "?"), at.get("pinned", "?")
        moved = "the pin's own" if read == pinned else f"pinned at `{pinned}`"
        lines.append(f"- `{name}`: {at.get('repository', '?')} at `{read}`, {moved}")
    return lines


def _red_section(red: Red, reports: bool) -> list[str]:
    marker = f"<!-- {KEY_MARKER} {red.key} -->"
    if red.kind == "run":
        return ["", f"### the run itself ({red.message})", marker]
    headline = (red.message if red.pin else red.finding) if red.pin or red.finding else _headline(red)
    if not reports:
        headline = (headline.splitlines() or [""])[0][:HEADLINE_MAX]
    section = ["", f"### `{red.test_id}` ({red.kind})", "", "```text", headline, "```"]
    if red.text and reports and not (red.pin or red.finding):
        section += ["", "<details><summary>full report</summary>", "", "```text", red.text, "```", "", "</details>"]
    section.append(marker)
    return section


def _headline(red: Red) -> str:
    """The line worth reading first: for a collection error, whose junit
    `message` is the bare words "collection failure", the last `E ` line of
    its report; otherwise the message, which carries an assertion whole."""

    e_lines = [line[1:].strip() for line in red.text.splitlines() if line.startswith("E ")]
    if red.kind == "error" and e_lines:
        return e_lines[-1]
    return red.message.strip()


def _gh(argv: Sequence[str]) -> str:
    result = subprocess.run(["gh", *argv], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"gh {' '.join(argv)} failed ({result.returncode}):\n{result.stderr}")
    return result.stdout


def create_labels(gh: GhRunner) -> list[str]:
    """The `--label` values for `gh issue create`: `LABEL`, plus `AREA_LABEL`
    when the repository is read to have it.

    `gh issue create` refuses a label the repository lacks, and refuses the
    whole issue with it. So the area label is checked first and left off when
    it is absent, when the read fails, or when the read comes back empty (an
    empty answer is also what a blind read returns, and leaving the label off
    costs a label where passing it would cost the issue). Each of those says
    so as a workflow warning, so the run summary shows what the issue lacks.
    """

    try:
        names = {str(entry.get("name", "")) for entry in
                 json.loads(gh(["label", "list", "--limit", "1000", "--json", "name"]))}
    except (SystemExit, ValueError, AttributeError, TypeError) as exc:
        # SystemExit: `_gh` on a failed call. ValueError: not JSON. TypeError
        # and AttributeError: JSON that is not a list of objects (`null`, `5`,
        # `[1]`). Each one costs the label, none the issue.
        print(f"::warning::could not read this repository's labels, so the issue is filed "
              f"without {AREA_LABEL}: {exc}", file=sys.stderr)
        return [LABEL]
    if AREA_LABEL not in names:
        print(f"::warning::label {AREA_LABEL} does not exist in this repository "
              f"({len(names)} labels read), so the issue is filed without it", file=sys.stderr)
        return [LABEL]
    return [LABEL, AREA_LABEL]


def open_issues(gh: GhRunner) -> list[dict[str, Any]]:
    """Every open issue carrying `LABEL`, as `gh` lists it; anything that is
    not a list of issues ends the run, since a read that cannot be trusted
    cannot say a red is already filed."""

    answer = gh(["issue", "list", "--state", "open", "--label", LABEL, "--limit", "200", "--json", "number,body"])
    try:
        issues = json.loads(answer)
    except ValueError as exc:
        raise SystemExit(f"gh issue list answered what is not JSON: {exc}") from exc
    if not isinstance(issues, list) or not all(isinstance(issue, dict) for issue in issues):
        raise SystemExit(f"gh issue list answered what is not a list of issues: {answer[:200]!r}")
    return issues


def _revisions(path: Path | None) -> dict[str, dict[str, str]]:
    """The revisions the run read, or none when it resolved none."""

    if path is None or not path.is_file():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def main(argv: Sequence[str] | None = None, gh: GhRunner = _gh) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--junit", required=True, type=Path)
    parser.add_argument("--revisions", type=Path, help="the run's resolved revisions")
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--dry-run", action="store_true", help="render, file nothing")
    args = parser.parse_args(argv)
    try:
        _file(classify(parse_junit(args.junit)), args, gh)
    except SystemExit as exc:
        print(f"::error::filing under {LABEL} failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _file(reds: Sequence[Red], args: argparse.Namespace, gh: GhRunner) -> None:
    """One issue under `LABEL` for what in `reds` is not open under it, or nothing."""

    the_plan = plan(reds, open_issue_keys(open_issues(gh)))
    for red, number in the_plan.tracked:
        print(f"already tracked under {LABEL}: {red.key} -> #{number}", file=sys.stderr)
    if not the_plan.new:
        print(f"every red under {LABEL} is already open; filing nothing", file=sys.stderr)
        return

    # Titled by what is NEW, not by whatever pytest listed first: a tracked red
    # ahead of a new one in the file would otherwise name an issue about the
    # wrong test.
    issue_title = title(the_plan.new)
    issue_body = body(the_plan, _revisions(args.revisions), args.run_url)
    if args.dry_run:
        print(issue_title)
        print(issue_body)
        return
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as handle:
        handle.write(issue_body)
        body_path = handle.name
    label_args = [arg for name in create_labels(gh) for arg in ("--label", name)]
    url = gh(["issue", "create", "--title", issue_title, *label_args, "--body-file", body_path])
    print(f"filed: {url.strip()}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
