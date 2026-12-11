# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The lists this package keeps by hand, held to the sources they list.

Each list below restates something another file or tool already says, and a
list nothing compares drifts without an error anywhere. #56's ruling 6.2 has
each compared with its source by a test in the `tests` job, in every
direction in which a wrong entry would go unseen; a direction in which the
code fails closed counts as governed (ruling 6.1). Each case here is one
comparison, red in either direction:

  - each module's `__all__` holds every public name the module defines at its
    top level. The other direction fails closed: every module checks when it
    loads that each name in its `__all__` is defined, and
    `tests/test_load_time_checks.py` plants that check in each;
  - the calibration formats, the classes in
    `crosslink.conformance_calibration.__all__` that carry `expected_reds`,
    are exactly `SHIPPED` in `.github/strangers/arms.py` and exactly the
    formats `tests/test_conformance_calibration.py` imports;
  - the proposer's reply schema in `crosslink.generate` names exactly the
    fields of `TreeEdit` and of `ProjectModel`, the two dataclasses it
    restates, as its properties and as its required names;
  - the `--class-b` list in `.github/workflows/checks.yml` names exactly the
    `scripts/check_*.py` files;
  - `_GIT_LOCATION_VARS` in `crosslink.deliver` differs from what
    `git rev-parse --local-env-vars` prints by exactly the names in
    `_NOT_SCRUBBED` and `_SCRUBBED_OFF_GITS_LIST`, each with its reason.

`_EXPORTING` is held to the modules under `src/crosslink` beside it, in
`tests/test_load_time_checks.py`, and `--strict-markers` is set in
`pyproject.toml`, where pytest reads it.
"""

from __future__ import annotations

import ast
import dataclasses
import re
import subprocess
from pathlib import Path

from crosslink import conformance_calibration
from crosslink.deliver import _GIT_LOCATION_VARS
from crosslink.generate import _EDIT_SCHEMA, _MODEL_VALUE_SCHEMA, TreeEdit
from crosslink.model import ProjectModel

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "crosslink"

# The names `git rev-parse --local-env-vars` prints that `_GIT_LOCATION_VARS`
# does not scrub, each with its reason. The scrub's own comment says what it
# takes: the variables that tell git where the repository is, so a reason
# below that says "the scrub takes only locations" points there. Which variables
# it scrubs is `crosslink.deliver`'s, and changing it is not this list's: a
# reason here states why a name is not scrubbed today. A git that adds a name
# reads red until it is scrubbed or given a reason here (#56, ruling 6.2).
_NOT_SCRUBBED = {
    "GIT_CONFIG": (
        "read by `git config` alone, as git's documentation for that command"
        " says, and `crosslink.deliver` never runs `git config`"
    ),
    "GIT_CONFIG_PARAMETERS": (
        "configuration a parent `git -c` hands its children, not where the"
        " repository is, and the scrub takes only locations"
    ),
    "GIT_CONFIG_COUNT": (
        "configuration set through the environment, with its"
        " `GIT_CONFIG_KEY_<n>` and `GIT_CONFIG_VALUE_<n>`, not where the"
        " repository is, and the scrub takes only locations"
    ),
    "GIT_IMPLICIT_WORK_TREE": (
        "git's own flag for the work tree beside an explicit `GIT_DIR`, which"
        " git's setup reads only when `GIT_DIR` is set, and the scrub takes"
        " `GIT_DIR`"
    ),
    "GIT_GRAFT_FILE": (
        "names the graft file, which changes the history git reads, not where"
        " the repository is, and the scrub takes only locations"
    ),
    "GIT_NO_REPLACE_OBJECTS": (
        "turns off replace refs, which changes the objects git reads, not"
        " where the repository is, and the scrub takes only locations"
    ),
    "GIT_REPLACE_REF_BASE": (
        "names where replace refs are read from, which changes the objects git"
        " reads, not where the repository is, and the scrub takes only"
        " locations"
    ),
    "GIT_SHALLOW_FILE": (
        "names the shallow file, which changes the history git reads, not"
        " where the repository is, and the scrub takes only locations"
    ),
}

# The names `_GIT_LOCATION_VARS` scrubs that `git rev-parse --local-env-vars`
# does not print, each with its reason. One the tuple gains with no place on
# git's list and no reason here reads red (#56, ruling 6.2).
_SCRUBBED_OFF_GITS_LIST = {
    "GIT_NAMESPACE": (
        "moves every ref git reads and writes under a namespace, so an"
        " inherited one would put the clone's branch under it; git does not"
        " list it as local to a repository"
    ),
    "GIT_CEILING_DIRECTORIES": (
        "bounds where git looks upward for a repository, which is where git"
        " finds one; git does not list it as local to a repository"
    ),
}


def _defined_at_top(tree: ast.Module) -> set[str]:
    """Every name a module binds by `def`, `class` or assignment, read in
    each top-level statement and in the blocks of a compound one, and never
    inside a function, a class or a comprehension."""

    names = set()
    pending: list[ast.stmt] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                names.update(
                    n.id for n in ast.walk(target) if isinstance(n, ast.Name)
                )
            continue
        if isinstance(node, ast.TypeAlias) and isinstance(node.name, ast.Name):
            names.add(node.name.id)
            continue
        for field in ("body", "orelse", "finalbody", "handlers"):
            pending.extend(getattr(node, field, ()))
    return names


def _imported_at_top(tree: ast.Module) -> set[str]:
    return {
        alias.asname or alias.name.split(".")[0]
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        and not (isinstance(node, ast.ImportFrom) and node.module == "__future__")
        for alias in node.names
    }


def _declared_all(tree: ast.Module) -> set[str]:
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "__all__"
        ):
            return set(ast.literal_eval(node.value))
    return set()


def test_each_modules_all_holds_every_public_name_it_defines() -> None:
    modules = sorted(PACKAGE.rglob("*.py"))
    # The positive control: a walk that found nothing would pass the loop.
    assert len(modules) > 5, modules
    missing = {}
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bound = _defined_at_top(tree)
        # The package's root defines nothing of its own: its public names
        # are the ones it imports from its modules.
        if path.name == "__init__.py":
            bound |= _imported_at_top(tree)
        public = {name for name in bound if not name.startswith("_")}
        gap = public - _declared_all(tree)
        if gap:
            missing[path.relative_to(PACKAGE).as_posix()] = sorted(gap)
    assert missing == {}


def _formats(names: set[str]) -> set[str]:
    """The names among `names` that are classes the calibration module
    defines and that carry `expected_reds`."""

    return {
        name
        for name in names
        if isinstance(getattr(conformance_calibration, name, None), type)
        and hasattr(getattr(conformance_calibration, name), "expected_reds")
    }


def _shipped() -> set[str]:
    tree = ast.parse((ROOT / ".github" / "strangers" / "arms.py").read_text(encoding="utf-8"))
    found = [
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "SHIPPED" for t in node.targets)
    ]
    assert len(found) == 1, found
    return set(found[0].values())


def _imported_by_the_calibration_test() -> set[str]:
    tree = ast.parse(
        (ROOT / "tests" / "test_conformance_calibration.py").read_text(encoding="utf-8")
    )
    return {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module == "crosslink.conformance_calibration"
        for alias in node.names
    }


def test_the_calibration_formats_are_the_ones_shipped_and_the_ones_tested() -> None:
    formats = _formats(set(conformance_calibration.__all__))
    # The positive control: a reading that found no format would match an
    # empty SHIPPED.
    assert formats, conformance_calibration.__all__
    assert {
        "SHIPPED in .github/strangers/arms.py": _shipped(),
        "imported by tests/test_conformance_calibration.py": _formats(
            _imported_by_the_calibration_test()
        ),
    } == {
        "SHIPPED in .github/strangers/arms.py": formats,
        "imported by tests/test_conformance_calibration.py": formats,
    }


def _field_names(cls: type) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]


def test_the_reply_schema_names_the_fields_of_the_dataclasses_it_restates() -> None:
    model = next(
        branch for branch in _MODEL_VALUE_SCHEMA["anyOf"] if branch.get("type") == "object"
    )
    assert {
        "TreeEdit properties": sorted(_EDIT_SCHEMA["properties"]),
        "TreeEdit required": sorted(_EDIT_SCHEMA["required"]),
        "ProjectModel properties": sorted(model["properties"]),
        "ProjectModel required": sorted(model["required"]),
    } == {
        "TreeEdit properties": sorted(_field_names(TreeEdit)),
        "TreeEdit required": sorted(_field_names(TreeEdit)),
        "ProjectModel properties": sorted(_field_names(ProjectModel)),
        "ProjectModel required": sorted(_field_names(ProjectModel)),
    }


def test_the_class_b_list_names_exactly_the_vendored_checks() -> None:
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    found = re.findall(r'--class-b "([^"]*)"', workflow)
    # One list, or the reading took the wrong one.
    assert len(found) == 1, found
    named = set(found[0].split())
    on_disk = {path.relative_to(ROOT).as_posix() for path in (ROOT / "scripts").glob("check_*.py")}
    # The positive control: a glob from the wrong directory finds nothing.
    assert on_disk, ROOT / "scripts"
    assert sorted(named) == sorted(on_disk)


def test_the_scrubbed_git_variables_differ_from_gits_list_only_by_reason(
    tmp_path: Path,
) -> None:
    # Run outside any repository, so the answer is git's and not a checkout's.
    printed = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    # The positive control: a git that printed nothing would leave every
    # scrubbed name off its list.
    assert "GIT_DIR" in printed, printed
    scrubbed = set(_GIT_LOCATION_VARS)
    assert {
        "on git's list, not scrubbed": sorted(set(printed) - scrubbed),
        "scrubbed, not on git's list": sorted(scrubbed - set(printed)),
    } == {
        "on git's list, not scrubbed": sorted(_NOT_SCRUBBED),
        "scrubbed, not on git's list": sorted(_SCRUBBED_OFF_GITS_LIST),
    }
