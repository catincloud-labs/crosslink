# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The dbt spellings crosslink reads, held to what it reads, to dbt's
published files and to the README.

`registries/dbt-spelling.yml` lists the dbt spellings the parsers in
`crosslink.declarations` read and where, with the two keys of
`dbt_project.yml` that `crosslink.dbt` reads (`kept`), the ones they leave unread on
purpose (`ignored`), and the pins of the published files both are compared
with. `tests/dbt_spelling.py` loads it and compares. This file, for #52, the
read side of the comparison #48's decision 4 rules:

- **checks the file's shape** with plain assertions: the fields each entry
  carries, their types, no field this file does not know, a fixed set of
  values for each field that classifies, no spelling listed twice at one
  place, and an exemption's `schema` naming a schema pin (#48, ruling 8.5;
  #56, rulings 5.1 and 7.1). The file is read through `dbt_spelling.load`,
  which refuses a key written twice;
- **holds each kept spelling to the parsers, at each place it is listed**
  (#48, ruling 7.1): a base document holding the spelling there is read
  twice, as written and with the spelling renamed there alone, and the two
  readings must differ. A spelling the parsers stop reading there reads the
  same both ways, and its case goes red;
- **compares both lists with the pinned files**, red both ways: the keys
  with `latest` and `latest_fusion` (#48, rulings 4.1 and 8.1), and the test
  inputs with dbt-adapters' `builtin.sql` and dbt-utils'
  `unique_combination_of_columns` (#48, rulings 4.3 and 8.3); and the kept
  keys of `dbt_project.yml` with the two `dbt_project` schemas, one way (#48,
  ruling 8.7);
- **shows each arm of those comparisons fire** on a copy of a pinned file
  planted after its sha256 check, the sha256 check refuse a planted file, and
  a fetch that fails name the pin it could not fetch;
- **holds every dbt spelling the README's section on dbt's spellings names
  to the kept list**, one way (#48, ruling 8.6);
- **holds the daily run's reading of the newest to its workflow** (#54): the
  workflow sets the variable `published` reads, each pin is read at the
  revision its file names, unchecked, the newest is resolved as each pin's
  `newest` field says, and a ref a dispatch gives is read in its place.

**It needs the network**, for the pinned files, and runs in the `tests` job,
so whatever the rulesets require of `tests` holds for it too, with no
ruleset change (#48, ruling 9.3);
`gh api repos/catincloud-labs/crosslink/rules/branches/main` reads them.
Without the network the fixture that fetches raises `FetchFailed`, naming
the pin, and every case that reads a pinned file errors; nothing skips
(#48, ruling 10.4). Nothing of dbt's is tracked here (ruling 10.1).
`.github/workflows/dbt-newest.yml` runs this file daily against the newest
of each pin instead, read unchecked, and files an issue on a red (#48,
rulings 9.1 and 9.2; #54).

**What it does not see.** The schemas say which keys dbt allows, not what dbt
does with them. A test's input is compared with its definition's parameters,
not with how the test uses it. A `form` is held to the parsers alone. The
contract cases read the parsers through their three public functions, and
`dbt_project.yml` through `DbtProject`, so a spelling read elsewhere in the
package is not listed.
"""

from __future__ import annotations

import copy
import dataclasses
import io
import json
import re
import zipfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

import dbt_spelling
from crosslink import dbt, declarations

REGISTRY = dbt_spelling.load()
README = Path(__file__).resolve().parent.parent / "README.md"


# --- The file's shape (#48, ruling 8.5) ---------------------------------------------

#: The fields each entry of a section must carry, and their types.
REQUIRED: dict[str, dict[str, type]] = {
    "pins": {
        "name": str, "holds": str, "source": str, "newest": str,
        "repository": str, "revision": str, "path": str, "sha256": str,
    },
    "kept": {"spelling": str, "kind": str, "places": list, "read_by": str, "reads": str},
    "ignored": {"spelling": str, "kind": str, "places": list, "reason": str},
    "exempt": {"schema": str, "writes": list, "places": list, "refusal": str, "properties": list, "reason": str},
}
#: The fields an entry may carry beside those.
OPTIONAL: dict[str, dict[str, type]] = {"pins": {"member": str}, "kept": {}, "ignored": {}, "exempt": {}}
#: The fixed set of values each field that classifies takes. The file's
#: header says what each `kind` means.
CLASSIFYING = {
    ("pins", "holds"): {"schema", "project_schema", "definition"},
    ("pins", "source"): {"github", "pypi"},
    ("pins", "newest"): {"head", "release"},
    ("kept", "kind"): {"key", "default", "test", "input", "form"},
    ("ignored", "kind"): {"key", "test", "input"},
    ("exempt", "refusal"): {"missing", "unexpected"},
}


def _entry_errors(section: str, index: int, entry: Any) -> list[str]:
    where = f"{section}[{index}]"
    if not isinstance(entry, dict):
        return [f"{where} is not a mapping"]
    required, optional = REQUIRED[section], OPTIONAL[section]
    errors = [f"{where} lacks {field!r}" for field in sorted(set(required) - set(entry))]
    errors += [f"{where} has the unknown field {field!r}" for field in sorted(set(entry) - set(required) - set(optional))]
    types = {**required, **optional}
    for field, value in entry.items():
        if field in types and not isinstance(value, types[field]):
            errors.append(f"{where}.{field} is not a {types[field].__name__}")
        if (section, field) in CLASSIFYING and value not in CLASSIFYING[(section, field)]:
            errors.append(f"{where}.{field} is {value!r}, outside {sorted(CLASSIFYING[(section, field)])}")
    places = entry.get("places")
    if isinstance(places, list) and not all(isinstance(place, str) for place in places):
        errors.append(f"{where}.places holds something other than a string")
    if places == []:
        errors.append(f"{where}.places is empty, so nothing would hold the entry")
    return errors


def shape_errors(data: Any) -> list[str]:
    """What is wrong with `data` as the file for dbt's spelling; empty when nothing is."""

    if not isinstance(data, dict) or set(data) != set(REQUIRED):
        return [f"the file's top level is not exactly {sorted(REQUIRED)}"]
    errors: list[str] = []
    for section in REQUIRED:
        if not isinstance(data[section], list):
            errors.append(f"{section} is not a list")
            continue
        for index, entry in enumerate(data[section]):
            errors += _entry_errors(section, index, entry)
    errors += [
        f"ignored[{index}] sits at {dbt_spelling.PROJECT}, which is compared one way and holds no ignored key"
        for index, entry in enumerate(data["ignored"])
        if dbt_spelling.PROJECT in entry["places"]
    ]
    schemas = {pin["name"] for pin in data["pins"] if pin["holds"] == "schema"}
    errors += [
        f"exempt[{index}].schema is {entry['schema']!r}, the name of no pin that holds a schema"
        for index, entry in enumerate(data["exempt"])
        if entry["schema"] not in schemas
    ]
    if errors:
        return errors
    listed = Counter(
        (entry["spelling"], entry["kind"] == "input", place)
        for entry in [*data["kept"], *data["ignored"]]
        for place in entry["places"]
    )
    return [f"{name!r} at {place} is listed {count} times" for (name, _, place), count in sorted(listed.items()) if count > 1]


def test_the_file_for_dbts_spelling_has_its_shape():
    assert shape_errors(REGISTRY) == []


def _planted(change: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    data = copy.deepcopy(REGISTRY)
    change(data)
    return data


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(lambda d: d.update(exempted=[]), "the file's top level is not exactly", id="an unknown section"),
        pytest.param(lambda d: d.update(kept={}), "kept is not a list", id="a section that is not a list"),
        pytest.param(lambda d: d["kept"].append("models"), "is not a mapping", id="an entry that is not a mapping"),
        pytest.param(lambda d: d["ignored"][0].pop("reason"), "ignored[0] lacks 'reason'", id="a missing field"),
        pytest.param(lambda d: d["kept"][0].update(read=1), "kept[0] has the unknown field 'read'", id="an unknown field"),
        pytest.param(lambda d: d["pins"][0].update(revision=1.5), "pins[0].revision is not a str", id="a field of the wrong type"),
        pytest.param(lambda d: d["kept"][0].update(kind="keys"), "kept[0].kind is 'keys', outside", id="a value outside its set"),
        pytest.param(lambda d: d["kept"][0].update(places=[]), "kept[0].places is empty", id="an entry with no place"),
        pytest.param(lambda d: d["kept"][0].update(places=[1]), "kept[0].places holds something other than a string", id="a place that is not a string"),
        pytest.param(
            lambda d: d["ignored"].append({"spelling": "columns", "kind": "key", "places": ["$.models[]"], "reason": "x"}),
            "'columns' at $.models[] is listed 2 times", id="a spelling on both lists",
        ),
        pytest.param(
            lambda d: d["ignored"].append({"spelling": "profile", "kind": "key", "places": ["dbt_project.yml"], "reason": "x"}),
            "sits at dbt_project.yml, which is compared one way", id="an ignored key in dbt_project.yml",
        ),
        pytest.param(
            lambda d: d["exempt"][0].update(schema="latest_project"),
            "exempt[0].schema is 'latest_project', the name of no pin that holds a schema", id="an exemption naming no schema pin",
        ),
    ],
)
def test_the_shape_check_refuses_a_planted_defect(change, expected):
    errors = shape_errors(_planted(change))
    assert any(expected in error for error in errors), errors


def test_the_loader_refuses_a_key_written_twice():
    with pytest.raises(dbt_spelling.RepeatedKey, match="'reason' a second time"):
        dbt_spelling.loads("ignored:\n  - spelling: x\n    reason: one\n    reason: two\n")


# --- Each kept spelling, held to the parsers (#48, ruling 7.1) ----------------------

BASE_DECLARATIONS = """
models:
  - name: grain_old
    tests:
      - unique_combination_of_columns:
          combination_of_columns: [a1, a2]
      - unique_combination_of_columns:
          arguments:
            combination_of_columns: [b1, b2]
      - test_name: unique_combination_of_columns
        combination_of_columns: [c1, c2]
      - test_name: unique_combination_of_columns
        arguments:
          combination_of_columns: [d1, d2]
      - dbt_utils.unique_combination_of_columns:
          combination_of_columns: [e1, e2]
  - name: grain_new
    data_tests:
      - unique_combination_of_columns:
          combination_of_columns: [a1, a2]
      - unique_combination_of_columns:
          arguments:
            combination_of_columns: [b1, b2]
      - test_name: unique_combination_of_columns
        combination_of_columns: [c1, c2]
      - test_name: unique_combination_of_columns
        arguments:
          combination_of_columns: [d1, d2]
      - dbt_utils.unique_combination_of_columns:
          combination_of_columns: [e1, e2]
  - name: columns_old
    columns:
      - name: k
        tests:
          - unique
          - relationships:
              to: ref('one')
              field: id1
          - relationships:
              arguments:
                to: ref('pkg', 'two')
                field: id2
          - test_name: relationships
            to: ref('three')
            field: id3
          - test_name: relationships
            arguments:
              to: ref('four')
              field: id4
  - name: columns_new
    columns:
      - name: k
        data_tests:
          - unique
          - relationships:
              to: ref('one')
              field: id1
          - relationships:
              arguments:
                to: ref('pkg', 'two')
                field: id2
          - test_name: relationships
            to: ref('three')
            field: id3
          - test_name: relationships
            arguments:
              to: ref('four')
              field: id4
"""

BASE_SOURCES = """
sources:
  - name: erp
    schema: raw
    tables:
      - name: calendar
        columns:
          - name: day
"""

BASE_SEMANTICS = """
semantic_models:
  - name: orders
    model: ref('fct_orders')
    dimensions:
      - name: status
    measures:
      - name: total
metrics:
  - name: revenue
    type: simple
    type_params:
      measure: total
  - name: margin
    type: derived
    type_params:
      measure: total
"""

#: The test lists a test entry is read from.
TEST_LISTS = (
    "$.models[].tests[]", "$.models[].data_tests[]",
    "$.models[].columns[].tests[]", "$.models[].columns[].data_tests[]",
)


def _parse(text: str, top: str) -> str:
    """What the parsers read from `text`, leaving out two things that move
    with any rename, read or not: the notes, which quote the keys of an entry
    they skip, and each definition's hash, taken over the whole entry."""

    if top == "sources":
        result: Any = declarations.parse_source_declarations({"reader": text})
    elif top in ("semantic_models", "metrics"):
        result = declarations.parse_semantics({"base": text})
    else:
        result = declarations.parse_declarations({"base": text})
    read = [
        [{k: v for k, v in dataclasses.asdict(item).items() if k != "definition_sha"} for item in part]
        for part in result[:-1]
    ]
    return json.dumps(read, sort_keys=True, default=str)


def _walk(document: Any, place: str) -> list[Any]:
    """The values at `place` in `document`."""

    nodes = [document]
    for segment in dbt_spelling.segments(place):
        name = segment[:-2] if segment.endswith("[]") else segment
        nodes = [node[name] for node in nodes if isinstance(node, dict) and name in node]
        if segment.endswith("[]"):
            nodes = [item for node in nodes if isinstance(node, list) for item in node]
    return nodes


def _test_payloads(document: Any, test: str) -> list[dict[str, Any]]:
    """Each mapping a test named exactly `test` has its inputs in: beside its
    name, and under `arguments:`."""

    found: list[dict[str, Any]] = []
    for entry in (entry for place in TEST_LISTS for entry in _walk(document, place)):
        payload: Any = None
        if isinstance(entry, dict) and entry.get("test_name") == test:
            payload = entry
        elif isinstance(entry, dict) and len(entry) == 1:
            (name, value), = entry.items()
            payload = value if name == test else None
        if isinstance(payload, dict):
            found.append(payload)
            found += [payload["arguments"]] if isinstance(payload.get("arguments"), dict) else []
    return found


def _rename_key(mappings: list[Any], key: str) -> None:
    for mapping in mappings:
        if isinstance(mapping, dict) and key in mapping:
            mapping[f"x_{key}"] = mapping.pop(key)


def _rename_test(document: Any, place: str, test: str) -> None:
    for tests in _walk(document, place[:-2]):
        for index, entry in enumerate(tests if isinstance(tests, list) else []):
            if entry == test:
                tests[index] = f"x_{test}"
            elif isinstance(entry, dict) and entry.get("test_name") == test:
                entry["test_name"] = f"x_{test}"
            elif isinstance(entry, dict) and len(entry) == 1 and test in entry:
                entry[f"x_{test}"] = entry.pop(test)


def _without_default(mappings: list[Any], key: str, value: str) -> None:
    for mapping in mappings:
        if isinstance(mapping, dict) and mapping.get(key) == value:
            del mapping[key]


def _rename_form(mappings: list[Any], key: str, form: str) -> None:
    """`ref(` -> `refx(`: a prefix would leave `ref(` inside, which an unanchored search still finds."""

    for mapping in mappings:
        if isinstance(mapping, dict) and isinstance(mapping.get(key), str):
            mapping[key] = mapping[key].replace(f"{form}(", f"{form}x(")


def _renamed(document: Any, entry: dict[str, Any], place: str) -> Any:
    """`document` with `entry`'s spelling renamed at `place`, and nowhere else;
    a `default` is removed instead."""

    renamed = copy.deepcopy(document)
    name, kind = entry["spelling"], entry["kind"]
    if kind == "key":
        _rename_key(_walk(renamed, place), name)
    elif kind == "test":
        _rename_test(renamed, place, name)
    elif kind == "input":
        _rename_key(_test_payloads(renamed, place), name)
    elif kind == "default":
        parent, key = place.rsplit(".", 1)
        _without_default(_walk(renamed, parent), key, name)
    elif place.startswith("$"):
        parent, key = place.rsplit(".", 1)
        _rename_form(_walk(renamed, parent), key, name)
    else:
        test, key = place.split(".", 1)
        _rename_form(_test_payloads(renamed, test), key, name)
    return renamed


BASE_PROJECT = {"name": "shop", "model-paths": ["transform"]}


def _read_project(project: dict[str, Any]) -> str:
    """What `DbtProject` reads from a tree holding `project` as its
    `dbt_project.yml` and one model under `transform/`, without the notes."""

    files = {"dbt_project.yml": yaml.safe_dump(project), "transform/staging/orders.sql": "select 1\n"}
    read = dataclasses.asdict(dbt.DbtProject(files).declarations())
    read.pop("notes")
    return json.dumps(read, sort_keys=True, default=str)


def _top(entry: dict[str, Any], place: str) -> str:
    """The top-level key whose parser reads `place`: `models` for a place
    named by a test, whose entries sit under `models:`."""

    if place == "$":
        return str(entry["spelling"])
    return dbt_spelling.segments(place)[0].removesuffix("[]") if place.startswith("$") else "models"


KEPT_PLACES = [
    pytest.param(entry, place, id=f"{entry['kind']}:{entry['spelling']}@{place}")
    for entry in REGISTRY["kept"]
    for place in entry["places"]
]


@pytest.mark.parametrize(("entry", "place"), KEPT_PLACES)
def test_the_parsers_read_each_kept_spelling_where_the_list_says(entry, place):
    if place == dbt_spelling.PROJECT:
        # A key of `dbt_project.yml`, read through `DbtProject` (#48, ruling 8.7).
        assert entry["spelling"] in BASE_PROJECT, f"the base project holds no {entry['spelling']!r}"
        renamed_project = {f"x_{k}" if k == entry["spelling"] else k: v for k, v in BASE_PROJECT.items()}
        assert _read_project(BASE_PROJECT) != _read_project(renamed_project), (
            f"crosslink reads {entry['spelling']!r} in {place} no differently from a key it does not know"
        )
        assert callable(getattr(dbt, entry["read_by"], None) or getattr(dbt.DbtProject, entry["read_by"], None))
        return
    top = _top(entry, place)
    text = {"sources": BASE_SOURCES, "semantic_models": BASE_SEMANTICS, "metrics": BASE_SEMANTICS}.get(top, BASE_DECLARATIONS)
    document = yaml.safe_load(text)
    renamed = _renamed(document, entry, place)
    # The positive control: the base document holds the spelling there, or
    # renaming it changes nothing and the comparison below proves nothing.
    assert renamed != document, f"the base document holds no {entry['spelling']!r} at {place}"
    if entry["kind"] == "default":
        # A default is not compared, so renaming it shows nothing: the case
        # removes it, and the parsers must read the same as with it written.
        assert _parse(yaml.safe_dump(document), top) == _parse(yaml.safe_dump(renamed), top), (
            f"the parsers do not assume {entry['spelling']!r} where {place} is not written"
        )
    else:
        assert _parse(yaml.safe_dump(document), top) != _parse(yaml.safe_dump(renamed), top), (
            f"the parsers read {entry['spelling']!r} at {place} no differently from a key they do not know"
        )
    assert callable(getattr(declarations, entry["read_by"], None)), f"no function {entry['read_by']!r} in the parsers"


# --- The pinned files, and the comparisons (#48, rulings 4.1, 4.3, 8.1 and 8.3) -----

@pytest.fixture(scope="module")
def published() -> dict[str, str]:
    """Each pin's text, fetched at its revision and checked against its sha256,
    or at the newest, unchecked, where the daily run says so (#54).

    A fetch that fails raises `FetchFailed` here, naming the pin, and every
    case that reads a pinned file errors with it: never a skip (#48, ruling
    10.4)."""

    return dbt_spelling.published(REGISTRY["pins"])


@pytest.fixture
def schemas(published: dict[str, str]) -> dict[str, Any]:
    return {pin["name"]: json.loads(published[pin["name"]]) for pin in REGISTRY["pins"] if pin["holds"] == "schema"}


@pytest.fixture
def project_schemas(published: dict[str, str]) -> dict[str, Any]:
    return {pin["name"]: json.loads(published[pin["name"]]) for pin in REGISTRY["pins"] if pin["holds"] == "project_schema"}


@pytest.fixture
def definitions(published: dict[str, str]) -> dict[str, str]:
    return {pin["name"]: published[pin["name"]] for pin in REGISTRY["pins"] if pin["holds"] == "definition"}


def _definitions(texts: dict[str, str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for text in texts.values():
        found.update(dbt_spelling.definitions_in(text))
    return found


def test_every_key_the_schemas_allow_where_a_kept_key_is_read_is_on_a_list(schemas):
    findings = dbt_spelling.read_side(REGISTRY, schemas)
    assert findings == [], dbt_spelling.report(findings)


def test_every_kept_key_of_dbt_project_yml_is_allowed_by_a_schema(project_schemas):
    """Quiet, one way (#48, ruling 8.7): the pinned schemas allow keys of
    `dbt_project.yml` that crosslink does not read, and none is a finding."""

    allowed = set().union(*(dbt_spelling.keys_at(schema, "$") for schema in project_schemas.values()))
    kept = {entry["spelling"] for entry in REGISTRY["kept"] if dbt_spelling.PROJECT in entry["places"]}
    assert allowed - kept, "the schemas allow no key crosslink does not read, so this shows nothing of the one way"
    findings = dbt_spelling.project_side(REGISTRY, project_schemas)
    assert findings == [], dbt_spelling.report(findings)


def test_every_parameter_of_a_kept_test_is_on_a_list(definitions):
    findings = dbt_spelling.inputs(REGISTRY, _definitions(definitions))
    assert findings == [], dbt_spelling.report(findings)


def _properties(schema: Any, place: str) -> list[dict[str, Any]]:
    return [
        branch["properties"]
        for node in dbt_spelling.nodes_at(schema, place)
        for branch in dbt_spelling.branches(schema, node)
        if "properties" in branch
    ]


def _plant_key(schemas: dict[str, Any]) -> None:
    _properties(schemas["latest"], "$.models[]")[0]["x_planted"] = {"type": "string"}


def _drop_kept_key(schemas: dict[str, Any]) -> None:
    for schema in schemas.values():
        for properties in _properties(schema, "$.models[]"):
            properties.pop("columns", None)


@pytest.mark.parametrize(
    ("plant", "expected"),
    [
        pytest.param(_plant_key, "$.models[]: 'x_planted' is allowed by latest, and is on neither list", id="a key on neither list"),
        pytest.param(_drop_kept_key, "$.models[]: the kept key 'columns' is allowed by neither schema", id="a kept key no schema allows"),
    ],
)
def test_the_key_comparison_is_red_on_a_planted_schema(schemas, plant, expected):
    planted = copy.deepcopy(schemas)
    plant(planted)
    assert expected in dbt_spelling.read_side(REGISTRY, planted)


def test_the_project_comparison_is_red_on_a_kept_key_no_schema_allows(project_schemas):
    planted = copy.deepcopy(project_schemas)
    for schema in planted.values():
        for properties in _properties(schema, "$"):
            properties.pop("model-paths", None)
    assert dbt_spelling.project_side(REGISTRY, planted) == [
        "dbt_project.yml: the kept key 'model-paths' is allowed by neither schema"
    ]


def _relationships(parameters: str) -> Callable[[dict[str, str]], None]:
    def plant(texts: dict[str, str]) -> None:
        pattern = r"(\{%\s*test\s+relationships\s*\()[^)]*(\))"
        texts["dbt-adapters"], count = re.subn(pattern, rf"\g<1>{parameters}\g<2>", texts["dbt-adapters"])
        assert count == 1, "the planted definition was not found to plant into"
    return plant


def _drop_unique(texts: dict[str, str]) -> None:
    texts["dbt-adapters"], count = re.subn(r"\{%\s*test\s+unique\s*\(", "{% test x_unique(", texts["dbt-adapters"])
    assert count == 1, "the planted definition was not found to plant into"


@pytest.mark.parametrize(
    ("plant", "expected"),
    [
        pytest.param(_drop_unique, "the kept test 'unique' is defined in no pinned definition", id="a kept test undefined"),
        pytest.param(
            _relationships("model, column_name, to, target_field"),
            "relationships: the input 'field' is read and is no parameter of its definition", id="a read input renamed",
        ),
        pytest.param(
            _relationships("model, column_name, to, field, severity"),
            "relationships: the parameter 'severity' is on neither list", id="a parameter on neither list",
        ),
    ],
)
def test_the_input_comparison_is_red_on_a_planted_definition(definitions, plant, expected):
    planted = dict(definitions)
    plant(planted)
    assert expected in dbt_spelling.inputs(REGISTRY, _definitions(planted))


def _pin(name: str) -> dict[str, Any]:
    return dict(next(pin for pin in REGISTRY["pins"] if pin["name"] == name))


def test_a_fetched_file_whose_sha256_is_not_its_pins_is_refused(monkeypatch):
    monkeypatch.setattr(dbt_spelling, "fetch", lambda pin: b"a planted file")
    with pytest.raises(dbt_spelling.PinMismatch, match="^pin 'dbt-utils': .* nothing was compared$"):
        dbt_spelling.pinned([_pin("dbt-utils")])


def test_a_fetch_that_fails_raises_fetch_failed_naming_the_pin(monkeypatch):
    """The failure a run without the network ends in (#48, ruling 10.4):
    the pin, its repository, its path and its revision, then the error."""

    def refused(url: str) -> bytes:
        raise OSError("a planted refusal")

    monkeypatch.setattr(dbt_spelling, "_FAILED", {})
    monkeypatch.setattr(dbt_spelling, "fetch_url", refused)
    monkeypatch.setattr(dbt_spelling.time, "sleep", lambda seconds: None)
    pin = _pin("latest")
    expected = re.escape(f"pin 'latest': {pin['repository']} {pin['path']} at {pin['revision']}: ") + ".*a planted refusal"
    with pytest.raises(dbt_spelling.FetchFailed, match=expected):
        dbt_spelling.pinned([pin])


@pytest.mark.parametrize(
    ("name", "data"),
    [
        pytest.param("latest", b"<html>", id="a schema that is not JSON"),
        pytest.param("dbt-adapters", b"PK\x05\x06" + b"\x00" * 18, id="an archive without its member"),
    ],
)
def test_a_file_that_arrives_and_cannot_be_read_raises_fetch_failed(name, data):
    """A file that arrived, and is not what its pin says it holds, fails as a
    fetch does, naming the pin, rather than as whatever reads it next."""

    with pytest.raises(dbt_spelling.FetchFailed, match=f"^pin '{name}': "):
        dbt_spelling.member_text(_pin(name), data)


# --- The README's section, held to the kept list (#48, ruling 8.6) ------------------

#: The heading of the section ruling 2.7 asks for, written by #50.
SECTION = "## Which of dbt's spellings it reads"

#: A code span that names a dbt spelling: a lowercase name, which may hold
#: `-` as `model-paths` does, after at most one package prefix, written bare
#: or with the colon a key is written with. A span holding anything else,
#: such as `ref()`, `v=` or `ref('model')`, names a form or a call's
#: argument, not a spelling.
_SPELLING = re.compile(r"((?:[a-z_][a-z0-9_-]*\.)?[a-z_][a-z0-9_-]*):?")

#: The ignored tests the section may name, each as read as nothing: ruling
#: 2.1 asks it to say so of `not_null`. A name here that is not an ignored
#: test may not be named either.
READ_AS_NOTHING = frozenset({"not_null"})


class SectionNotFound(Exception):
    """The README does not hold the section once, or its list names no spelling."""


def named_spellings(readme: str) -> list[str]:
    """Each dbt spelling the section's list names, in order.

    The list is the section's bulleted items: each line that opens with
    `- `, and the indented lines that continue it, up to the next heading,
    with blank lines between items read through. **A span outside the list
    is not held:** the lead paragraph names the package's own modules and
    classes, and the paragraph after the list names a verdict, neither of
    them a spelling, so a key named in either passes unread. Refuses rather
    than returning an empty list, which would agree with any kept list.
    """

    lines = readme.splitlines()
    starts = [index for index, line in enumerate(lines) if line == SECTION]
    if len(starts) != 1:
        raise SectionNotFound(f"expected the heading {SECTION!r} once in the README, found it {len(starts)} times")
    section: list[str] = []
    for line in lines[starts[0] + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    if not any(line.startswith("- ") for line in section):
        raise SectionNotFound("the section holds no list")
    listed: list[str] = []
    in_item = False
    for line in section:
        if line.startswith("- "):
            in_item = True
        elif not line.strip():
            continue
        elif not line.startswith(" "):
            in_item = False
        if in_item:
            listed.append(line.strip())
    spans = re.findall(r"`([^`]+)`", " ".join(listed))
    spellings = [found.group(1) for span in spans if (found := _SPELLING.fullmatch(span))]
    if not spellings:
        raise SectionNotFound("the section's list names no spelling, so the case would agree with any kept list")
    return spellings


def unread(spellings: list[str], registry: dict[str, Any]) -> list[str]:
    """Each named spelling the parsers do not read, once, sorted.

    A spelling is read when the kept list carries it. One that
    `READ_AS_NOTHING` names, and the ignored list carries as a test, may be
    named too, as read as nothing: the section says so of `not_null` (#48,
    ruling 2.1). Any other ignored spelling may not.
    """

    allowed = {str(entry["spelling"]) for entry in registry["kept"]}
    allowed |= {
        str(entry["spelling"]) for entry in registry["ignored"]
        if entry["kind"] == "test" and entry["spelling"] in READ_AS_NOTHING
    }
    return sorted({spelling for spelling in spellings if spelling not in allowed})


def test_every_spelling_the_readme_names_is_read():
    named = named_spellings(README.read_text(encoding="utf-8"))
    assert unread(named, REGISTRY) == []


def _with_item(item: str) -> str:
    """The README with `item` as the section's first bullet."""

    readme = README.read_text(encoding="utf-8")
    first = readme.index(f"{SECTION}\n")
    anchor = readme.index("\n- **", first) + 1
    return readme[:anchor] + f"- **Planted.** {item}\n" + readme[anchor:]


def _with_last_item(item: str) -> str:
    """The README with `item` as a bullet after the section's last one, a
    blank line between them, as one Markdown list."""

    readme = README.read_text(encoding="utf-8")
    first = readme.index(f"{SECTION}\n")
    anchor = readme.index("\n\n**", readme.index("\n- **", first)) + 1
    return readme[:anchor] + f"\n- **Planted.** {item}\n" + readme[anchor:]


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        pytest.param(lambda: _with_item("The key `x_planted:` is read."), ["x_planted"], id="a spelling on neither list"),
        pytest.param(lambda: _with_item("A column's `accepted_values` is a key."), ["accepted_values"], id="an ignored test"),
        pytest.param(lambda: _with_item("The key `seed-paths:` is read."), ["seed-paths"], id="a hyphenated key"),
        pytest.param(lambda: _with_last_item("The key `x_planted:` is read."), ["x_planted"], id="a bullet after a blank line"),
    ],
)
def test_the_readme_case_is_red_on_a_planted_spelling(readme, expected):
    assert unread(named_spellings(readme()), REGISTRY) == expected


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        pytest.param("## Another heading\n\n- `models:`\n", "found it 0 times", id="no section"),
        pytest.param(f"{SECTION}\n\n- `models:`\n\n{SECTION}\n\n- `models:`\n", "found it 2 times", id="the section twice"),
        pytest.param(f"{SECTION}\n\nA paragraph naming `models:`.\n", "holds no list", id="a section with no list"),
        pytest.param(f"{SECTION}\n\n- **Calls.** `ref()` and `v=`.\n", "names no spelling", id="a list naming no spelling"),
    ],
)
def test_the_readme_case_refuses_a_section_it_cannot_read(readme, expected):
    """A case that found nothing to hold would pass, which reads the same as
    a README that agrees with the kept list, so each is a refusal."""

    with pytest.raises(SectionNotFound, match=expected):
        named_spellings(readme)


# --- The newest, read by the daily run (#48, rulings 9.2 and 10.2; #54) -----------

def test_the_daily_run_sets_the_variable_published_reads():
    """`.github/workflows/dbt-newest.yml` names the file of revisions by the
    variable `published` reads, resolves it with this module's command line,
    and names in its `--at` refs each repository a pin reads: a rename on
    either side reads the pins in the newest's place, or drops a dispatch's
    ref."""

    workflow = (dbt_spelling.REGISTRY.parent.parent / ".github" / "workflows" / "dbt-newest.yml").read_text(encoding="utf-8")
    assert f"{dbt_spelling.NEWEST}: " in workflow
    assert "python tests/dbt_spelling.py --out " in workflow
    named = set(re.findall(r'--at "([^"=]+)=', workflow))
    assert named == {str(pin["repository"]) for pin in REGISTRY["pins"]}, named


def _wheel(member: str) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(member, "{% test unique(model, column_name) %}{% endtest %}")
    return data.getvalue()


def test_published_reads_each_pin_where_the_newest_file_says_unchecked(monkeypatch, tmp_path):
    revisions = {str(pin["name"]): {"revision": f"r-{pin['name']}"} for pin in REGISTRY["pins"]}
    revisions["dbt-adapters"]["path"] = "dbt_adapters-9.9.9-py3-none-any.whl"
    (tmp_path / "revisions.json").write_text(json.dumps(revisions), encoding="utf-8")
    monkeypatch.setenv(dbt_spelling.NEWEST, str(tmp_path / "revisions.json"))
    read: list[tuple[str, str, str]] = []

    def fetch(pin: dict[str, Any], at: str) -> bytes:
        read.append((str(pin["name"]), at, str(pin["path"])))
        return _wheel(str(pin["member"])) if "member" in pin else b"{}"

    monkeypatch.setattr(dbt_spelling, "_fetch", fetch)
    texts = dbt_spelling.published(REGISTRY["pins"])

    assert sorted(read) == sorted((name, at["revision"], at.get("path", _pin(name)["path"])) for name, at in revisions.items())
    assert set(texts) == set(revisions)


def test_without_the_newest_published_reads_each_pin_checked(monkeypatch):
    """A pull-request run sets no `NEWEST`, and reads each pin checked
    against its sha256 (#48, ruling 10.1)."""

    monkeypatch.delenv(dbt_spelling.NEWEST, raising=False)
    monkeypatch.setattr(dbt_spelling, "_fetch", lambda pin, at: b"planted")

    with pytest.raises(dbt_spelling.PinMismatch, match="^pin 'dbt-utils': "):
        dbt_spelling.published([_pin("dbt-utils")])


def test_the_newest_of_each_pin_is_resolved_as_its_newest_field_says(monkeypatch):
    head = "c" * 40
    calls: list[tuple[str, ...]] = []

    def run(*argv: str) -> str:
        calls.append(argv)
        if argv[0] == "gh":
            return "1.9.9\n"
        return "".join(f"{head}\t{name}\n" for name in argv[3:])

    release = {"info": {"version": "9.9.9"}, "urls": [
        {"filename": "dbt_adapters-9.9.9-py3-none-any.whl", "packagetype": "bdist_wheel"},
        {"filename": "dbt_adapters-9.9.9.tar.gz", "packagetype": "sdist"},
    ]}
    monkeypatch.setattr(dbt_spelling, "_run", run)
    monkeypatch.setattr(dbt_spelling, "fetch_url", lambda url: json.dumps(release).encode())
    found = dbt_spelling.newest(REGISTRY["pins"], {"dbt-labs/dbt-jsonschema": ""})

    assert {name: (at["revision"], at.get("path")) for name, at in found.items()} == {
        **{str(pin["name"]): (head, None) for pin in REGISTRY["pins"] if pin["repository"] == "dbt-labs/dbt-jsonschema"},
        "dbt-utils": ("1.9.9", None),
        "dbt-adapters": ("9.9.9", "dbt_adapters-9.9.9-py3-none-any.whl"),
    }
    assert [argv[3:] for argv in calls if "https://github.com/dbt-labs/dbt-jsonschema" in argv] == [("HEAD",)]


def test_a_ref_a_dispatch_gives_is_read_in_place_of_the_newest(monkeypatch):
    def refuse(*argv: str) -> str:
        raise AssertionError(f"resolved the newest where a ref was given: {argv}")

    monkeypatch.setattr(dbt_spelling, "_run", refuse)
    commit = "a" * 40
    found = dbt_spelling.newest([_pin("latest")], {"dbt-labs/dbt-jsonschema": commit})

    assert found["latest"]["revision"] == commit
