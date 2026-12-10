# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""dbt's spelling, as crosslink reads it, compared with dbt's published files.

`registries/dbt-spelling.yml` holds the `kept` list of the dbt spellings the
parsers in `crosslink.declarations` read, and where they read each, with the
two keys of `dbt_project.yml` that `crosslink.dbt` reads (#48, ruling 8.7); the
`ignored` list of the ones they leave unread on purpose, each with its reason;
and the `pins` of the published files both are compared with (#48, rulings
7.1, 8.1 and 8.5). This module loads that file, fetches the pinned files and
compares; `tests/test_dbt_spelling.py` runs it in the `tests` job on every
pull request (#48, ruling 9.3). It is the read side of the comparison #48's
decision 4 rules, in the shape dagster-dex built (its `scripts/dbt_spelling.py`).

**The file is loaded by `load`, which refuses a key written twice** in any
mapping, naming the key and the line of its second appearance (ruling 8.5).
PyYAML's `safe_load` keeps the last value of a repeated key and says nothing,
so no check on the loaded data could see the repeat.

**Fetched, never copied** (#48, ruling 10.1). Nothing of dbt's is tracked
here: `latest_fusion` holds bytes outside ASCII, which this repository refuses.
Each file is fetched at its pinned revision and checked against the sha256
recorded beside its pin before anything reads it. Fetched files are read as
text and JSON; a distribution is opened as an archive and one member read
from it. Nothing fetched is imported, executed or installed.

**A fetch that fails raises `FetchFailed`, naming the pin, the repository,
the path and the revision** (#48, ruling 10.4), and a file whose sha256 is not
its pin's raises `PinMismatch`. A file that arrives and cannot be read as its
pin says, a wheel without its member or a schema that is not JSON, is a
`FetchFailed` too. Neither is caught anywhere in the suite, so a run without
the network fails and names the fetch, and skips nothing. A fetch that failed
is not tried again in the same process: its `FetchFailed` is raised again, so
a host that hangs costs one pin's `ATTEMPTS`, not that once per test.

**The comparisons are pure functions of what they are handed**, so a test can
hand them a planted copy of a schema or a definition after the sha256 check
and see them go red.

- `read_side`, for each place in a declaration file a kept `key` is read at:
  a key either schema allows there that is on neither list, and a kept key
  neither schema allows (#48, ruling 8.1).
- `project_side`, for `dbt_project.yml`, one way: a kept key neither
  `dbt_project` schema allows at its top level. A key they allow there that
  crosslink does not read is not compared, so the ignored list holds none
  (#48, ruling 8.7).
- `inputs`, for each kept `test`: the test is defined in a pinned
  definition, each input read is a parameter of it, and each other parameter
  is on the ignored list (#48, rulings 4.3 and 8.3). A test written under a
  package's prefix is looked up by the name after it.

A `form` (`ref()`) is compared with nothing published: no schema constrains
the text of `to:` or `model:`. Its contract case holds it to the parsers
alone.

**The write side** (#48, rulings 4.2, 8.2 and 5.5) validates what the
builders of `crosslink.conformance` write against each pinned schema with a
JSON Schema validator, `jsonschema`, and reads each error as a `Refusal`: the
place it sits at, and the properties it names as `missing` or `unexpected`.
`unexempted` is each refusal the file's `exempt` list does not cover, and
`unused` each write, place and property an exemption lists that no refusal it
covers has, so the list is held to what is written both ways.
`tests/test_dbt_spelling_writes.py` runs both.

**What a schema allows at a place** is the keys it names there under
`properties`, followed through `$ref`, `anyOf`, `oneOf`, `allOf` and the
`then` and `else` of a conditional. A place a schema leaves open, through
`patternProperties` or an `additionalProperties` schema, allows no key by
name, so a kept key allowed only that way reads as allowed by neither. It is
an approximation of JSON Schema: where `properties` names a key, a
`patternProperties` that also matches it is not read.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import re
import time
import urllib.request
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema.exceptions import ValidationError
from jsonschema.validators import validator_for

#: The file of lists and pins, at the top of the tree, outside `src`, so it
#: ships in neither the wheel nor the sdist (#48, ruling 8.5).
REGISTRY = Path(__file__).resolve().parent.parent / "registries" / "dbt-spelling.yml"

#: The place a kept key of `dbt_project.yml` is read at, its top level
#: (#48, ruling 8.7). Every other place is a path in a declaration file.
PROJECT = "dbt_project.yml"

#: The `holds` of a pin that is a JSON Schema: of a declaration file, and of
#: `dbt_project.yml`.
SCHEMAS = ("schema", "project_schema")

#: Where the pinned files come from, by the `source` field of a pin.
_GITHUB_RAW = "https://raw.githubusercontent.com/{repository}/{revision}/{path}"
_PYPI_RELEASE = "https://pypi.org/pypi/{repository}/{revision}/json"

#: How often a fetch is tried before its failure is the run's. A transient
#: refusal from a host is not dbt moving.
ATTEMPTS = 3

#: What opens each line a comparison writes for one finding.
FINDING = "dbt finding:"

#: Each fetch that failed in this process, by pin, revision and path, as the
#: message its `FetchFailed` carried: raised again rather than tried again.
_FAILED: dict[tuple[str, str, str], str] = {}

#: A test's definition in Jinja: `{% test <name>(<parameters>) %}`.
_TEST_DEFINITION = re.compile(r"\{%-?\s*test\s+(\w+)\s*\((.*?)\)\s*-?%\}", re.DOTALL)


# --- The file -------------------------------------------------------------------

class RepeatedKey(yaml.constructor.ConstructorError):
    """A key written twice in one mapping of the file."""


class _Loader(yaml.SafeLoader):
    """`yaml.SafeLoader`, refusing a repeated key in any mapping."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise RepeatedKey(
                    "while constructing a mapping", node.start_mark,
                    f"found the key {key!r} a second time", key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def loads(text: str) -> Any:
    """The data `text` holds, refusing a key written twice in one mapping."""

    return yaml.load(text, Loader=_Loader)


def load(path: Path = REGISTRY) -> Any:
    """The data the file at `path` holds, as `loads` reads it."""

    return loads(path.read_text(encoding="utf-8"))


# --- The pinned files -------------------------------------------------------------

class PinMismatch(Exception):
    """A fetched file whose sha256 is not the one recorded with its pin."""


class FetchFailed(Exception):
    """A pin's file that could not be fetched: its message opens `pin '<name>':`."""


def report(findings: Iterable[str]) -> str:
    """`findings` as an assertion message: one line each, opening with `FINDING`."""

    return "\n".join(f"{FINDING} {finding}" for finding in findings)


def fetch_url(url: str) -> bytes:
    """The bytes at `url`, tried `ATTEMPTS` times before the error is raised."""

    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return bytes(response.read())
        except (OSError, http.client.HTTPException):
            if attempt == ATTEMPTS:
                raise
            time.sleep(2 * attempt)
    raise AssertionError("unreachable: the last attempt returns or raises")


def fetch(pin: Mapping[str, Any]) -> bytes:
    """The file `pin` names, at its revision, unchecked.

    For a `pypi` pin, `path` is a file of the release and the result is that
    file's bytes; `member` names the file inside it, read by `member_text`.

    Whatever stops the file arriving, a host's refusal after `ATTEMPTS`, an
    answer that is not the release's JSON, or a release without the file, is
    raised as `FetchFailed`.
    """

    at = str(pin["revision"])
    tried = (str(pin["name"]), at, str(pin["path"]))
    if tried in _FAILED:
        raise FetchFailed(_FAILED[tried])
    try:
        return _fetch(pin, at)
    except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError) as exc:
        _FAILED[tried] = _failure(pin, at, exc)
        raise FetchFailed(_FAILED[tried]) from exc


def _failure(pin: Mapping[str, Any], at: str, exc: Exception) -> str:
    """A `FetchFailed` message: `pin '<name>': <repository> <path> at <revision>: <why>`."""

    return f"pin {pin['name']!r}: {pin['repository']} {pin['path']} at {at}: {exc!r}"


def _fetch(pin: Mapping[str, Any], at: str) -> bytes:
    if pin["source"] == "github":
        return fetch_url(_GITHUB_RAW.format(repository=pin["repository"], revision=at, path=pin["path"]))
    release = json.loads(fetch_url(_PYPI_RELEASE.format(repository=pin["repository"], revision=at)))
    for file in release["urls"]:
        if file["filename"] == pin["path"]:
            return fetch_url(str(file["url"]))
    raise LookupError(f"{pin['repository']} {at} publishes no file named {pin['path']}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked(pin: Mapping[str, Any], data: bytes) -> bytes:
    """`data`, once its sha256 is the one recorded with `pin`; else `PinMismatch`."""

    found = sha256(data)
    if found != pin["sha256"]:
        raise PinMismatch(
            f"pin {pin['name']!r}: {pin['repository']} {pin['path']} at {pin['revision']} "
            f"has sha256 {found}, and the pin records {pin['sha256']}; nothing was compared"
        )
    return data


def member_text(pin: Mapping[str, Any], data: bytes) -> str:
    """The text a pin is read for: its `member` inside an archive, or the file.

    A file that cannot be read so, an archive without the member or text that
    is not UTF-8, or a schema that is not JSON, raises `FetchFailed`: the file
    arrived, and what arrived is not what the pin says it holds.
    """

    try:
        if "member" in pin:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return archive.read(str(pin["member"])).decode("utf-8")
        text = data.decode("utf-8")
        if pin.get("holds") in SCHEMAS:
            json.loads(text)
        return text
    except (KeyError, zipfile.BadZipFile, ValueError) as exc:
        raise FetchFailed(_failure(pin, str(pin["revision"]), exc)) from exc


def pinned(pins: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Each pin's text by its name, fetched at its revision and checked first."""

    return {str(pin["name"]): member_text(pin, checked(pin, fetch(pin))) for pin in pins}


# --- Places --------------------------------------------------------------------

def segments(place: str) -> list[str]:
    """`$.models[].columns[]` -> `['models[]', 'columns[]']`; `$` -> `[]`."""

    if not place.startswith("$"):
        raise ValueError(f"{place!r} is not a path from the document root")
    return [part for part in place[1:].split(".") if part]


def branches(schema: Mapping[str, Any], node: Any) -> list[Mapping[str, Any]]:
    """Every subschema `node` stands for, through references, combinators and conditionals."""

    found: list[Mapping[str, Any]] = []
    stack = [node]
    seen: set[int] = set()
    while stack:
        current = stack.pop()
        if not isinstance(current, dict) or id(current) in seen:
            continue
        seen.add(id(current))
        found.append(current)
        if "$ref" in current:
            target: Any = schema
            for part in str(current["$ref"]).lstrip("#/").split("/"):
                target = target[part]
            stack.append(target)
        for combinator in ("anyOf", "oneOf", "allOf"):
            stack.extend(current.get(combinator, []))
        stack.extend(current[branch] for branch in ("then", "else") if branch in current)
    return found


def _named(branch: Mapping[str, Any], name: str) -> list[Any]:
    """What `branch` says of the value under `name`, as JSON Schema chooses it."""

    properties = branch.get("properties", {})
    if name in properties:
        return [properties[name]]
    patterns = [sub for pattern, sub in branch.get("patternProperties", {}).items() if re.search(pattern, name)]
    if patterns:
        return patterns
    extra = branch.get("additionalProperties")
    return [extra] if isinstance(extra, dict) else []


def nodes_at(schema: Mapping[str, Any], place: str) -> list[Any]:
    """The subschemas that describe the value at `place`."""

    nodes: list[Any] = [schema]
    for segment in segments(place):
        name, items = (segment[:-2], True) if segment.endswith("[]") else (segment, False)
        nodes = [sub for node in nodes for branch in branches(schema, node) for sub in _named(branch, name)]
        if items:
            nodes = [branch["items"] for node in nodes for branch in branches(schema, node) if isinstance(branch.get("items"), dict)]
    return nodes


def keys_at(schema: Mapping[str, Any], place: str) -> set[str]:
    """The keys `schema` names under `properties` for a mapping at `place`."""

    return {
        str(key)
        for node in nodes_at(schema, place)
        for branch in branches(schema, node)
        for key in branch.get("properties", {})
    }


# --- Definitions ---------------------------------------------------------------

def _split_parameters(text: str) -> list[str]:
    """Top-level comma-separated parameters, each without its default."""

    parts: list[str] = []
    depth, start = 0, 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return [part.split("=", 1)[0].strip() for part in parts if part.strip()]


def definitions_in(text: str) -> dict[str, list[str]]:
    """Each `{% test <name>(<parameters>) %}` in `text`, as its parameters."""

    return {match.group(1): _split_parameters(match.group(2)) for match in _TEST_DEFINITION.finditer(text)}


# --- The comparisons -----------------------------------------------------------

def _on_a_list(registry: Mapping[str, Any], place: str) -> set[str]:
    """The spellings either list holds at `place`.

    The keys beside a test's name are its inputs, so at a place whose last
    segment names a test, that test's inputs on either list count as listed:
    the input comparison, not this one, holds them.
    """

    entries = [*registry["kept"], *registry["ignored"]]
    last = segments(place)[-1] if segments(place) else ""
    listed = {str(entry["spelling"]) for entry in entries if place in entry["places"]}
    listed.update(str(entry["spelling"]) for entry in entries if entry["kind"] == "input" and last in entry["places"])
    return listed


def read_side(registry: Mapping[str, Any], schemas: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """What the kept and ignored lists disagree with the schemas about, as findings.

    Red both ways (#48, ruling 8.1): at each place a kept key is read, a key
    either schema allows that is on neither list, and a kept key neither
    schema allows.
    """

    findings: list[str] = []
    kept = [entry for entry in registry["kept"] if entry["kind"] == "key"]
    for place in sorted({place for entry in kept for place in entry["places"] if place != PROJECT}):
        named = {name: keys_at(schema, place) for name, schema in schemas.items()}
        allowed = set().union(*named.values())
        for key in sorted(allowed - _on_a_list(registry, place)):
            by = ", ".join(name for name, keys in named.items() if key in keys)
            findings.append(f"{place}: {key!r} is allowed by {by}, and is on neither list")
        findings.extend(
            f"{place}: the kept key {entry['spelling']!r} is allowed by neither schema"
            for entry in kept
            if place in entry["places"] and entry["spelling"] not in allowed
        )
    return findings


def project_side(registry: Mapping[str, Any], schemas: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Each kept key of `dbt_project.yml` neither schema allows, as findings.

    One way (#48, ruling 8.7): a key the schemas allow that crosslink does
    not read is not compared.
    """

    allowed = set().union(*(keys_at(schema, "$") for schema in schemas.values()))
    return [
        f"{PROJECT}: the kept key {entry['spelling']!r} is allowed by neither schema"
        for entry in registry["kept"]
        if PROJECT in entry["places"] and entry["spelling"] not in allowed
    ]


def inputs(registry: Mapping[str, Any], definitions: Mapping[str, list[str]]) -> list[str]:
    """What the kept and ignored lists disagree with the tests' definitions about.

    Red both ways (#48, ruling 8.3): an input read that is no parameter of
    its test's definition, and a parameter on neither list.
    """

    findings: list[str] = []
    for test in sorted({str(entry["spelling"]) for entry in registry["kept"] if entry["kind"] == "test"}):
        defined = test.rsplit(".", 1)[-1]
        if defined not in definitions:
            findings.append(f"the kept test {test!r} is defined in no pinned definition")
            continue
        parameters = set(definitions[defined])
        read = {str(e["spelling"]) for e in registry["kept"] if e["kind"] == "input" and test in e["places"]}
        ignored = {str(e["spelling"]) for e in registry["ignored"] if e["kind"] == "input" and test in e["places"]}
        findings.extend(f"{test}: the input {name!r} is read and is no parameter of its definition" for name in sorted(read - parameters))
        findings.extend(f"{test}: the parameter {name!r} is on neither list" for name in sorted(parameters - read - ignored))
    return findings


# --- The write side --------------------------------------------------------------

@dataclass(frozen=True)
class Refusal:
    """One error a schema raises on a document a builder writes.

    `place` is the error's path with each index written `[]`, in the file's
    own syntax for `places`; `at` keeps the indices. `names` is what the
    error says is wrong, as `("missing", property)` and `("unexpected",
    property)` pairs read from its innermost errors (`named`). An error that
    names no property, such as a value of the wrong type, has no names, and
    no exemption covers it; nor does one whose deeper errors hold such an
    error, which it names `unnamed`.
    """

    schema: str
    write: str
    at: str
    place: str
    validator: str
    names: frozenset[tuple[str, str]]

    def __str__(self) -> str:
        named = ", ".join(f"{kind} {name!r}" for kind, name in sorted(self.names)) or "no property"
        return f"{self.write} against {self.schema}: {self.at}: {self.validator} ({named})"


def place_of(path: Iterable[str | int]) -> str:
    """`['metrics', 0, 'type_params']` -> `$.metrics[].type_params`."""

    return "$" + "".join("[]" if isinstance(part, int) else f".{part}" for part in path)


def at_of(path: Iterable[str | int]) -> str:
    """`['metrics', 0]` -> `$.metrics[0]`."""

    return "$" + "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in path)


def _leaves(error: ValidationError) -> Iterator[ValidationError]:
    """The innermost errors under `error`: itself when it has no context."""

    stack = [error]
    while stack:
        current = stack.pop()
        if current.context:
            stack.extend(current.context)
        else:
            yield current


def _names_of(leaf: ValidationError) -> set[tuple[str, str]]:
    """The properties one innermost error names, read from the instance.

    An `additionalProperties` error names each key of the instance its
    schema's `properties` does not name. A key a `patternProperties` beside
    it allows is named too: neither pinned schema has such a pair at a place
    a builder writes, and a name too many only leaves the refusal covered by
    no exemption, so it reads red rather than hiding.
    """

    instance = leaf.instance if isinstance(leaf.instance, dict) else {}
    if leaf.validator == "required":
        return {("missing", str(name)) for name in leaf.validator_value if name not in instance}
    if leaf.validator == "additionalProperties":
        schema = leaf.schema if isinstance(leaf.schema, dict) else {}
        properties = schema.get("properties", {})
        return {("unexpected", str(name)) for name in instance if name not in properties}
    return set()


def named(error: ValidationError) -> frozenset[tuple[str, str]]:
    """What `error` says is wrong, as the properties its innermost errors name.

    Under a combinator (`anyOf`, `oneOf`) the innermost errors are every
    branch's. Those deeper in the document than `error` itself are read when
    there are any: they say what is wrong inside the value, where the errors
    at its own path say only which branch it did not take.

    A deeper error that names no property, such as a wrong type or a value
    outside an enum, is named `("unnamed", "<validator> at <path>")`, which
    no exemption lists, so a second defect inside an exempted value cannot
    hide behind the one exempted.
    """

    leaves = list(_leaves(error))
    depth = len(error.absolute_path)
    deeper = [leaf for leaf in leaves if len(leaf.absolute_path) > depth]
    names = {name for leaf in (deeper or leaves) for name in _names_of(leaf)}
    names.update(
        ("unnamed", f"{leaf.validator} at {at_of(leaf.absolute_path)}")
        for leaf in deeper
        if not _names_of(leaf)
    )
    return frozenset(names)


def refusals(write: str, document: Any, schemas: Mapping[str, Mapping[str, Any]]) -> list[Refusal]:
    """Every error each schema raises on `document`, which `write` names."""

    found: list[Refusal] = []
    for name, schema in schemas.items():
        validator = validator_for(schema)(schema)
        for error in validator.iter_errors(document):
            path = list(error.absolute_path)
            found.append(Refusal(name, write, at_of(path), place_of(path), str(error.validator), named(error)))
    return sorted(found, key=str)


def _covers(entry: Mapping[str, Any], refusal: Refusal) -> bool:
    """Whether one exemption covers `refusal`: its schema, one of its writes,
    one of its places, and nothing named that the entry does not name."""

    allowed = {(str(entry["refusal"]), str(name)) for name in entry["properties"]}
    return (
        refusal.schema == entry["schema"]
        and refusal.write in entry["writes"]
        and refusal.place in entry["places"]
        and bool(refusal.names)
        and refusal.names <= allowed
    )


def unexempted(found: Iterable[Refusal], exempt: Sequence[Mapping[str, Any]]) -> list[str]:
    """Each refusal no exemption covers, as a finding."""

    return [str(refusal) for refusal in found if not any(_covers(entry, refusal) for entry in exempt)]


def unused(found: Iterable[Refusal], exempt: Sequence[Mapping[str, Any]]) -> list[str]:
    """Each exemption that covers no refusal, and each write, place and
    property an exemption lists and no refusal it covers has, as a finding:
    an exemption is held to what is written."""

    refused = list(found)
    findings: list[str] = []
    for index, entry in enumerate(exempt):
        covered = [refusal for refusal in refused if _covers(entry, refusal)]
        if not covered:
            findings.append(f"exempt[{index}] covers no refusal of what is written")
        used = {
            ("writes", "the write"): {refusal.write for refusal in covered},
            ("places", "the place"): {refusal.place for refusal in covered},
            ("properties", "the property"): {name for refusal in covered for _, name in refusal.names},
        }
        for (field, what), values in used.items():
            findings.extend(
                f"exempt[{index}] lists {what} {value!r}, and no refusal it covers has it"
                for value in entry[field]
                if value not in values
            )
    return findings
