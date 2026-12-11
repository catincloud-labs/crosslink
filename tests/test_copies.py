# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The values written in more than one place, counted or held equal.

#56's decision 8 has each copy of a registry held equal to its home by a
test, kept independent on purpose with a comment saying why, or removed; and
a value that moves held by counting where it appears, `uv.lock` among those
places, each so counted held to one version across its sites (ruling 8.1).
Ruling 8.2 disposes of the copies this file holds:

  - the `ration` pin and the package version are counted per file, by
    spelling, and each is held to one version across its sites. No version
    is written here: each is read off its sites, so a bump never edits this
    file, and a site added or removed does;
  - an exact tool pin is written at one site, and joins the count once it is
    written at a second, in the same file, another or `uv.lock` (ruling 8.1,
    as its correction of 2026-12-10 reads);
  - the interpreters: the classifiers, the floor of `requires-python`, the
    two `tests` jobs of `checks.yml` and the loop in `release.yml` name one
    set, and every place a Python minor is written is counted per file. A
    minor is written here only as the number after `3.`, a key of the count,
    so this file does not count itself;
  - the request timeout is one value in the producer and the comparer;
  - the module lists in `README.md`'s *Layout* and in
    `src/crosslink/PROVENANCE.md` each name exactly the modules under
    `src/crosslink`;
  - the statuses `docs/adr/0000-template.md` offers are exactly
    `VALID_STATUSES` in `scripts/adr_preconditions.py`.

Every tracked file that reads as text is scanned, not a list of the files
expected to hold a site, so a site added to a file nobody thought of is
found. The history homes are left out: `CHANGELOG.md` and any tracked
`*.history.md`, whose entries are records of their day, each moved in
verbatim, so an entry naming an old version stays true and is not a site.
"""

from __future__ import annotations

import ast
import functools
import re
import subprocess
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from crosslink import produce, serve

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "crosslink"

# The values that move, each a distribution's name as an index reads it.
_RATION = "catincloud-ration"
_PACKAGE = "catincloud-crosslink"

# A version as it is written at a site: a digit, then digits, letters and
# dots. A placeholder such as `<version>` is not one, and is not a site.
_VERSION = r"([0-9][0-9A-Za-z.]*[0-9A-Za-z])"


def _spellings(name: str) -> tuple[re.Pattern[str], ...]:
    """The ways a site writes `name`'s version, each capturing the version.

    A requirement (`name==V`, an extra allowed); a TOML table that opens
    with the name and the version, as `[project]` and the lock's
    `[[package]]` do; the lock's specifier for a requirement on the name;
    and one of the name's files on the index, whose file name carries the
    version. A provenance URL on `pypi.org/integrity/`, such as the one
    `publish.yml`'s `rehearse-arms` reads, names one fixed upload that an
    arm checks and does not move with the pin, so only the index's file
    host is read.
    """

    escaped = re.escape(name).replace(r"\-", "[-_]")
    files = re.escape(name.replace("-", "_"))
    return (
        re.compile(rf"(?<![\w.-]){escaped}(?:\[[^\]]*\])?\s*==\s*{_VERSION}"),
        re.compile(rf'^name = "{re.escape(name)}"\r?\nversion = "{_VERSION}"', re.M),
        re.compile(rf'name = "{re.escape(name)}"[^}}\n]*specifier = "=={_VERSION}"'),
        re.compile(rf"files\.pythonhosted\.org/\S*?/{files}-{_VERSION}(?:\.tar\.gz|-py)"),
    )


# The package's own version is also written as `__version__`.
_DUNDER_VERSION = re.compile(rf'^__version__\s*=\s*"{_VERSION}"', re.M)

# The sites of each value, per file and per value: a registry whose home is
# this test (#56, ruling 8.1), compared both ways with what the scan finds.
# Each count is of sites, not of a version, so a bump moves none of them; a
# site added or removed moves one, and says so in the change that moves it.
_EXPECTED_SITES: dict[str, dict[str, int]] = {
    # The `service` extra's requirement, and the `[project]` table's version:
    # each value's home.
    "pyproject.toml": {_RATION: 1, _PACKAGE: 1},
    # `__version__`, which the `build` job holds to the `[project]` version
    # in the wheel it builds.
    "src/crosslink/__init__.py": {_PACKAGE: 1},
    # The lock: for `ration`, the specifier of the requirement, the locked
    # package's version, and its sdist's and wheel's file names; for this
    # package, its own `[[package]]` entry. `uv run --frozen` installs what
    # the lock says without reading `pyproject.toml` against it, so a pin
    # moved there and not here is installed at the old version.
    "uv.lock": {_RATION: 4, _PACKAGE: 1},
}

# An exact pin of any distribution: a requirement, `name==V`, an extra
# allowed; or the lock's specifier for a requirement on a name, which is
# where a pin written in `pyproject.toml` has its copy.
_EXACT_PINS = (
    re.compile(rf"(?<![\w.-])([A-Za-z][A-Za-z0-9._-]*)(?:\[[^\]]*\])?=={_VERSION}"),
    re.compile(rf'name = "([^"]+)"[^}}\n]*specifier = "=={_VERSION}"'),
)

# The exact pins that quote a past measurement and install nothing, each as
# its file, its distribution and the version it quotes, with its reason. A
# registry whose home is this test, held both ways: each is found at its
# site, and only the sites listed here are left out of the pins.
_QUOTED_PINS = {
    ("scripts/power_of_ten_requirements.txt", "mypy", "1.14.1"): (
        "a comment naming the version the coding standard's record measured,"
        " which decision 8's correction reads as no pin; the file is vendored"
    ),
}

# A Python 3.1x minor, not inside a longer version: a tool's `30.13.0` is not
# an interpreter. A patch release is counted under its minor, and only the
# minor's number is captured.
_MINOR = re.compile(r"(?<![0-9.])3\.(1[0-9])(?:\.[0-9]+)?(?![0-9]|\.[0-9])")

# Read past before a minor is looked for: a URL, whose file names carry
# their own versions, and a `version = "..."` value, which is a package's own
# version in a lock or a `[project]` table, never an interpreter.
_NOT_INTERPRETERS = re.compile(r'https?://\S+|(?<![\w-])version = "[^"]*"')

# Every place a Python minor is written, per file and per minor, keyed by the
# number after `3.` (#56, ruling 8.2, which counts these under ruling 8.1).
# A registry whose home is this test, compared both ways with the scan. It
# is a superset, read by pattern: a few mentions are facts about Python or
# about another project rather than claims about this package, and they are
# counted with the rest, since telling them apart is a reading. When the set
# of interpreters moves, every file here is one to read.
_EXPECTED_INTERPRETERS: dict[str, dict[int, int]] = {
    # Vendored copies and a shared release script: `tomllib`'s minor and a
    # traceback's format, facts about Python.
    ".github/release/check-version.sh": {11: 1},
    "scripts/check_closing_keywords.py": {11: 1},
    "scripts/test_check_closing_keywords.py": {11: 1},
    # The two `tests` jobs' `--python` sites, the second one's name, the
    # comments that state the set, and `power of ten`'s `python-version`.
    ".github/workflows/checks.yml": {12: 5, 13: 6},
    # The two `--python` sites of the run against dbt's newest, which
    # `dbt-newest.yml` says are the `tests` job's interpreter.
    ".github/workflows/dbt-newest.yml": {12: 2},
    # The `python-version` of the `build` and `rehearse-arms` jobs.
    ".github/workflows/publish.yml": {13: 2},
    # The loop over the classifiers' interpreters, and its comment.
    ".github/workflows/release.yml": {12: 1, 13: 2},
    # The suite's command and the prose that names its two interpreters.
    "CONTRIBUTING.md": {12: 2, 13: 2},
    # The suite's command, the same suite with no project environment, and
    # the producer's dry run.
    "README.md": {12: 3},
    # The floor, the classifiers, and the comments on them; the minors
    # outside the set are dagster's own range, quoted.
    "pyproject.toml": {10: 1, 12: 7, 13: 6, 14: 1, 15: 1},
    # This package's floor, beside dagster-dex's.
    "src/crosslink/PROVENANCE.md": {10: 1, 12: 1},
    # The lock's `requires-python`, and the markers dependencies carry.
    "uv.lock": {12: 1, 13: 3},
}

# The names `src/crosslink/PROVENANCE.md` gives files of dagster-dex that
# this package has no module of, each with its reason. A registry whose home
# is this test, held both ways: each is named there, and none is a module
# here. The table's second column is dagster-dex's, and is not read; the
# paths in its command are read only under `src/crosslink/`.
_DAGSTER_DEX_ONLY = {
    "dex.py": "the mapping onto the dex engine, which this package left out",
    "artifact.py": "the transport that carries a reduced project as a file, left out",
}


def _tracked() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return [line for line in result.stdout.splitlines() if line]


def _is_history_home(name: str) -> bool:
    return name == "CHANGELOG.md" or name.endswith(".history.md")


@functools.lru_cache(maxsize=1)
def _texts() -> tuple[tuple[str, str], ...]:
    """Every tracked file that reads as text, but the history homes."""

    found: list[tuple[str, str]] = []
    for name in _tracked():
        path = ROOT / name
        if _is_history_home(name) or not path.is_file():
            continue
        try:
            found.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
    return tuple(found)


def _value_sites() -> dict[str, dict[str, list[str]]]:
    """Each value's versions as its sites write them, per file."""

    patterns = {
        _RATION: _spellings(_RATION),
        _PACKAGE: (*_spellings(_PACKAGE), _DUNDER_VERSION),
    }
    found: dict[str, dict[str, list[str]]] = {}
    for name, text in _texts():
        for value, spellings in patterns.items():
            versions = [m.group(1) for p in spellings for m in p.finditer(text)]
            if versions:
                found.setdefault(name, {})[value] = versions
    return found


def test_the_pin_and_the_version_are_written_where_this_test_counts_them() -> None:
    """Per file and per value, both ways (#56, ruling 8.1)."""

    found = {
        name: {value: len(versions) for value, versions in values.items()}
        for name, values in _value_sites().items()
    }
    assert found == _EXPECTED_SITES, (
        "the sites of the `ration` pin or of the package version moved, by"
        f" file.\n  expected: {_EXPECTED_SITES}\n  found:    {found}\n"
        "Count a site added or removed in `_EXPECTED_SITES` in the same change,"
        " with what it is."
    )


def test_the_pin_and_the_version_each_name_one_version() -> None:
    """Each value is one version at every site (#56, ruling 8.1).

    The count sees a site added or removed, never one whose version moved,
    so a pin moved in `pyproject.toml` and not in `uv.lock` reads green
    there and red here.
    """

    versions: dict[str, set[str]] = {_RATION: set(), _PACKAGE: set()}
    where: dict[str, list[str]] = {_RATION: [], _PACKAGE: []}
    for name, values in _value_sites().items():
        for value, found in values.items():
            versions[value].update(found)
            where[value].extend(f"{name}: {version}" for version in found)
    split = {value: where[value] for value, seen in versions.items() if len(seen) != 1}
    assert not split, (
        f"a value names more than one version, or none, across its sites: {split}."
        " Move every site in the same change."
    )


def test_an_exact_tool_pin_is_written_at_one_site() -> None:
    """A tool pinned exactly at a second site joins the count (ruling 8.1).

    A second site is a second place, in the same file or another, `uv.lock`
    among them. Read 2026-12-10, each exact tool pin was written once, so
    none is counted (decision 8's correction). The counted values are left
    out: the count holds them.
    """

    sites: dict[str, list[str]] = {}
    for name, text in _texts():
        for pattern in _EXACT_PINS:
            for match in pattern.finditer(text):
                distribution = match.group(1).lower().replace("_", "-")
                if distribution not in (_RATION, _PACKAGE):
                    sites.setdefault(distribution, []).append(f"{name}: {match.group(2)}")
    for name, distribution, version in _QUOTED_PINS:
        site = f"{name}: {version}"
        assert site in sites.get(distribution, []), f"no `{distribution}` quoted at {site}"
        sites[distribution].remove(site)
    twice = {pin: found for pin, found in sites.items() if len(found) > 1}
    assert not twice, (
        f"an exact tool pin is written at more than one site: {twice}. Count its"
        " sites and hold them to one version, as the `ration` pin's are."
    )


def _minor(version: str) -> int:
    major, minor = version.split(".")[:2]
    assert major == "3", f"{version!r} is not a Python 3 version"
    return int(minor)


def _job_pythons(spec: dict[str, Any]) -> set[int]:
    runs = " ".join(str(step.get("run", "")) for step in spec.get("steps", []))
    return {_minor(v) for v in re.findall(r"--python\s+\"?([0-9][0-9.]*)", runs)}


def _the_tests_jobs() -> dict[str, set[int]]:
    """The `--python` of each job of `checks.yml` named `tests` or `tests (3.x)`."""

    workflow = yaml.safe_load((ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8"))
    jobs: dict[str, dict[str, Any]] = workflow["jobs"]
    return {
        str(spec.get("name")): _job_pythons(spec)
        for spec in jobs.values()
        if re.fullmatch(r"tests(?: \(3\.[0-9]+\))?", str(spec.get("name")))
    }


def test_the_classifiers_the_floor_the_tests_jobs_and_the_release_loop_agree() -> None:
    """One set of interpreters, stated four ways (#56, ruling 8.2).

    The classifiers say what the project page claims, the floor of
    `requires-python` what a resolver admits, the two `tests` jobs what each
    pull request runs, and the loop in `release.yml` what a release is
    judged on. The `tests` job runs the floor; a job named for a minor runs
    that minor; and together they run the classifiers' set.
    """

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    prefix = "Programming Language :: Python :: "
    classifiers = {
        _minor(c[len(prefix):]) for c in project["classifiers"] if re.fullmatch(
            re.escape(prefix) + r"3\.[0-9]+", c
        )
    }
    floors = re.findall(r"^>=\s*([0-9.]+)$", project["requires-python"])
    assert len(floors) == 1, f"requires-python reads {project['requires-python']!r}"
    floor = _minor(floors[0])
    jobs = _the_tests_jobs()
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    loops = re.findall(r"for version in ([0-9. ]+); do", release)

    assert jobs.get("tests") == {floor}, f"`tests` runs {jobs.get('tests')}, the floor is {floor}"
    for name, pythons in jobs.items():
        named = re.fullmatch(r"tests \(3\.([0-9]+)\)", name)
        assert not named or pythons == {int(named.group(1))}, f"`{name}` runs {pythons}"
    run = set().union(*jobs.values())
    assert run == classifiers, f"the `tests` jobs run {run}, the classifiers claim {classifiers}"
    assert len(loops) == 1, f"`release.yml` holds {len(loops)} loops over interpreters"
    assert {_minor(v) for v in loops[0].split()} == classifiers, (
        f"`release.yml` runs {loops[0].split()}, the classifiers claim {classifiers}"
    )


def test_the_interpreters_are_written_where_this_test_counts_them() -> None:
    """Per file and per minor, both ways (#56, ruling 8.2)."""

    found: dict[str, dict[int, int]] = {}
    for name, text in _texts():
        minors = Counter(int(m) for m in _MINOR.findall(_NOT_INTERPRETERS.sub(" ", text)))
        if minors:
            found[name] = dict(sorted(minors.items()))
    assert found == _EXPECTED_INTERPRETERS, (
        "the places a Python minor is written moved, by file and by minor.\n"
        f"  expected: {_EXPECTED_INTERPRETERS}\n  found:    {found}\n"
        "Count them in `_EXPECTED_INTERPRETERS` in the same change. If the set"
        " of interpreters moved, every file there is one to read."
    )


def test_the_producer_waits_as_long_as_the_comparer_holds_a_stalled_request() -> None:
    """One timeout, written once in each process (#56, ruling 8.2)."""

    assert serve._Handler.timeout == produce.POST_TIMEOUT_SECONDS, (
        f"the comparer holds a stalled request for {serve._Handler.timeout} s and"
        f" the producer waits {produce.POST_TIMEOUT_SECONDS} s. The comment"
        " beside each says why they match."
    )


def _modules() -> set[str]:
    return {
        path.relative_to(PACKAGE).as_posix()
        for path in PACKAGE.rglob("*.py")
        if "__pycache__" not in path.parts
    }


def _readme_layout() -> set[str]:
    """The `.py` entries under `src/crosslink/` in *Layout*'s fenced block."""

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("\n## Layout\n", 1)[1].split("\n## ", 1)[0]
    block = section.split("```text\n", 1)[1].split("```", 1)[0]
    listed: set[str] = set()
    under = False
    for line in block.splitlines():
        if not line.startswith(" "):
            under = line.strip() == "src/crosslink/"
        elif under and re.match(r"  \S", line):
            listed.add(line.split()[0])
    return {name for name in listed if name.endswith(".py")}


def test_the_readme_layout_names_exactly_the_modules() -> None:
    """`README.md`'s *Layout* against the modules, as a set (#56, ruling 8.2)."""

    listed, modules = _readme_layout(), _modules()
    assert listed == modules, (
        f"*Layout* names modules that do not exist: {sorted(listed - modules)};"
        f" and leaves out: {sorted(modules - listed)}"
    )


def _provenance_names() -> set[str]:
    """Every `.py` name in `PROVENANCE.md` but the table's dagster-dex column.

    A bare name, or a path under `src/crosslink/`; a path anywhere else is
    another tree's. The table is read only after its header's first cell is
    read as `here`, so a reordered table reads red rather than wrong.
    """

    text = (PACKAGE / "PROVENANCE.md").read_text(encoding="utf-8")
    kept: list[str] = []
    rows = [line for line in text.splitlines() if line.startswith("|")]
    assert rows and rows[0].split("|")[1].strip() == "here", rows[:1]
    for line in text.splitlines():
        kept.append(line.split("|")[1] if line.startswith("|") else line)
    found = re.findall(r"(?<![\w/.-])(?:src/crosslink/)?([A-Za-z_]\w*\.py)\b", "\n".join(kept))
    return set(found)


def test_provenance_names_exactly_the_modules() -> None:
    """`PROVENANCE.md`'s modules against the tree, as a set (#56, ruling 8.2).

    Its set is every module of `src/crosslink` it names, wherever in the
    file; its names of dagster-dex's files are left out.
    """

    named, modules = _provenance_names(), _modules()
    assert set(_DAGSTER_DEX_ONLY) <= named, sorted(set(_DAGSTER_DEX_ONLY) - named)
    assert not set(_DAGSTER_DEX_ONLY) & modules, sorted(set(_DAGSTER_DEX_ONLY) & modules)
    named -= set(_DAGSTER_DEX_ONLY)
    assert named == modules, (
        f"`PROVENANCE.md` names modules that do not exist: {sorted(named - modules)};"
        f" and leaves out: {sorted(modules - named)}"
    )


def _valid_statuses() -> set[str]:
    tree = ast.parse((ROOT / "scripts" / "adr_preconditions.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "VALID_STATUSES" for t in node.targets
        ):
            return set(ast.literal_eval(node.value))
    raise AssertionError("`scripts/adr_preconditions.py` assigns no `VALID_STATUSES`")


def test_the_adr_template_offers_exactly_the_valid_statuses() -> None:
    """The template's `Status` against `VALID_STATUSES` (#56, ruling 8.2)."""

    template = (ROOT / "docs" / "adr" / "0000-template.md").read_text(encoding="utf-8")
    lines = re.findall(r"^- \*\*Status:\*\* (.+)$", template, flags=re.M)
    assert len(lines) == 1, f"the template states `Status` {len(lines)} times"
    offered = [status.strip() for status in lines[0].split("|")]
    assert sorted(offered) == sorted(_valid_statuses()), (
        f"the template offers {offered}; `VALID_STATUSES` is {sorted(_valid_statuses())}"
    )
