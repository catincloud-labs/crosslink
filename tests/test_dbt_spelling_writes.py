# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""What the builders of `crosslink.conformance` write, validated against dbt's
published schemas.

The write side of the comparison #48's decision 4 rules, for #53 (#48,
rulings 4.2, 7.2 and 8.2). Every builder in `crosslink.conformance.__all__`
is called with its defaults and with each combination of its keyword-only
flags, the arguments #48's ruling 5.1 adds, so a builder or a flag added later
is validated with no change here. Each write is validated against both schemas
`registries/dbt-spelling.yml` pins, `latest` and `latest_fusion`, fetched at
their revisions and checked against their sha256s by `tests/dbt_spelling.py`.

A refusal is red unless an entry of the file's `exempt` list covers it, and an
exemption that covers nothing written is red too: the file's header says what
covering means. Each exemption is a default ruling 5.1 keeps that fails a
schema, listed from the validator's run (ruling 5.5).

**Not validated, and why:** `malformed_yaml()`, input that does not parse, on
purpose. It is named in `NOT_DBT`, and a name there that stops matching a write
is red, so the list cannot outlive what it leaves out.

**What it does not claim.** A write the schemas accept is not thereby valid
dbt: a schema says which keys dbt allows, not what dbt does with them, and no
check here runs dbt (#48, rulings 2.6 and 4). Nor does it read the builders'
output any other way than as YAML.

**It needs the network**, for the pinned schemas, and runs in the `tests`
job, so it is held to whatever the rulesets require of `tests` (#48, ruling
9.3), which `gh api repos/catincloud-labs/crosslink/rules/branches/main`
reads. Without the network the fixture that fetches raises `FetchFailed`,
naming the pin, and every case that validates errors; nothing skips (#48,
ruling 10.4). The validator is `jsonschema`, a floor in the `test` extra
(#48, ruling 10.2).
`.github/workflows/dbt-newest.yml` runs this file daily against the newest
of each schema instead, read unchecked, and files an issue on a red (#48,
rulings 9.1 and 9.2; #54).
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import itertools
import json
from collections.abc import Callable
from typing import Any

import pytest
import yaml

import dbt_spelling
from crosslink import conformance

REGISTRY = dbt_spelling.load()
EXEMPT = REGISTRY["exempt"]

#: What a builder writes that is not in dbt's spelling, and so is not
#: validated, each with its reason.
NOT_DBT = {"conformance.malformed_yaml()": "input that does not parse, on purpose"}


# --- What is written -------------------------------------------------------------

def _calls(builder: Callable[..., str]) -> list[dict[str, bool]]:
    """Each combination of the builder's keyword-only flags, all off first."""

    flags = [p for p in inspect.signature(builder).parameters.values() if p.kind is p.KEYWORD_ONLY]
    assert all(p.default is False for p in flags), f"{builder.__name__} has a keyword-only argument that is no flag"
    return [dict(zip([p.name for p in flags], combo)) for combo in itertools.product((False, True), repeat=len(flags))]


def _label(name: str, call: dict[str, bool]) -> str:
    return f"conformance.{name}({', '.join(f'{flag}=True' for flag, on in call.items() if on)})"


def builders_write() -> dict[str, str]:
    """What each builder writes, by a label naming the call."""

    written: dict[str, str] = {}
    for name in conformance.__all__:
        builder = getattr(conformance, name)
        if inspect.isfunction(builder):
            written.update({_label(name, call): builder(**call) for call in _calls(builder)})
    return written


WRITTEN = builders_write()


def test_every_builder_is_validated_and_each_exclusion_names_a_write():
    """The positive control: a builder dropped from the read is not
    validated, and one whose writes no exemption covers would leave no other
    case red, so each builder must contribute a write; and an exclusion that
    names nothing would hide its successor."""

    builders = {name for name in conformance.__all__ if inspect.isfunction(getattr(conformance, name))}
    assert builders and builders == {label.split("(")[0].removeprefix("conformance.") for label in WRITTEN}
    assert set(NOT_DBT) <= set(WRITTEN), sorted(set(NOT_DBT) - set(WRITTEN))


# --- The check (#48, ruling 8.2) ---------------------------------------------------

@pytest.fixture(scope="module")
def schemas() -> dict[str, Any]:
    """Each schema pin's schema, fetched at its revision and checked against
    its sha256, or at the newest, unchecked, where the daily run says so
    (#54). A fetch that fails raises `FetchFailed` here, naming the pin:
    never a skip (#48, ruling 10.4)."""

    pins = [pin for pin in REGISTRY["pins"] if pin["holds"] == "schema"]
    return {name: json.loads(text) for name, text in dbt_spelling.published(pins).items()}


def _refusals(written: dict[str, str], schemas: dict[str, Any]) -> list[dbt_spelling.Refusal]:
    return [
        refusal
        for label, text in written.items()
        if label not in NOT_DBT
        for refusal in dbt_spelling.refusals(label, yaml.safe_load(text), schemas)
    ]


@pytest.fixture(scope="module")
def found(schemas: dict[str, Any]) -> list[dbt_spelling.Refusal]:
    return _refusals(WRITTEN, schemas)


def test_what_the_builders_write_validates_against_both_schemas(found):
    findings = dbt_spelling.unexempted(found, EXEMPT)
    assert findings == [], dbt_spelling.report(findings)


def test_every_exemption_covers_a_refusal_of_what_is_written(found):
    findings = dbt_spelling.unused(found, EXEMPT)
    assert findings == [], dbt_spelling.report(findings)


# --- Calibration: the red arm fires on a planted write ---------------------------

def _with(label: str, change: Callable[[Any], None]) -> Callable[[Any, Any], list[dbt_spelling.Refusal]]:
    """A planted write: what `label` writes, changed by `change`, validated
    under the same label."""

    def plant(schemas: Any, found: Any) -> list[dbt_spelling.Refusal]:
        document = yaml.safe_load(WRITTEN[label])
        change(document)
        return _refusals({label: yaml.safe_dump(document, sort_keys=False)}, schemas)
    return plant


def _as(label: str, source: str) -> Callable[[Any, Any], list[dbt_spelling.Refusal]]:
    """A planted write: what `source` writes, validated as `label`."""

    return lambda schemas, found: _refusals({label: WRITTEN[source]}, schemas)


def _moved(
    label: str, change: Callable[[dbt_spelling.Refusal], dbt_spelling.Refusal]
) -> Callable[[Any, Any], list[dbt_spelling.Refusal]]:
    """A planted refusal: each exempted refusal of `label`'s write, changed."""

    def plant(schemas: Any, found: Any) -> list[dbt_spelling.Refusal]:
        exempted = [refusal for refusal in found if refusal.write == label and refusal.schema == "latest_fusion"]
        assert exempted and dbt_spelling.unexempted(exempted, EXEMPT) == [], "nothing exempted to plant into"
        return [change(refusal) for refusal in exempted]
    return plant


def _bogus_input(document: Any) -> None:
    document["models"][0]["columns"][0]["tests"][0]["relationships"]["bogus"] = "x"


def _a_second_defect_beside_it(document: Any) -> None:
    document["models"][0]["columns"][0]["tests"][0]["bogus"] = 1


def _composite_on_a_column(document: Any) -> None:
    document["models"][0]["columns"] = [{"name": "date", "tests": document["models"][0].pop("tests")}]


def _metric_as_text(document: Any) -> None:
    document["metrics"][0] = "daily_revenue"


JOIN = "conformance.a_join_declaration()"

#: Each planted write or refusal, and the finding that must stay red. Each is
#: outside the exemptions by one clause of what covering means.
PLANTED = [
    pytest.param(
        _moved(JOIN, lambda r: dataclasses.replace(r, schema="latest")),
        "conformance.a_join_declaration() against latest:", id="a schema the exemption does not name",
    ),
    pytest.param(
        _as("conformance.a_join_declaration(arguments=True)", JOIN),
        "conformance.a_join_declaration(arguments=True) against latest_fusion", id="a write the exemption does not name",
    ),
    pytest.param(
        _with("conformance.a_composite_key_declaration()", _composite_on_a_column),
        "$.models[0].columns[0].tests[0]", id="a place the exemption does not name",
    ),
    pytest.param(_with(JOIN, _bogus_input), "unexpected 'bogus'", id="a property the exemption does not name"),
    pytest.param(
        _moved(JOIN, lambda r: dataclasses.replace(r, names=frozenset(("missing", name) for _, name in r.names))),
        "missing 'field'", id="a property of the other kind",
    ),
    pytest.param(
        _with("conformance.a_semantic_definition()", _metric_as_text), "(no property)", id="a refusal that names no property",
    ),
    pytest.param(
        _with(JOIN, _a_second_defect_beside_it),
        "unnamed 'type at $.models[0].columns[0].tests[0].bogus'", id="a defect beside an exempted one",
    ),
]


@pytest.mark.parametrize(("plant", "expected"), PLANTED)
def test_a_planted_write_outside_the_exemptions_is_red(schemas, found, plant, expected):
    findings = dbt_spelling.unexempted(plant(schemas, found), EXEMPT)
    assert any(expected in finding for finding in findings), findings


@pytest.mark.parametrize(
    ("field", "value", "what"),
    [
        pytest.param("writes", "conformance.a_source_declaration()", "write", id="a write"),
        pytest.param("places", "$.models[]", "place", id="a place"),
        pytest.param("properties", "relationships", "property", id="a property"),
    ],
)
def test_an_exemption_listing_what_nothing_written_needs_is_red(found, field, value, what):
    exempt = copy.deepcopy(EXEMPT)
    exempt[1][field].append(value)
    assert dbt_spelling.unused(found, exempt) == [f"exempt[1] lists the {what} {value!r}, and no refusal it covers has it"]


def test_an_exemption_covering_nothing_is_red(found):
    """An entry whose `writes` is empty lists no value `unused` could find
    unneeded, and covers nothing: the entry itself is the finding."""

    exempt = copy.deepcopy(EXEMPT)
    exempt[1]["writes"] = []
    assert "exempt[1] covers no refusal of what is written" in dbt_spelling.unused(found, exempt)
