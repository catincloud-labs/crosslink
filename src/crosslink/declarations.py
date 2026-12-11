# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""Reading hand-written declarations into the neutral model.

The declaration files this parses are written in a schema-test vocabulary
(``unique``, ``not_null``, ``relationships``) because that is the vocabulary
such files are already written in, and a second one for the same statements
would be churn. The vocabulary is an *input format*, not the model: everything below
lands in :mod:`.model` types, and swapping the input format later touches only
this module.

**Nothing here raises on bad input.** A declaration file that cannot be read,
or that says something contradictory, produces a note and is skipped. The
alternative - refusing to describe a project because one file among many is
malformed - turns an authoring typo into an outage on a read path.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

import yaml

from .model import (
    DeclaredJoin,
    DeclaredKey,
    SOURCE_COMBINATION,
    SOURCE_RELATIONSHIPS,
    SOURCE_UNIQUE,
    ExternalSource,
    Metric,
    SemanticModel,
    definition_hash,
    source_identity,
    source_sort_key,
)

__all__ = ["parse_declarations", "parse_semantics", "parse_source_declarations"]

# Two-argument ref('package', 'model') names the model second - the same
# reading dbt.py's SQL extraction applies, so one reduction cannot resolve an
# expression its other half calls unresolvable. A ref() with a version is
# read by neither half: this wants a `)` after the model's name.
_REF = re.compile(
    r"ref\(\s*['\"]([^'\"]+)['\"](?:\s*,\s*['\"]([^'\"]+)['\"])?\s*\)"
)
#: ``ref('dim_date', v=2)``, ``version=`` too, and after a package's name as
#: well as a model's: a model version. Recognised to name it in a note, and
#: never read. See :func:`_relationship_target`.
_REF_VERSION = re.compile(r"ref\((?:\s*['\"][^'\"]+['\"]\s*,){1,2}\s*(?:v|version)\s*=")
#: ``source('erp', 'calendar')``: recognised to name it in a note, and never
#: read as a join's target. See :func:`_relationship_target`.
_SOURCE = re.compile(r"source\(\s*['\"][^'\"]+['\"]\s*,\s*['\"][^'\"]+['\"]\s*\)")


def _referenced_model(text: object) -> str | None:
    """``ref('dim_date')`` -> ``dim_date``; a bare name passes through.

    Returns ``None`` for anything else, so a caller can note it rather than
    fabricating a target that would later look like a declared join.

    Read for a semantic model's ``model:``. A relationship's ``to:`` is read
    by :func:`_relationship_target`, which does not take a bare name.
    """

    if not isinstance(text, str) or not text.strip():
        return None
    match = _REF.search(text)
    if match:
        return match.group(2) or match.group(1)
    # A bare model name is accepted; anything with punctuation is not, because
    # a half-parsed expression is worse here than an honest refusal.
    bare = text.strip()
    return bare if bare.replace("_", "").isalnum() else None


def _relationship_target(text: object) -> str | None:
    """A ``relationships`` test's ``to:``: ``ref('dim_date')`` and
    ``ref('my_package', 'dim_date')`` -> ``dim_date``. Anything else is
    ``None``, and the caller notes it (#48, decision 3).

    - **A package names a namespace, not a target** (E4): the model is the
      second name, as dbt means it.
    - **A bare name is not a target** (D2). dbt keeps a bare ``to:`` as the
      string and draws no edge to it, so ``to: dim_date`` reads as no join. A
      semantic model's bare ``model:`` is still read, by
      :func:`_referenced_model`.
    - **A model version is not read** (E2): ``ref('dim_date', v=2)``, with or
      without a package's name before the model's, reads as no join. By dbt's
      defaults that version is defined in ``dim_date_v2.sql``, which the dbt
      format names the model ``dim_date_v2``, so a join to ``dim_date`` would
      name another model or none. The SQL half reads the same form as no
      dependency (#48, ruling 3.1).
    - **A source is not a target, a departure from dagster-dex** (D3).
      dagster-dex reads ``to: source('erp', 'calendar')`` as a join to
      ``erp.calendar``, to match another package's reader, a reason that is
      not precedent here (#48, ruling 1.1). A join to a source is dbt's
      meaning, but ``absent_join_sides`` in :mod:`.model` counts a join side
      the project does not define as absent, and the findings layer reports
      such a join as dangling. So this reads no join from it, and the note
      names the form; reading it waits for a ruling on how the findings layer
      treats a source side. ``tests/test_project.py`` holds it.

    The two unread forms are named in their notes by
    :func:`_unread_target_form`.
    """

    if not isinstance(text, str):
        return None
    match = _REF.search(text)
    return (match.group(2) or match.group(1)) if match else None


def _unread_target_form(text: object) -> str | None:
    """Which unread form a relationship's ``to:`` is written in, as the words
    a note names it by, or ``None`` when it is neither.

    Two forms are named: a model version (E2) and a source (D3). Recognising
    a form here is not reading it: :func:`_relationship_target` reads no join
    from either.
    """

    if not isinstance(text, str):
        return None
    if _REF_VERSION.search(text):
        return "a model version, `ref()` with `v=` or `version=`, which this package does not read"
    if _SOURCE.search(text):
        return "a source, `source()`, which this package does not read as a join's target"
    return None


def _test_names(tests: Any, where: str, notes: list[str]) -> list[tuple[str, Any]]:
    """Normalize a dbt-style test list to ``(name, payload)`` pairs.

    Entries are a bare string (``unique``), a single-key mapping
    (``{relationships: {...}}``), or a mapping that names its test under
    ``test_name:``, whose payload is the whole mapping (#48, decision 3, C3
    and C4). dbt documents both mapping spellings.

    **A mapping of more than one key with no string ``test_name:`` is
    skipped, and noted** (D6), such as a test with its ``config:`` beside its
    name rather than inside it: dbt refuses the project over one. Anything
    else is skipped rather than guessed.
    """

    pairs: list[tuple[str, Any]] = []
    if not isinstance(tests, list):
        return pairs
    for entry in tests:
        if isinstance(entry, str):
            pairs.append((entry, None))
        elif isinstance(entry, dict) and isinstance(entry.get("test_name"), str):
            pairs.append((entry["test_name"], entry))
        elif isinstance(entry, dict) and len(entry) == 1:
            (name, payload), = entry.items()
            pairs.append((str(name), payload))
        elif isinstance(entry, dict) and entry:
            listed = ", ".join(sorted(str(key) for key in entry))
            notes.append(
                f"{where} lists a test as a mapping of several keys ({listed}) "
                "with no string `test_name`, which dbt refuses; skipped"
            )
    return pairs


def _test_arguments(payload: Any) -> dict[str, Any]:
    """A test's inputs, read beside its name and under ``arguments:`` (#48,
    decision 3, C1 and C2).

    ``arguments:`` is the form dbt asks for. Where both places name an input,
    the one under ``arguments:`` is read. An ``arguments:`` that is not a
    mapping is ignored, and a payload that is not a mapping has no inputs.
    """

    if not isinstance(payload, dict):
        return {}
    arguments = payload.get("arguments")
    return {**payload, **arguments} if isinstance(arguments, dict) else payload


#: The two keys an entry's tests are read under: ``data_tests`` is dbt's
#: current spelling, and ``tests`` its older one (#48, decision 3, A1 and A2).
_TEST_KEYS = ("tests", "data_tests")


def _entry_tests(entry: dict[str, Any], where: str, notes: list[str]) -> list[tuple[str, Any]]:
    """An entry's tests, read under ``tests:`` and ``data_tests:`` both.

    **An entry declaring both keys has both lists read, ``tests`` first, and
    is noted** (A3): dbt refuses such an entry, and refusing it here instead
    would break the rule at the head of this module.
    """

    if all(key in entry for key in _TEST_KEYS):
        notes.append(
            f"{where} declares both `tests` and `data_tests`; both are read "
            "here, but dbt refuses an entry that declares both, so keep one key"
        )
    return [pair for key in _TEST_KEYS for pair in _test_names(entry.get(key), where, notes)]


def parse_declarations(
    sources: dict[str, str],
) -> tuple[list[DeclaredKey], list[DeclaredJoin], list[str]]:
    """Parse declaration YAML into keys, joins, and notes.

    ``sources`` is ``{name: file text}``. Returns the three in a fixed order so
    the caller never has to remember which came first.

    A file in dbt's newer semantic-layer spelling gets one note naming it as
    a form not read yet, as :func:`parse_semantics` gives a semantic file
    (#48, decision 3, E3): that spelling nests a model's semantics in the
    entry that declares its columns and tests, which is read here. Its keys
    and joins are read as before.
    """

    keys: list[DeclaredKey] = []
    joins: list[DeclaredJoin] = []
    notes: list[str] = []

    for origin in sorted(sources):
        try:
            document = yaml.safe_load(sources[origin])
        except yaml.YAMLError as exc:
            notes.append(f"declaration {origin!r} is not readable YAML ({exc.__class__.__name__}); skipped")
            continue
        if not isinstance(document, dict):
            continue
        notes.extend(_newer_spelling_note("declaration", origin, document))

        for entry in document.get("models") or []:
            if not isinstance(entry, dict):
                continue
            model = entry.get("name")
            if not isinstance(model, str) or not model:
                notes.append(f"declaration {origin!r} has a model with no name; skipped")
                continue

            # A model-level combination and a column-level `unique` are two
            # tests dbt runs, so both are read, with no note: there is no
            # conflict to disclose (#48, decision 3, E1). A model declaring
            # two different combinations keeps both (D4); `_once` reads one
            # written identically twice as one key.
            keys.extend(_composite_keys(model, entry, notes))
            keys.extend(_single_column_keys(model, entry, joins, notes))

    return _once(keys), joins, notes


def _once(keys: list[DeclaredKey]) -> list[DeclaredKey]:
    """``keys`` with each key written identically more than once read once,
    the first kept, in order.

    **One claim, however often it is written:** twice in one list, under
    both spellings, or in a second entry or file declaring the model. A
    column's ``unique`` (#48, decision 3, D5 and D7) and a composite written
    identically (#48, ruling 3.2) are each read once. Two keys are one claim
    only when they are equal as :class:`~.model.DeclaredKey` compares them:
    the same model, the same columns in the same order and case, and the
    same source, so a composite is never one claim with a column's
    ``unique`` (#48, ruling 3.3).

    **Where that departs from dagster-dex** (#48, ruling 3.3, under ruling
    1.2): dagster-dex v1.5.0 compares a composite's columns without order or
    case, to match another package's reader, a reason that is not precedent
    here (#48, ruling 1.1), and does not compare a key's source. So
    ``[a, b]`` then ``[b, a]``, ``[a, b]`` then ``[A, b]``, and a one-column
    composite ``[a]`` beside a column's ``unique`` on ``a``, each read as one
    key there and as two here. ``DeclaredKey`` keeps a composite's columns
    in the order they were written, as the author's statement of the key.
    ``tests/test_project.py`` holds each difference.
    """

    return list(dict.fromkeys(keys))


#: The test that declares a model-level composite grain.
_COMPOSITE_TEST = "unique_combination_of_columns"
#: The names it is read under: bare, and under the one package prefix read.
_COMPOSITE_NAMES = (_COMPOSITE_TEST, f"dbt_utils.{_COMPOSITE_TEST}")


def _composite_keys(model: str, entry: dict[str, Any], notes: list[str]) -> list[DeclaredKey]:
    """Each model-level ``unique_combination_of_columns`` that is sane.

    **Every one is read, in order** (#48, decision 3, D4): dbt runs every one.

    **The test is read bare or as ``dbt_utils.unique_combination_of_columns``,
    and under no other prefix, a departure from dagster-dex** (B1). The
    prefixed name is the spelling dbt-utils documents for its own test.
    dagster-dex reads the name under any package prefix, to match another
    package's reader, a reason that is not precedent here (#48, ruling 1.1).
    Under dbt, another package's test of that name is another test, so it
    reads as no key, like any test this does not read.
    ``tests/test_project.py`` holds both arms.

    **The columns are read beside the test's name or under ``arguments:``**
    (:func:`_test_arguments`, C1), and a test named by ``test_name:`` is read
    too (:func:`_test_names`). An entry with no columns in either place is
    noted as declaring none.

    **A list holding something other than a column name reads as no key, and
    is noted** (D1): reading its names alone would claim a key on fewer
    columns than the test checks.
    """

    found: list[DeclaredKey] = []
    for name, payload in _entry_tests(entry, repr(model), notes):
        if name not in _COMPOSITE_NAMES:
            continue
        columns = _test_arguments(payload).get("combination_of_columns")
        if not isinstance(columns, list) or not columns:
            notes.append(f"{model!r} declares a composite grain with no columns; ignored")
            continue
        named = tuple(str(c) for c in columns if isinstance(c, str) and c)
        if not named:
            notes.append(f"{model!r} declares a composite grain with no usable columns; ignored")
            continue
        if not all(isinstance(c, str) for c in columns):
            notes.append(
                f"{model!r} declares a composite grain listing something other "
                "than a column name; ignored"
            )
            continue
        found.append(DeclaredKey(model=model, columns=named, source=SOURCE_COMBINATION))
    return found


def _single_column_keys(
    model: str, entry: dict[str, Any], joins: list[DeclaredJoin], notes: list[str]
) -> list[DeclaredKey]:
    """Column-level ``unique`` keys, collecting ``relationships`` joins en route.

    Joins are appended rather than returned because they are found here but do
    not belong to the key result; threading them back through a second return
    value would make both callers unpack something they do not use. A
    relationship's ``to`` and ``field`` are read beside the test's name or
    under ``arguments:`` (:func:`_test_arguments`, C2).
    """

    found: list[DeclaredKey] = []
    for column_entry in entry.get("columns") or []:
        if not isinstance(column_entry, dict):
            continue
        column = column_entry.get("name")
        if not isinstance(column, str) or not column:
            continue
        for name, payload in _entry_tests(column_entry, f"{model}.{column}", notes):
            if name == "unique":
                found.append(DeclaredKey(model=model, columns=(column,), source=SOURCE_UNIQUE))
            elif name == "relationships" and isinstance(payload, dict):
                join = _relationship_join(model, column, _test_arguments(payload), notes)
                if join is not None:
                    joins.append(join)
    return found


def _relationship_join(
    model: str, column: str, inputs: dict[str, Any], notes: list[str]
) -> DeclaredJoin | None:
    """The join a ``relationships`` test on ``model.column`` declares, read
    from its inputs, or ``None`` with a note.

    A ``to:`` in an unread form is noted by its form
    (:func:`_unread_target_form`). Any other target this does not read, or a
    missing ``field``, is noted as naming no resolvable model and column.
    """

    to = inputs.get("to")
    target = _relationship_target(to)
    form = _unread_target_form(to) if target is None else None
    if form is not None:
        notes.append(f"{model}.{column} declares a relationship to {form}; ignored")
        return None
    field = inputs.get("field")
    if target is None or not isinstance(field, str) or not field:
        notes.append(
            f"{model}.{column} declares a relationship that names no "
            "resolvable model and column; ignored"
        )
        return None
    return DeclaredJoin(
        from_model=model,
        from_columns=(column,),
        to_model=target,
        to_columns=(field,),
        source=SOURCE_RELATIONSHIPS,
    )


def parse_source_declarations(
    sources: dict[str, str],
) -> tuple[list[ExternalSource], list[str]]:
    """Parse source-declaration YAML into external sources, and notes.

    ``sources`` is ``{reading model: file text}``: the key names the model that
    reads the declared tables. Keying by the reader is what lets one input carry
    both halves a consumer needs - which tables the project depends on, and
    which model each one lands in - without a second mapping that could
    disagree with the first.

    **Two models declaring the same table converge on one source with two
    readers.** Emitting it twice would be the more literal reading of the input
    and the wrong one: a downstream consumer treats each entry as a distinct
    contract with the warehouse, so a duplicate is reported as two findings
    about a single table.

    Columns are unioned across declarations of the same table, in first-seen
    order. A declaration that lists a subset of columns is making a narrower
    statement, not contradicting a wider one.
    """

    found: dict[tuple[str, str | None, str], ExternalSource] = {}
    notes: list[str] = []

    for origin in sorted(sources):
        try:
            document = yaml.safe_load(sources[origin])
        except yaml.YAMLError as exc:
            notes.append(
                f"source declaration {origin!r} is not readable YAML "
                f"({exc.__class__.__name__}); skipped"
            )
            continue
        if not isinstance(document, dict):
            continue

        declared_here = 0
        for entry in document.get("sources") or []:
            if not isinstance(entry, dict):
                continue
            system = entry.get("name")
            if not isinstance(system, str) or not system:
                notes.append(
                    f"source declaration {origin!r} has a source with no name; skipped"
                )
                continue
            schema = entry.get("schema")
            schema_name = schema if isinstance(schema, str) and schema else None
            declared_here += _declare_tables(
                found, entry.get("tables") or [], origin, system, schema_name, notes
            )

        # A file that parsed but declared nothing is the failure mode worth
        # naming: it reads as "this model has no external reads", which is a
        # claim, and it is indistinguishable from having no file at all.
        if declared_here == 0:
            notes.append(
                f"source declaration {origin!r} declares no source tables; "
                "expected sources[].tables[].name"
            )

    # Sorted by the shared canonical order, not by the raw identity triple:
    # the triple holds a str | None schema, and sorting it directly is a
    # TypeError the moment one system carries both a schema'd and an
    # unschema'd table - which is valid input, and this function never raises.
    return sorted(found.values(), key=source_sort_key), notes


def _declare_tables(
    found: dict[tuple[str, str | None, str], ExternalSource],
    tables: list[Any],
    origin: str,
    system: str,
    schema_name: str | None,
    notes: list[str],
) -> int:
    """Converge one source entry's tables into ``found``; how many it declared.

    A table already in ``found`` gains this declaration's new columns, in
    first-seen order, and ``origin`` as one more reader.
    """

    declared = 0
    for table_entry in tables:
        if not isinstance(table_entry, dict):
            continue
        table = table_entry.get("name")
        if not isinstance(table, str) or not table:
            notes.append(
                f"source {system!r} in {origin!r} declares a table with "
                "no name; skipped"
            )
            continue
        declared += 1
        candidate = ExternalSource(
            system=system,
            table=table,
            schema_name=schema_name,
            columns=_named(table_entry.get("columns")),
            read_by=(origin,),
        )
        found_key = source_identity(candidate)
        existing = found.get(found_key)
        if existing is None:
            found[found_key] = candidate
            continue
        merged = list(existing.columns)
        merged.extend(c for c in candidate.columns if c not in existing.columns)
        found[found_key] = replace(
            existing,
            columns=tuple(merged),
            read_by=existing.read_by + (origin,),
        )
    return declared


def parse_semantics(
    sources: dict[str, str],
) -> tuple[list[SemanticModel], list[Metric], list[str]]:
    """Parse semantic YAML into semantic models, metrics, and notes.

    Same identity discipline as the source parser, decided at the producer
    rather than left to surface at diff time: a name declared twice
    with identical content is one statement; declared twice with different
    content, the first declaration wins and the loss is a note. The delta
    layer refuses a snapshot carrying the conflict - correctly, but far from
    the cause - so a snapshot this parser emits never carries one.

    dbt's older semantic-layer spelling is read: a top-level
    ``semantic_models:``, and a metric's measure under its ``type_params:``.
    A file in dbt's newer spelling gets one note naming it as a form not read
    yet (#48, decision 3, E3); what it reads otherwise does not change.
    :func:`parse_declarations` gives a declaration file the same note.
    """

    models: dict[str, SemanticModel] = {}
    metrics: dict[str, Metric] = {}
    notes: list[str] = []

    for origin in sorted(sources):
        text = sources[origin]
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            notes.append(f"semantic file {origin!r} is not readable YAML ({exc.__class__.__name__}); skipped")
            continue
        if not isinstance(document, dict):
            continue
        notes.extend(_newer_spelling_note("semantic file", origin, document))

        _read_semantic_models(document.get("semantic_models") or [], models, notes)
        _read_metrics(document.get("metrics") or [], metrics, notes)

    return list(models.values()), list(metrics.values()), notes


def _named_entries(entries: list[Any]) -> list[tuple[str, dict[str, Any]]]:
    """Each mapping in ``entries`` that carries a non-empty string ``name``, with it."""

    return [
        (entry["name"], entry)
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]
    ]


def _converge[T](held: dict[str, T], name: str, candidate: T, noun: str, notes: list[str]) -> None:
    """Hold ``candidate`` under ``name`` unless a declaration already holds it.

    An identical restatement is one statement. A different one loses to the
    first declaration, and the loss is a note.
    """

    existing = held.get(name)
    if existing is None:
        held[name] = candidate
    elif existing != candidate:
        notes.append(
            f"{noun} {name!r} is declared again with different "
            "content; the first declaration wins"
        )


def _read_semantic_models(
    entries: list[Any], models: dict[str, SemanticModel], notes: list[str]
) -> None:
    """Converge one document's ``semantic_models`` into ``models``."""

    for name, entry in _named_entries(entries):
        candidate = SemanticModel(
            name=name,
            model=_referenced_model(entry.get("model")) or "",
            dimensions=_named(entry.get("dimensions")),
            measures=_named(entry.get("measures")),
            definition_sha=definition_hash(yaml.safe_dump(entry, sort_keys=True)),
        )
        _converge(models, name, candidate, "semantic model", notes)


def _read_metrics(entries: list[Any], metrics: dict[str, Metric], notes: list[str]) -> None:
    """Converge one document's ``metrics`` into ``metrics``."""

    for name, entry in _named_entries(entries):
        params = entry.get("type_params")
        measure = params.get("measure") if isinstance(params, dict) else None
        candidate = Metric(
            name=name,
            measure=measure if isinstance(measure, str) else None,
            kind=str(entry.get("type") or "simple"),
            definition_sha=definition_hash(yaml.safe_dump(entry, sort_keys=True)),
        )
        _converge(metrics, name, candidate, "metric", notes)


#: The keys on an entry of a top-level ``models:`` that mark dbt's newer
#: semantic-layer spelling: the model's semantic model, and its metrics.
#: Recognised to name the spelling in a note, and never read.
_NEWER_SEMANTIC_MODEL_KEYS = ("semantic_model", "metrics")


def _newer_semantic_spelling(document: dict[str, Any]) -> list[str]:
    """What in ``document`` is written in dbt's newer semantic-layer
    spelling, as the words a note names each by; empty when nothing is.

    Two marks, each a shape only that spelling has, the two dagster-dex reads
    (catincloud-labs/dagster-dex#251), whose reading #48's decision 3 takes
    as precedent for E3:

    - **a model under ``models:`` carrying ``semantic_model:`` or
      ``metrics:``**;
    - **a top-level metric with no ``type_params:``**, its keys promoted
      onto the metric.

    Neither key is read: this recognises the spelling for the note alone.
    """

    found: list[str] = []
    entries = document.get("models")
    models = [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []
    found.extend(
        f"a model's `{key}:`" for key in _NEWER_SEMANTIC_MODEL_KEYS
        if any(key in entry for entry in models)
    )
    declared = document.get("metrics")
    metrics = [e for e in declared if isinstance(e, dict)] if isinstance(declared, list) else []
    if any("type_params" not in entry for entry in metrics):
        found.append("a metric with no `type_params:`")
    return found


def _newer_spelling_note(label: str, origin: str, document: dict[str, Any]) -> list[str]:
    """The one note a file in dbt's newer semantic-layer spelling gets, naming
    what marked it (:func:`_newer_semantic_spelling`); none for any other.
    ``label`` says which kind of file it was given as, in the words the
    parser's other notes use for it.
    """

    newer = _newer_semantic_spelling(document)
    if not newer:
        return []
    return [
        f"{label} {origin!r} is written in dbt's newer semantic-layer "
        f"spelling ({', '.join(newer)}), a form not read yet; this package "
        "reads the older one, a top-level `semantic_models:` and a metric's "
        "`type_params:`"
    ]


def _named(entries: Any) -> tuple[str, ...]:
    """The ``name`` of each mapping in a list, in declaration order."""

    if not isinstance(entries, list):
        return ()
    return tuple(
        e["name"] for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str)
    )


# What `__all__` holds by construction, checked when the module loads: every
# name it exports is defined here. An explicit `raise`, never `assert`, which
# `python -O` strips; its plant is in `tests/test_load_time_checks.py`.
if [name for name in __all__ if name not in globals()]:
    raise RuntimeError("declarations: a name in __all__ is not defined in the module")
