# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""What `README.md` and the design documents name, held to the tree.

A document names code by backticked path, by the symbols in its tables and by
links, and describes the seam in tables. Each rots quietly: a module is
renamed and the page still names the old one, a link still renders and lands
nowhere, a tier table keeps a row the code dropped. None of that is an error
anywhere else, so this file makes it one. It reads `README.md` and
`docs/design/*.md`, and no other document (#56, ruling 4.3).

What it checks:

  - every backticked path in those documents resolves in the tree, read from
    the root, from the document's own directory, or, for a bare file name,
    as the one tracked file of that name; a path-shaped token that names no
    file here is in `_NOT_IN_THIS_TREE` with its reason, and that list is
    held both ways (rulings 4.3 and 4.6). A bare file name that comes to name
    a second tracked file reads red, and the document then names it by its
    path from the root (ruling 4.6);
  - every module or symbol a table's row names resolves in the package, read
    against the names its modules and classes define; a name that is not the
    package's is in `_NOT_THE_PACKAGES` with its reason, held both ways
    (rulings 4.3 and 4.6);
  - every link into this repository's tree reaches a file, spelled with its
    case, and its anchor a heading there: a relative link, and an absolute
    `github.com/catincloud-labs/crosslink/blob/main/` or `tree/main/` link,
    read as a path in the tree. A link to an issue or a comment is not read,
    and no case fetches anything (ruling 4.5). A link form this file does not
    read is refused rather than skipped;
  - each design document's header, `docs/design/README.md` apart: the three
    bullets first and in order, a `Status` in `_STATUSES`, every path
    `Describes` names present, `Reviewed` opening with a date, and, on a page
    that cites code by line, naming a commit (rulings 4.4 and 8.3). The
    commit is not looked up: a CI checkout is shallow, and whether the page
    was judged at that commit is the reviewer's to read;
  - `docs/design/README.md` states exactly `_STATUSES`, the set's home being
    this file (rulings 7.2 and 8.2);
  - and, both ways (ruling 6.4), the two arm tables in
    `docs/design/reduction-side.md` with the `test_` methods each contract
    class defines, and *Status* in `README.md` and *The seam the path hangs
    off* in `docs/design/write-path.md` with the tiers `tier_of` returns,
    the method each tier's protocol adds, and the formats the package
    exports, each classifying cell read from the code (ruling 7.2).

**What it cannot check is whether the prose is true.** A page whose names
all resolve can still describe them wrongly; `Reviewed` is the record of
someone having read the two side by side.
"""

from __future__ import annotations

import ast
import fnmatch
import importlib
import inspect
import pkgutil
import re
import subprocess
import textwrap
from collections.abc import Iterator
from datetime import date
from functools import cache
from pathlib import Path, PurePosixPath
from types import ModuleType

import crosslink
from crosslink import conformance, protocol

REPO = Path(__file__).resolve().parent.parent
DESIGN = REPO / "docs" / "design"

#: The design documents' `Status` values. This is the set's home (#56,
#: ruling 7.2); `docs/design/README.md`'s statement of it is a copy, held
#: equal below (ruling 8.2).
_STATUSES = frozenset({"living", "frozen", "dead"})
_LABELS = ["Status", "Describes", "Reviewed"]
#: The state a cell of *Status* in `README.md` gives a tier: built by a
#: format the package exports, or declared by the seam with no format
#: serving it. The set's home (ruling 7.2).
_STATES = ("implemented", "declared only")
#: The cell `docs/design/write-path.md`'s seam table gives a format for a
#: tier: whether `tier_of` reaches it (ruling 7.2).
_REACHES = {True: "yes", False: "no"}

#: Backticked tokens shaped like a path that name no file in this tree, each
#: with what it names instead. Held both ways: a token here that resolves, or
#: that no document holds, is a failure, so the list cannot hide a path. A
#: registry, whose home is this file (#56, ruling 4.6,
#: https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7606230219).
_NOT_IN_THIS_TREE = {
    "dex.py": "a module of dagster-dex, another repository",
    "publish.py": "a module of ration, another repository",
    "catincloud-labs/ration": "another repository, by its name",
    "dbt_project.yml": "the header file of a dbt project the format reads",
    "./models": "a model path a dbt project writes, as an example",
    "models/": "a model path a dbt project writes, as an example",
    "models/./staging": "a model path a dbt project writes, as an example",
    "models/staging": "a model path a dbt project writes, as an example",
    "/<sender>": "the path of the comparer's POST, a URL path",
    "producer/1": "the User-Agent the producer sends",
}
#: Names a table's row writes in backticks that are not the package's, each
#: with whose they are. Held both ways, as the list above is (ruling 4.6).
_NOT_THE_PACKAGES = {
    "ValueError": "Python's own exception",
    "None": "Python's own constant",
    "str": "Python's own type",
    "to": "a key of dbt's `relationships` test",
    "field": "a key of dbt's `relationships` test",
}

_FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_HEADING = re.compile(r"^#{1,6} (.+?)\s*$", re.MULTILINE)
_BULLET = re.compile(r"^- \*\*(\w+):\*\*\s*(.*)$")
_SUFFIX = re.compile(r"\.(py|md|toml|yml|yaml|json|lock|txt|sh|cfg|ini)$")
#: A symbol as a table cell writes one: a dotted name, perhaps a method added
#: to a tier (`+ fingerprint()`), perhaps called (`diff(before, after)`).
_SYMBOL = re.compile(r"\+?\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?:\(.*\))?")
#: A citation of code by line: `l.235` or `l.235-497`.
_LINE_CITATION = re.compile(r"(?<![\w.])l\.\d+")
#: What `_target` returns for a relative link that climbs above the root; no
#: tracked path can be spelled so.
_OUT_OF_TREE = "../"
_COMMIT = re.compile(r"`[0-9a-f]{7,40}`")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\b")
#: An inline link, with an optional `<...>` around its target and an optional
#: title. Every `](` outside fenced code has to be read by this pattern.
_LINK = re.compile(r"\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
_TREE_URL = "https://github.com/catincloud-labs/crosslink/"
_INTO_TREE = re.compile(re.escape(_TREE_URL) + r"(?:blob|tree)/main/([^?#]+)(?:\?[^#]*)?$")
_ANY_INTO_TREE = re.compile(r"https?://(?:www\.)?github\.com/catincloud-labs/crosslink/(?:blob|tree)/", re.IGNORECASE)
#: Forms this file does not read, refused so they cannot go unchecked.
_UNREAD = (
    (
        "a link into the tree not written as an inline link",
        re.compile(r"(?<!\]\()(?<!\]\(<)https?://(?:www\.)?github\.com/catincloud-labs/crosslink/(?:blob|tree)/", re.IGNORECASE),
    ),
    ("a reference-style link definition", re.compile(r"^ {0,3}\[[^\]]+\]:\s", re.MULTILINE)),
    ("an HTML link", re.compile(r"<a\s[^>]*href", re.IGNORECASE)),
)


def _documents() -> list[Path]:
    """The documents ruling 4.3 names: `README.md` and `docs/design/*.md`."""

    return [REPO / "README.md", *sorted(DESIGN.glob("*.md"))]


def _design_pages() -> list[Path]:
    """The design documents the header convention binds; the directory's
    `README.md` states the convention and carries no header."""

    return [path for path in sorted(DESIGN.glob("*.md")) if path.name != "README.md"]


def _name(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _prose(path: Path) -> str:
    """A document with its fenced blocks removed: a fence is code or a
    diagram, and a backtick or a bracket in one is not Markdown."""

    return _FENCE.sub("", path.read_text(encoding="utf-8"))


@cache
def _tracked() -> frozenset[str]:
    """Every tracked file and every directory above one, as git spells them,
    so a path is held to its case on every platform."""

    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True
    ).stdout.decode("utf-8")
    files = {name for name in listed.split("\0") if name}
    directories = {parent.as_posix() for name in files for parent in PurePosixPath(name).parents}
    return frozenset(files | directories)


def _in_tree(path: str) -> bool:
    """Is ``path``, relative to the root, a tracked file or a directory
    holding one, or a glob matching one?"""

    path = path.rstrip("/")
    if any(mark in path for mark in "*?["):
        return any(fnmatch.fnmatchcase(name, path) for name in _tracked())
    return path in _tracked()


def _relative(document: Path, token: str) -> str | None:
    """``token`` read from ``document``'s directory, as a path from the root,
    or None where it climbs out of the tree."""

    parts: list[str] = list(document.parent.relative_to(REPO).parts)
    for part in token.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts)


def _resolves_as_path(document: Path, token: str) -> bool:
    """From the root, from the document's directory, or, for a bare file name,
    as the one tracked file of that name."""

    if _in_tree(token):
        return True
    beside = _relative(document, token)
    if beside is not None and _in_tree(beside):
        return True
    if "/" not in token:
        return len([name for name in _tracked() if PurePosixPath(name).name == token]) == 1
    return False


def _path_shaped(token: str) -> bool:
    """A token with no whitespace that holds a `/` or ends in a file suffix."""

    return not re.search(r"\s", token) and ("/" in token or bool(_SUFFIX.search(token)))


def _path_tokens(document: Path) -> list[str]:
    return [token for token in _CODE_SPAN.findall(_prose(document)) if _path_shaped(token)]


def test_there_are_documents_to_check() -> None:
    """The floor. Each case below reads every document in a loop, and a loop
    over no document passes having read nothing."""

    names = [_name(path) for path in _documents()]
    assert "README.md" in names and "docs/design/README.md" in names
    pages = {path.name for path in _design_pages()}
    assert {"reduction-side.md", "write-path.md"} <= pages, f"the design pages read are {sorted(pages)}"


def test_every_backticked_path_resolves() -> None:
    missing = {
        _name(document): sorted(
            {
                token
                for token in _path_tokens(document)
                if token not in _NOT_IN_THIS_TREE and not _resolves_as_path(document, token)
            }
        )
        for document in _documents()
    }
    wrong = {name: tokens for name, tokens in missing.items() if tokens}
    assert not wrong, f"backticked paths not in the tree, by document: {wrong}"


def test_the_paths_left_out_name_no_file_and_are_each_written() -> None:
    """`_NOT_IN_THIS_TREE` both ways: each token is in some document, and
    resolves nowhere, so the list holds exactly what the check cannot read."""

    written = {token for document in _documents() for token in _path_tokens(document)}
    unwritten = sorted(set(_NOT_IN_THIS_TREE) - written)
    resolving = sorted(
        token
        for token in _NOT_IN_THIS_TREE
        if any(_resolves_as_path(document, token) for document in _documents())
    )
    assert not unwritten, f"left out, and written in no document: {unwritten}"
    assert not resolving, f"left out, and resolving in the tree: {resolving}"


# -- the symbols a table's row names -----------------------------------------


@cache
def _modules() -> dict[str, ModuleType]:
    """Every module of the package, imported. `crosslink.conformance` needs
    pytest and `crosslink.serve` needs ration: both are in the suite's extras."""

    names = [info.name for info in pkgutil.iter_modules(crosslink.__path__)]
    assert names, "no module found under crosslink"
    return {name: importlib.import_module(f"crosslink.{name}") for name in names}


#: What `_attribute` returns for a name the package does not define, apart
#: from `None`, which a name the package defines may be bound to.
_UNDEFINED = object()


def _is_the_packages(found: object) -> bool:
    return str(getattr(found, "__module__", "")).startswith("crosslink.")


@cache
def _defined_at_top(module: ModuleType) -> frozenset[str]:
    """The names ``module``'s own source binds at its top level, by `def`,
    `class` or assignment; a name it imports is another module's."""

    bound: set[str] = set()
    for node in ast.parse(inspect.getsource(module)).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            bound |= {name.id for target in targets for name in ast.walk(target) if isinstance(name, ast.Name)}
    return frozenset(bound)


def _members(cls: type) -> dict[str, object]:
    """What a class of the package defines, and what it inherits from the
    package's own classes: their attributes, annotations and dataclass
    fields. Nothing it inherits from `object`, `str` or `Enum` is the
    package's, and a dunder is read only where the package defines it as a
    function, as `__post_init__`."""

    members: dict[str, object] = dict(getattr(cls, "__dataclass_fields__", {}))
    for base in [base for base in cls.__mro__ if _is_the_packages(base)]:
        for name, found in vars(base).items():
            if not name.startswith("__") or inspect.isfunction(found):
                members.setdefault(name, found)
        for name in vars(base).get("__annotations__", {}):
            members.setdefault(name, cls)
    return members


@cache
def _package_names() -> dict[str, object]:
    """Each name the package defines, with what it is: its modules, each name
    a module's own source binds at its top level, and each member of a class
    the package defines (#56, ruling 4.6). A row may write a member bare, as
    `is_composite` beside `DeclaredKey.columns`."""

    names: dict[str, object] = {"crosslink": crosslink, **_modules()}
    for module in _modules().values():
        for name in _defined_at_top(module):
            names.setdefault(name, getattr(module, name))
    for found in list(names.values()):
        if inspect.isclass(found) and _is_the_packages(found):
            for member, value in _members(found).items():
                names.setdefault(member, value)
    return names


def _attribute(found: object, attribute: str) -> object:
    """``attribute`` of ``found`` where the package defines it, else
    `_UNDEFINED`."""

    if isinstance(found, ModuleType):
        return getattr(found, attribute) if attribute in _defined_at_top(found) else _UNDEFINED
    if inspect.isclass(found) and _is_the_packages(found):
        return _members(found).get(attribute, _UNDEFINED)
    return _UNDEFINED


def _resolves_as_symbol(dotted: str) -> bool:
    """The first segment a name the package defines, each segment after it a
    member the package defines on what the one before it names."""

    head, *rest = dotted.split(".")
    found = _package_names().get(head, _UNDEFINED)
    for attribute in rest:
        found = _attribute(found, attribute) if found is not _UNDEFINED else _UNDEFINED
    return found is not _UNDEFINED


def _table_lines(document: Path) -> Iterator[str]:
    """Each line of a table in ``document``, its header row included and its
    separator row left out."""

    for line in _prose(document).splitlines():
        if line.startswith("|") and not re.fullmatch(r"[|\s:-]+", line):
            yield line


def _symbol_of(span: str) -> str | None:
    """The dotted name a code span writes, or None for a span that is a path
    or is not shaped like a name."""

    matched = _SYMBOL.fullmatch(span)
    return matched.group(1) if matched and not _path_shaped(span) else None


def _table_symbols(document: Path) -> list[str]:
    spans = [span for line in _table_lines(document) for span in _CODE_SPAN.findall(line)]
    return [symbol for symbol in map(_symbol_of, spans) if symbol]


def test_every_symbol_a_table_names_resolves() -> None:
    missing = {
        _name(document): sorted(
            {
                symbol
                for symbol in _table_symbols(document)
                if symbol not in _NOT_THE_PACKAGES and not _resolves_as_symbol(symbol)
            }
        )
        for document in _documents()
    }
    wrong = {name: symbols for name, symbols in missing.items() if symbols}
    assert not wrong, f"names in a table the package does not define, by document: {wrong}"


def test_the_names_left_out_are_not_the_packages_and_are_each_written() -> None:
    written = {symbol for document in _documents() for symbol in _table_symbols(document)}
    unwritten = sorted(set(_NOT_THE_PACKAGES) - written)
    resolving = sorted(name for name in _NOT_THE_PACKAGES if _resolves_as_symbol(name))
    assert not unwritten, f"left out, and written in no table: {unwritten}"
    assert not resolving, f"left out, and defined by the package: {resolving}"


# -- links into the tree ------------------------------------------------------


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation other than `-`
    and `_` dropped, spaces to hyphens."""

    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    """Every heading anchor in a Markdown file, fenced code left out, with
    GitHub's `-1`, `-2` for a repeated heading."""

    seen: dict[str, int] = {}
    anchors: set[str] = set()
    for heading in _HEADING.findall(_prose(path)):
        slug = _slug(heading)
        count = seen.get(slug, 0)
        anchors.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return anchors


def _target(document: Path, link: str) -> str | None:
    """Where ``link`` lands, as a path from the root; `""` for a link this
    file does not read (another site, an issue, a comment); None for a link
    into the tree at a ref other than `main`; and `_OUT_OF_TREE` for a
    relative link that climbs above the root."""

    target = link.partition("#")[0]
    into_tree = _INTO_TREE.match(target)
    if into_tree:
        return into_tree.group(1)
    if _ANY_INTO_TREE.match(target):
        return None
    if re.match(r"[a-z][a-z0-9+.-]*:", link, re.IGNORECASE):
        return ""
    if not target:
        return _name(document)
    relative = _relative(document, target)
    if relative is None:
        return _OUT_OF_TREE
    return relative or "."


def _broken_links(document: Path, text: str) -> list[str]:
    """Every link in ``text``, read as written in ``document``, that lands
    nowhere, and every link form this file cannot read."""

    text = _FENCE.sub("", text)
    links = _LINK.findall(text)
    # A code span renders no link, so an address written in one is not a link.
    spans_out = _CODE_SPAN.sub("", text)
    broken = [label for label, pattern in _UNREAD if pattern.search(spans_out)]
    if text.count("](") != len(links):
        broken.append("an inline link in a form this file cannot read")
    for link in links:
        target = _target(document, link)
        anchor = link.partition("#")[2]
        if target == "":
            continue
        if target is None:
            broken.append(f"{link} (a link into the tree at a ref other than main)")
        elif target == _OUT_OF_TREE:
            broken.append(f"{link} (a relative link that climbs above the root)")
        elif not _in_tree(target):
            broken.append(f"{link} (no such file)")
        elif anchor and target.endswith(".md") and anchor not in _anchors(REPO / target):
            broken.append(f"{link} (no such heading)")
    return broken


def test_every_link_into_the_tree_reaches_its_target() -> None:
    broken = {
        _name(document): _broken_links(document, document.read_text(encoding="utf-8"))
        for document in _documents()
    }
    wrong = {name: links for name, links in broken.items() if links}
    assert not wrong, f"links that land nowhere, or that this file cannot read, by document: {wrong}"


# -- the design documents' header ---------------------------------------------


def _header(text: str) -> list[tuple[str, str]]:
    """The bullets between the title and the first blank line, continuations
    joined. Anything else there is returned too, so a header that does not
    come first reads as a wrong label rather than as no header."""

    lines = text.splitlines()
    assert lines and lines[0].startswith("# "), "the first line must be the title"
    body = lines[1:]
    while body and not body[0].strip():
        body = body[1:]
    bullets: list[tuple[str, str]] = []
    for line in body:
        if not line.strip():
            break
        match = _BULLET.match(line)
        if match:
            bullets.append((match.group(1), match.group(2)))
        elif line.startswith("  ") and bullets:
            label, value = bullets[-1]
            bullets[-1] = (label, f"{value} {line.strip()}")
        else:
            bullets.append(("<not a header bullet>", line))
    return bullets


def _opens_with_a_date(text: str) -> bool:
    """Whether ``text`` opens with a calendar date, `YYYY-MM-DD`, that is one."""

    if not _DATE.match(text):
        return False
    try:
        date.fromisoformat(text[:10])
    except ValueError:
        return False
    return True


def _header_faults(document: Path, text: str) -> list[str]:
    """What is wrong with ``text``'s header, read as ``document``."""

    bullets = _header(text)
    labels = [label for label, _ in bullets]
    if labels != _LABELS:
        return [f"the header is {labels}, not {_LABELS} first after the title"]
    values = dict(bullets)
    faults = []
    status = (values["Status"].split() or [""])[0]
    if status not in _STATUSES:
        faults.append(f"Status {status!r} is not one of {sorted(_STATUSES)}")
    # A name, such as `render_request`, may sit beside the paths
    # (`docs/design/README.md`); only a path-shaped token is a path.
    described = [token for token in _CODE_SPAN.findall(values["Describes"]) if _path_shaped(token)]
    absent = [path for path in described if not _in_tree(path)]
    if not described or absent:
        faults.append(f"Describes names paths not in the tree: {absent or 'none at all'}")
    if not _opens_with_a_date(values["Reviewed"]):
        faults.append("Reviewed does not open with a date")
    if _LINE_CITATION.search(_FENCE.sub("", text)) and not _COMMIT.search(values["Reviewed"]):
        faults.append("the page cites code by line, and Reviewed names no commit")
    return faults


def test_each_design_header_holds_the_convention() -> None:
    faults = {
        _name(document): _header_faults(document, document.read_text(encoding="utf-8"))
        for document in _design_pages()
    }
    wrong = {name: found for name, found in faults.items() if found}
    assert not wrong, f"design headers off the convention, by document: {wrong}"


def test_the_design_readme_states_the_statuses_the_header_check_takes() -> None:
    text = (DESIGN / "README.md").read_text(encoding="utf-8")
    statement = re.findall(r"^- \*\*Status\*\* is (.*?), as the first word", text, re.MULTILINE)
    assert len(statement) == 1, "docs/design/README.md: expected one statement of the Status set"
    stated = set(_CODE_SPAN.findall(statement[0]))
    assert stated == _STATUSES, f"docs/design/README.md states {sorted(stated)}; the check takes {sorted(_STATUSES)}"


# -- the tables held to the code, both ways -----------------------------------


def _section(document: Path, heading: str) -> list[str]:
    """The lines under ``heading``, up to the next heading of any level,
    fenced code left out. A heading that is not there fails, so a renamed
    section cannot leave its table unread."""

    lines = _prose(document).splitlines()
    starts = [i for i, line in enumerate(lines) if re.fullmatch(r"#{1,6} " + re.escape(heading) + r"\s*", line)]
    assert len(starts) == 1, f"{_name(document)}: expected one heading {heading!r}, found {len(starts)}"
    section: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if _HEADING.match(line):
            break
        section.append(line)
    return section


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _tables(document: Path, heading: str) -> list[list[list[str]]]:
    """Each table under ``heading``, as rows of cells, its header first and
    its separator dropped. A table with no rows fails: every comparison below
    would pass vacuously on one."""

    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in [*_section(document, heading), ""]:
        if line.startswith("|"):
            current.append(_cells(line))
        elif current:
            tables.append([current[0], *current[2:]])
            current = []
    assert tables and all(len(table) > 1 for table in tables), f"{_name(document)}, {heading!r}: no table with rows"
    return tables


def _both_ways(listed: list[str], held: set[str]) -> list[str]:
    repeated = sorted({name for name in listed if listed.count(name) > 1})
    return (
        [f"no row for {name}" for name in sorted(held - set(listed))]
        + [f"a row naming {name}, which is not in the code" for name in sorted(set(listed) - held)]
        + [f"more than one row naming {name}" for name in repeated]
    )


def test_each_arm_table_names_exactly_its_contracts_test_methods() -> None:
    """The two arm tables under *The seam, and the contract that checks it*:
    each names its contract class in its header, the tables together name
    the `*Contract` classes `crosslink.conformance` exports, and a table's
    rows name exactly the `test_` methods its class defines itself."""

    tables = _tables(DESIGN / "reduction-side.md", "The seam, and the contract that checks it")
    contracts = {name for name in conformance.__all__ if name.endswith("Contract")}
    named = [_CODE_SPAN.findall(table[0][0])[0] for table in tables]
    wrong = _both_ways(named, contracts)
    for name, table in zip(named, tables):
        cls = getattr(conformance, name, None)
        held = {member for member in vars(cls) if member.startswith("test_")} if cls else set()
        listed = [span for row in table[1:] for span in _CODE_SPAN.findall(row[0])]
        wrong += [f"{name}: {fault}" for fault in _both_ways(listed, held)]
    assert not wrong, f"reduction-side.md, the arm tables: {wrong}"


@cache
def _tier_of_protocols() -> dict[int, type]:
    """Each protocol `tier_of` tests, by the tier its branch returns, read
    from the function's source: `if isinstance(project, X): return N`."""

    tree = ast.parse(textwrap.dedent(inspect.getsource(protocol.tier_of)))
    tested: dict[int, type] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Call):
            returned = node.body[0]
            assert isinstance(returned, ast.Return) and isinstance(returned.value, ast.Constant)
            tested[returned.value.value] = getattr(protocol, ast.unparse(node.test.args[1]))
    assert tested, "no `isinstance` branch read out of `tier_of`; the reader no longer matches its shape"
    return tested


def _adds(tier: int) -> str:
    """The one method the tier's protocol adds to the tier above it."""

    proto = _tier_of_protocols()[tier]
    own = [name for name, found in vars(proto).items() if callable(found) and not name.startswith("_")]
    assert len(own) == 1, f"tier {tier}'s protocol adds {own}, not one method"
    return own[0]


@cache
def _formats() -> dict[str, int]:
    """Each format `crosslink` exports, a class carrying a `format` name, with
    the tier `tier_of` gives it. Read without running its constructor:
    `tier_of` asks only what the class has."""

    formats = {}
    for name in crosslink.__all__:
        found = getattr(crosslink, name)
        if inspect.isclass(found) and isinstance(getattr(found, "format", None), str):
            formats[name] = protocol.tier_of(object.__new__(found))
    assert formats, "crosslink exports no format"
    return formats


def _tier_row_faults(row: dict[str, str]) -> tuple[int | None, list[str]]:
    """A tier table's row: its tier, and whether its contract cell names the
    method that tier's protocol adds."""

    tier = int(row["tier"]) if row["tier"].isdigit() else None
    if tier not in _tier_of_protocols():
        return None, [f"a row for tier {row['tier']!r}, which `tier_of` does not return"]
    spans = _CODE_SPAN.findall(row["contract"])
    named = _symbol_of(spans[0]) if spans else None
    if named != _adds(tier):
        return tier, [f"tier {tier} names {named!r}; its protocol adds {_adds(tier)!r}"]
    return tier, []


def _tier_table(document: Path, heading: str) -> list[dict[str, str]]:
    (table,) = _tables(document, heading)
    return [dict(zip(table[0], row)) for row in table[1:]]


def test_the_readme_status_table_holds_each_tier_and_its_state() -> None:
    """*Status* in `README.md`: one row per tier `tier_of` returns, each naming
    the method its protocol adds, and a state of `implemented` where a format
    the package exports reaches the tier, `declared only` where none does."""

    wrong: list[str] = []
    tiers: list[int] = []
    for row in _tier_table(REPO / "README.md", "Status"):
        tier, faults = _tier_row_faults(row)
        wrong += faults
        state = row["state"].partition(" - ")[0].replace("*", "").strip()
        if tier is not None:
            tiers.append(tier)
            served = any(reached >= tier for reached in _formats().values())
            expected = _STATES[0] if served else _STATES[1]
            if state != expected:
                wrong.append(f"tier {tier} reads {state!r}; the code says {expected!r}")
    wrong += _both_ways([str(tier) for tier in tiers], {str(tier) for tier in _tier_of_protocols()})
    assert not wrong, f"README.md, *Status*: {wrong}"


def test_the_seam_table_holds_each_tier_and_what_each_format_reaches() -> None:
    """*The seam the path hangs off* in `docs/design/write-path.md`: one
    column per format the package exports, one row per tier, and in each cell
    `yes` where `tier_of` gives the format that tier or a higher one."""

    rows = _tier_table(DESIGN / "write-path.md", "The seam the path hangs off")
    columns = [name for name in rows[0] if name not in ("tier", "contract")]
    named = [(_CODE_SPAN.findall(name) or [name])[0] for name in columns]
    wrong = _both_ways(named, set(_formats()))
    tiers: list[int] = []
    for row in rows:
        tier, faults = _tier_row_faults(row)
        wrong += faults
        if tier is None:
            continue
        tiers.append(tier)
        for column, name in zip(columns, named):
            expected = _REACHES[_formats().get(name, 0) >= tier]
            if row[column] != expected:
                wrong.append(f"tier {tier}, {name}: {row[column]!r}; the code says {expected!r}")
    wrong += _both_ways([str(tier) for tier in tiers], {str(tier) for tier in _tier_of_protocols()})
    assert not wrong, f"write-path.md, *The seam the path hangs off*: {wrong}"
