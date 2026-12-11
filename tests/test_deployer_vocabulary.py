# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""What the documents say the comparer and the producer write, held to the constants.

A deployer reads the values the two processes write, and the names they are
run with, from the documents before from the code. Each value is a constant
in `src/crosslink` (#56, ruling 7.3), and each document's statement of it is
a copy. This file holds the copies:

  - the table under *What the comparer and the producer write* in
    `README.md`, both ways (rulings 4.2 and 4.7): each row states the value
    its constant holds and, in *Written by*, the process whose module
    defines the constant, and each public string constant of the modules
    that write a line has a row, or is in `_NOT_TABLED` with its reason;
  - the codes `SECURITY.md` and `docs/design/write-path.md` name in
    backticks, fenced blocks included, one way (ruling 8.2): each is a value
    of one of the package's sets, or of `ration.frame`'s controls for a
    frame control. A word in backticks there that is not a code is in
    `_NOT_CODES` with its reason, so a code renamed in the package reads red
    where a document still names the old one;
  - the deployer's names, `DSN_VARIABLE`, `USER_AGENT` and `DEFAULT_BIND`,
    equal to what `README.md`, `SECURITY.md` and `write-path.md` state
    (ruling 8.2). Each is read by its shape, in prose and in fenced blocks,
    backticked or not. Every IPv4 address with a port in those documents is
    read as a statement of `DEFAULT_BIND`: a document showing another
    address, such as one bound for a deployment, would read red here, and
    the shape would then need narrowing.

The field a row names beside its value, such as `"event"`, is read by a
person: it is a literal of the code that writes the line, and no constant
holds it.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest
from ration import frame as framing

REPO = Path(__file__).resolve().parent.parent

#: The modules whose public string constants are what a line of the comparer
#: or the producer carries.
_WRITERS = ("serve", "service", "produce", "wire")
_HEADING = "## What the comparer and the producer write"

#: Public string constants of `_WRITERS` that are not a value a line
#: carries, each with what it is instead. Held both ways: each is such a
#: constant, and none has a row. A registry, whose home is this file (#56,
#: ruling 4.7,
#: https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7607061084).
_NOT_TABLED = {
    "serve.DEFAULT_BIND": "the address the comparer binds by default, a deployer's name held below",
    "serve.LEDGER_SUFFIX": "the suffix of the ledger file's name, which no line carries as a value of its own",
    "produce.DSN_VARIABLE": "the environment variable the producer reads, a deployer's name held below",
    "produce.USER_AGENT": "the User-Agent the producer sends, a deployer's name held below",
    "wire.FINGERPRINT_KIND": "the payload kind inside the envelope, which no line carries",
}

#: The documents whose codes are held one way (ruling 8.2).
_CODE_DOCUMENTS = ("SECURITY.md", "docs/design/write-path.md")
#: The shape of a code: lowercase words, joined by hyphens.
_CODE_SHAPED = re.compile(r"[a-z]+(?:-[a-z]+)*")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")

#: Words those documents write in backticks, shaped like a code and not
#: one, each with what it is. Held both ways: each is written, and none is a
#: code (ruling 4.6's pattern).
_NOT_CODES = {
    "budget": "a parameter of `generate`",
    "control": "a field of the comparer's line",
    "diff": "a function of `crosslink.delta`",
    "event": "a field of each line either process writes",
    "generate": "a function, and a module, of the package",
    "git": "the program `crosslink.deliver` runs",
    "isinstance": "Python's own function",
    "kind": "a field of the comparer's verdict line",
    "layer": "a field of the comparer's line",
    "model-paths": "a key of a dbt project's header file",
    "no": "a cell of the seam table, read by `tests/test_documents.py`",
    "objective": "a field of the comparer's first line",
    "observe": "a function of `crosslink.service`",
    "ration": "the package the frame codec is in",
    "verify": "a function, and a module, of the package",
}

#: Where `README.md`, `SECURITY.md` and `write-path.md` state a deployer's
#: name, each read by its shape, fenced blocks included, so a name changed
#: on one side reads red (ruling 8.2).
_NAME_DOCUMENTS = ("README.md", "SECURITY.md", "docs/design/write-path.md")
_NAMES = {
    "serve.DEFAULT_BIND": re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}:\d{1,5}\b"),
    "produce.DSN_VARIABLE": re.compile(r"\b[A-Z][A-Z0-9_]*_DSN\b"),
    "produce.USER_AGENT": re.compile(r"(?<![\w/.-])[a-z][a-z-]*/\d+(?![\w/.])"),
}


def _constant(dotted: str) -> object:
    module, name = dotted.split(".")
    return getattr(importlib.import_module(f"crosslink.{module}"), name)


def _public_strings(module: str) -> dict[str, str]:
    """Each name in ``crosslink.<module>``'s `__all__` bound to a string, as
    ``module.NAME``."""

    found = importlib.import_module(f"crosslink.{module}")
    return {
        f"{module}.{name}": value
        for name in found.__all__
        if isinstance(value := getattr(found, name), str)
    }


def _written() -> dict[str, str]:
    """Every public string constant of the modules that write a line."""

    return {dotted: value for module in _WRITERS for dotted, value in _public_strings(module).items()}


#: The process that writes the values of each module in `_WRITERS`: the
#: producer writes `produce`'s, and the comparer the rest.
_WRITTEN_BY = {"serve": "comparer", "service": "comparer", "wire": "comparer", "produce": "producer"}


def _table() -> dict[str, tuple[str, str]]:
    """The README table's rows, as ``{constant: (written by, value)}``."""

    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert text.count(_HEADING + "\n") == 1, f"README.md has no one section {_HEADING!r}"
    section = text.split(_HEADING + "\n", 1)[1].split("\n## ", 1)[0]
    rows: dict[str, tuple[str, str]] = {}
    for line in section.splitlines():
        if not line.startswith("|") or re.fullmatch(r"[|\s:-]+", line):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if cells[1] == "Field and value":
            continue
        written = re.fullmatch(r'`"[a-z_]+": "([^"]+)"`', cells[1])
        constant = re.fullmatch(r"`([a-z]+\.[A-Z_]+)`", cells[2])
        assert written and constant, f"a row this file cannot read: {line}"
        assert constant.group(1) not in rows, f"two rows name {constant.group(1)}"
        rows[constant.group(1)] = (cells[0], written.group(1))
    return rows


def test_each_row_states_the_value_its_constant_holds() -> None:
    wrong = {}
    for dotted, (writer, value) in _table().items():
        module = dotted.split(".")[0]
        if module not in _WRITERS or dotted not in _written():
            wrong[dotted] = f"{value!r}, and no public string constant of the writers is named so"
        elif _constant(dotted) != value:
            wrong[dotted] = f"{value!r}, where the constant holds {_constant(dotted)!r}"
        elif writer != _WRITTEN_BY[module]:
            wrong[dotted] = f"written by {writer!r}, where {module!r} is the {_WRITTEN_BY[module]}'s"
    assert not wrong, f"rows the constants do not hold: {wrong}"


def test_each_value_the_processes_write_has_a_row() -> None:
    expected = set(_written()) - set(_NOT_TABLED)
    # The positive control: a table read as empty against writers read as
    # empty would agree.
    assert len(expected) > 10, sorted(expected)
    untabled = sorted(expected - set(_table()))
    assert not untabled, f"written, and in no row of the table: {untabled}"


def test_the_constants_left_out_of_the_table_are_each_a_public_string_with_no_row() -> None:
    unknown = sorted(set(_NOT_TABLED) - set(_written()))
    tabled = sorted(set(_NOT_TABLED) & set(_table()))
    assert not unknown, f"left out, and no public string constant of the writers: {unknown}"
    assert not tabled, f"left out, and in the table: {tabled}"


def _codes() -> frozenset[str]:
    """Each value of the package's sets a document may name, and the frame's
    controls, which `ration.frame` defines."""

    tabled = {value for dotted, value in _written().items() if dotted not in _NOT_TABLED}
    kinds = set(_public_strings("findings").values())
    return frozenset(tabled | kinds | framing.CONTROLS)


def _code_shaped(document: str) -> set[str]:
    text = (REPO / document).read_text(encoding="utf-8")
    return {span for span in _CODE_SPAN.findall(text) if _CODE_SHAPED.fullmatch(span)}


def test_each_code_the_documents_name_is_a_value_of_its_set() -> None:
    """Read against the union of the sets: a document does not say which set
    a code it names is of, so a code is held to be a value of one of them."""

    unknown = {
        document: sorted(_code_shaped(document) - _codes() - set(_NOT_CODES))
        for document in _CODE_DOCUMENTS
    }
    wrong = {document: words for document, words in unknown.items() if words}
    assert not wrong, f"codes no constant holds, by document: {wrong}"


def test_the_words_left_out_are_not_codes_and_are_each_written() -> None:
    written = set().union(*(_code_shaped(document) for document in _CODE_DOCUMENTS))
    unwritten = sorted(set(_NOT_CODES) - written)
    codes = sorted(set(_NOT_CODES) & _codes())
    assert not unwritten, f"left out, and written in no document: {unwritten}"
    assert not codes, f"left out, and a code: {codes}"


@pytest.mark.parametrize("dotted", sorted(_NAMES))
def test_the_documents_state_the_deployers_name_its_constant_holds(dotted: str) -> None:
    stated = {
        document: _NAMES[dotted].findall((REPO / document).read_text(encoding="utf-8"))
        for document in _NAME_DOCUMENTS
    }
    # The positive control: a shape that matches nothing would pass.
    assert any(stated.values()), f"no document states {dotted}"
    wrong = {document: found for document, found in stated.items() if set(found) - {_constant(dotted)}}
    assert not wrong, f"{dotted} is {_constant(dotted)!r}, and the documents state: {wrong}"
