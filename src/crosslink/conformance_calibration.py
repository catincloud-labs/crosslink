# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""Formats built wrong on purpose, so the contract can be watched going red.

:mod:`crosslink.conformance` ships so that an implementer outside this
repository can run it. Until a contract has been seen to fail, nothing shows
that it can tell a wrong format from a right one, so wrong formats ship
beside it. Run one through the contract and the arms its defect is for go
red, and no others.

Each format is a thin wrapper around a real ``DagsterProject``, so each is
wrong in **exactly one way**. A subject wrong in two ways proves only that the
contract catches one of them.

- :class:`AFormatThatRefusesMalformedInput` raises where tier 1 says
  note-and-skip.
- :class:`AFormatThatSwallowsSilently` degrades without leaving a note.
- :class:`AFormatWithAnUnstableFingerprint` claims tier 2, and no two of its
  fingerprints agree.
- :class:`AFormatThatReadsOnlyTests` reads an entry's tests under ``tests:``
  and never under ``data_tests:``, dbt's current key.
- :class:`AFormatThatReadsInputsOnlyBesideTheName` reads a test's inputs
  beside its name and never under ``arguments:``, where dbt asks for them.

:func:`a_conforming_core` builds the project every format here wraps, with no
defect. It is the control's control: green on every arm, through the same
runner.

Each format carries ``expected_reds``: every arm its defect is for, mapped to
the name of the exception class that arm ends in, and no other arm. It holds
when the format is wired to the tier it claims, which is
:class:`~crosslink.conformance.FingerprintedProjectContract` for
:class:`AFormatWithAnUnstableFingerprint` and
:class:`~crosslink.conformance.ProjectSourceContract` for every other.
The core's expected reds are none. :func:`observed_outcomes` runs every arm
of a contract instance directly and reports each as ``"pass"`` or the name of
the exception class it raised, and :func:`reds` keeps the failures. Each
format's constructor takes ``make_project``'s three arguments, so wiring one
to its tier is one method::

    from crosslink.conformance import ProjectSourceContract
    from crosslink.conformance_calibration import (
        AFormatThatSwallowsSilently,
        observed_outcomes,
        reds,
    )

    class SilentConformance(ProjectSourceContract):
        def make_project(self, declarations, semantics, sources):
            return AFormatThatSwallowsSilently(declarations, semantics, sources)

    observed = reds(observed_outcomes(SilentConformance()))
    assert observed == AFormatThatSwallowsSilently.expected_reds

``crosslink``'s own ``tests/test_conformance_calibration.py`` runs these
formats under that repository's CI and asserts each split twice: the observed
reds against a literal written in the test, and ``expected_reds`` against the
same literal, so a change to either side here goes red there. Like the
contract's, the names here are public surface once a format pins against
them, so a rename breaks every format that does.

Measures: src/crosslink/conformance.py, ProjectSourceContract
Measures: src/crosslink/conformance.py, FingerprintedProjectContract
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import Any, ClassVar

import yaml

from .model import Fingerprint, ProjectDeclarations, ProjectModel
from .project import DagsterProject

__all__ = [
    "AFormatThatReadsInputsOnlyBesideTheName",
    "AFormatThatReadsOnlyTests",
    "AFormatThatRefusesMalformedInput",
    "AFormatThatSwallowsSilently",
    "AFormatWithAnUnstableFingerprint",
    "a_conforming_core",
    "observed_outcomes",
    "reds",
]

_MODELS = (
    ProjectModel(name="dim_date", layer="silver"),
    ProjectModel(name="fact_orders", depends_on=("dim_date",), layer="gold"),
)


def a_conforming_core(
    declarations: dict[str, str],
    semantics: dict[str, str],
    sources: dict[str, str],
) -> DagsterProject:
    """The conforming core every wrong format wraps.

    Delegating to the real thing is what keeps each subject wrong in exactly
    one way: every behaviour except the injected defect is the behaviour the
    contract already holds green.
    """

    return DagsterProject(
        _MODELS,
        name="calibration",
        declaration_sources=declarations,
        semantic_sources=semantics,
        source_declarations=sources,
    )


# --- the deliberately wrong formats -----------------------------------------


class AFormatThatRefusesMalformedInput:
    """Wrong in exactly one way: it raises where the contract says
    note-and-skip - the authoring-typo-becomes-an-outage anti-pattern the
    tier-1 docstring warns about, implemented verbatim. Its reds are its own
    ``ValueError`` surfacing through the never-raises arms, which call
    ``declarations()`` unguarded on purpose."""

    format = "calibrated-wrong"
    expected_reds: ClassVar[Mapping[str, str]] = MappingProxyType(
        {
            "test_malformed_input_never_raises": "ValueError",
            "test_malformed_input_is_explained_rather_than_silent": "ValueError",
            "test_a_malformed_source_declaration_never_raises_and_is_explained": "ValueError",
        }
    )

    def __init__(
        self,
        declarations: dict[str, str],
        semantics: dict[str, str],
        sources: dict[str, str],
    ) -> None:
        self._core = a_conforming_core(declarations, semantics, sources)
        self._texts = (
            list(declarations.values())
            + list(semantics.values())
            + list(sources.values())
        )

    def declarations(self) -> ProjectDeclarations:
        for text in self._texts:
            try:
                yaml.safe_load(text)
            except yaml.YAMLError:
                raise ValueError(
                    "refusing to describe a project with a malformed declaration"
                )
        return self._core.declarations()


class AFormatThatSwallowsSilently:
    """Wrong in exactly one way: it degrades without a note. Never raises -
    which is precisely why the never-raises arms alone cannot catch it, and
    the explained-rather-than-silent arms must, including the arm whose skip
    of a source with no system must be explained, and the arm whose note half
    a swallowing format cannot produce."""

    format = "calibrated-wrong"
    expected_reds: ClassVar[Mapping[str, str]] = MappingProxyType(
        {
            "test_malformed_input_is_explained_rather_than_silent": "AssertionError",
            "test_a_malformed_source_declaration_never_raises_and_is_explained": "AssertionError",
            "test_a_source_requires_a_system_it_cannot_invent": "AssertionError",
            "test_a_dangling_join_side_is_agreed_by_notes_and_findings": "AssertionError",
        }
    )

    def __init__(
        self,
        declarations: dict[str, str],
        semantics: dict[str, str],
        sources: dict[str, str],
    ) -> None:
        self._core = a_conforming_core(declarations, semantics, sources)

    def declarations(self) -> ProjectDeclarations:
        return replace(self._core.declarations(), notes=())


# Shared across instances on purpose: an unstable fingerprint must differ
# between two identical projects, not just between two calls on one.
_INSTABILITY = itertools.count()


class AFormatWithAnUnstableFingerprint:
    """Wrong in exactly one way: tier 2 claimed, but every fingerprint is
    unique - the drift baseline that reports drift against itself. Every
    tier-1 arm delegates to the conforming core and stays green."""

    format = "calibrated-wrong"
    expected_reds: ClassVar[Mapping[str, str]] = MappingProxyType(
        {
            "test_a_fingerprint_is_stable_across_calls": "AssertionError",
            "test_two_identical_projects_fingerprint_alike": "AssertionError",
        }
    )

    def __init__(
        self,
        declarations: dict[str, str],
        semantics: dict[str, str],
        sources: dict[str, str],
    ) -> None:
        self._core = a_conforming_core(declarations, semantics, sources)

    def declarations(self) -> ProjectDeclarations:
        return self._core.declarations()

    def fingerprint(self) -> Fingerprint:
        stable = self._core.fingerprint()
        return Fingerprint(
            layers={**stable.layers, "instability": str(next(_INSTABILITY))},
            models=stable.models,
        )


def _test_entries(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Every entry of a declaration document that can list tests: each model,
    and each column of one, walked as the conforming core walks them."""

    entries: list[dict[str, Any]] = []
    for model in document.get("models") or []:
        if isinstance(model, dict):
            entries.append(model)
            entries.extend(c for c in model.get("columns") or [] if isinstance(c, dict))
    return entries


def _rewritten(
    texts: dict[str, str], rewrite: Callable[[dict[str, Any]], None]
) -> dict[str, str]:
    """``texts`` with each one that is a YAML mapping changed by ``rewrite``
    and written out again. A text that is not readable YAML, or not a mapping,
    is passed on as it came, so the core says of it what it always says."""

    out: dict[str, str] = {}
    for origin, text in texts.items():
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError:
            out[origin] = text
            continue
        if isinstance(document, dict):
            rewrite(document)
            text = yaml.safe_dump(document)
        out[origin] = text
    return out


def _drop_data_tests(document: dict[str, Any]) -> None:
    for entry in _test_entries(document):
        entry.pop("data_tests", None)


def _drop_arguments(document: dict[str, Any]) -> None:
    for entry in _test_entries(document):
        for key in ("tests", "data_tests"):
            tests = entry.get(key)
            for test in tests if isinstance(tests, list) else []:
                _drop_a_tests_arguments(test)


def _drop_a_tests_arguments(test: object) -> None:
    """Drop ``arguments:`` from one test entry, found where the conforming
    core finds a test's payload: the whole entry when it names its test
    under ``test_name:``, otherwise the value of its one key."""

    if not isinstance(test, dict):
        return
    if isinstance(test.get("test_name"), str):
        test.pop("arguments", None)
    elif len(test) == 1:
        (payload,) = test.values()
        if isinstance(payload, dict):
            payload.pop("arguments", None)


class AFormatThatReadsOnlyTests:
    """Wrong in exactly one way: it reads an entry's tests under ``tests:``,
    dbt's older alias, and never under ``data_tests:``, dbt's current key -
    a format written before the rename. A key declared the current way reads
    as no key, with nothing to say so, so the arms that list a key under
    ``data_tests:`` go red and no other. It rewrites each declaration without
    ``data_tests:`` and hands it to the conforming core."""

    format = "calibrated-wrong"
    expected_reds: ClassVar[Mapping[str, str]] = MappingProxyType(
        {
            "test_a_key_listed_under_a_columns_data_tests_is_read": "AssertionError",
            "test_a_composite_key_listed_under_a_models_data_tests_is_read": "AssertionError",
        }
    )

    def __init__(
        self,
        declarations: dict[str, str],
        semantics: dict[str, str],
        sources: dict[str, str],
    ) -> None:
        self._core = a_conforming_core(
            _rewritten(declarations, _drop_data_tests), semantics, sources
        )

    def declarations(self) -> ProjectDeclarations:
        return self._core.declarations()


class AFormatThatReadsInputsOnlyBesideTheName:
    """Wrong in exactly one way: it reads a test's inputs beside the test's
    name, the form dbt warns about, and never under ``arguments:``, the form
    dbt asks for. A composite written the current way has no columns beside
    its name, and a relationship no ``to`` or ``field``, so each is read as
    none, with the note the core gives an empty test; the arms that put
    inputs under ``arguments:`` go red and no other. It rewrites each
    declaration without ``arguments:`` and hands it to the conforming core."""

    format = "calibrated-wrong"
    expected_reds: ClassVar[Mapping[str, str]] = MappingProxyType(
        {
            "test_a_composite_key_with_its_columns_under_arguments_is_read": "AssertionError",
            "test_a_join_with_its_inputs_under_arguments_is_read": "AssertionError",
        }
    )

    def __init__(
        self,
        declarations: dict[str, str],
        semantics: dict[str, str],
        sources: dict[str, str],
    ) -> None:
        self._core = a_conforming_core(
            _rewritten(declarations, _drop_arguments), semantics, sources
        )

    def declarations(self) -> ProjectDeclarations:
        return self._core.declarations()


# --- reading the split ------------------------------------------------------


def observed_outcomes(contract: object) -> dict[str, str]:
    """Every contract arm, run directly: arm name -> 'pass' or the exception
    class name. Exception *types* are recorded, not just failure, so a
    subject failing for the wrong reason cannot masquerade as calibrated."""

    outcomes: dict[str, str] = {}
    for name in sorted(n for n in dir(contract) if n.startswith("test_")):
        try:
            getattr(contract, name)()  # noqa: POT004 - the arms are the contract's own test_ methods by design, enumerated from the class as pytest collects them
        except Exception as exc:  # noqa: BLE001 -- the outcome IS the datum: any exception an arm raises is recorded by type, never swallowed
            outcomes[name] = type(exc).__name__
        else:
            outcomes[name] = "pass"
    return outcomes


def reds(outcomes: dict[str, str]) -> dict[str, str]:
    """The arms that did not pass, with what each raised."""

    return {name: outcome for name, outcome in outcomes.items() if outcome != "pass"}


# What `__all__` holds by construction, checked when the module loads: every
# name it exports is defined here. An explicit `raise`, never `assert`, which
# `python -O` strips; its plant is in `tests/test_load_time_checks.py`.
if [name for name in __all__ if name not in globals()]:
    raise RuntimeError("conformance_calibration: a name in __all__ is not defined in the module")
