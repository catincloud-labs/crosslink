# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The reduction, the tiers, and the cases the contract cannot state for us.

The conformance suite asserts what every format must do. This file asserts what
*this* format does, plus the negative cases - an equivalence test with no
negative case can pass while measuring nothing.
"""

from __future__ import annotations

import pytest

from crosslink import (
    DagsterProject,
    EditableProject,
    FingerprintedProject,
    Freshness,
    ProjectModel,
    tier_of,
)
from crosslink.conformance import (
    a_composite_key_declaration,
    a_join_declaration,
    a_single_key_declaration,
    a_source_declaration,
)
from crosslink.declarations import parse_declarations, parse_semantics
from crosslink.model import (
    DeclaredJoin,
    DeclaredKey,
    ExternalSource,
    Fingerprint,
)

MODELS = (
    ProjectModel(name="dim_date", layer="silver"),
    ProjectModel(name="fact_orders", depends_on=("dim_date",), layer="gold"),
    ProjectModel(name="mart_revenue", depends_on=("fact_orders",), layer="platinum"),
)


def a_project(**kwargs) -> DagsterProject:
    kwargs.setdefault("declaration_sources", {})
    kwargs.setdefault("semantic_sources", {})
    kwargs.setdefault("source_declarations", {})
    return DagsterProject(MODELS, name="catalyst", **kwargs)


class TestExternalSources:
    """The project's outer edge, which no amount of graph traversal finds."""

    def test_a_source_read_by_a_model_the_graph_does_not_build_is_kept_and_noted(self):
        """The table is still a real dependency on the warehouse. Dropping it
        would remove a live contract along with the stale attribution, and the
        note names the cause - a renamed reader, not a renamed subject."""

        declarations = a_project(
            source_declarations={"deleted_asset": a_source_declaration()}
        ).declarations()
        assert len(declarations.sources) == 1
        assert any("does not build" in n for n in declarations.notes)

    def test_columns_union_across_two_declarations_of_one_table(self):
        """A declaration listing fewer columns is narrower, not contradictory."""

        declarations = a_project(
            source_declarations={
                "reader_a": a_source_declaration(columns=("amount",)),
                "reader_b": a_source_declaration(columns=("amount", "placed_at")),
            }
        ).declarations()
        assert len(declarations.sources) == 1
        assert set(declarations.sources[0].columns) == {"amount", "placed_at"}

    def test_a_file_that_parses_but_declares_nothing_is_not_silent(self):
        """It reads as 'this model has no external reads', which is a claim,
        and it is indistinguishable from having supplied no file at all."""

        declarations = a_project(
            source_declarations={"reader": "sources: []\n"}
        ).declarations()
        assert declarations.sources == ()
        assert any("no source tables" in n for n in declarations.notes)

    def test_a_source_system_is_required_rather_than_defaulted(self):
        with pytest.raises(ValueError, match="source system"):
            ExternalSource(system="", table="t")

    def test_the_identifier_is_how_a_consumer_names_it(self):
        assert ExternalSource(system="sales", table="t").identifier == "sales.t"


# --- the tier boundary is structural, not a flag ----------------------------


class TestTiers:
    def test_reaches_tier_two(self):
        assert tier_of(a_project()) == 2

    def test_does_not_reach_tier_three(self):
        """The negative half. Without this, 'we decline the write path' is a
        claim in a docstring rather than a property of the object."""

        project = a_project()
        assert not isinstance(project, EditableProject)
        assert not hasattr(project, "propose_edits")

    def test_tier_two_implies_tier_one(self):
        assert isinstance(a_project(), FingerprintedProject)


# --- the declared channel ---------------------------------------------------


class TestDeclarations:
    def test_a_composite_grain_survives_at_full_width(self):
        declarations = a_project(
            declaration_sources={"f": a_composite_key_declaration()}
        ).declarations()
        key = next(k for k in declarations.declared_keys if k.model == "fact_orders")
        assert key.columns == ("date", "provider", "product_id", "order_type")

    def test_a_declaration_for_an_unbuilt_model_is_kept_and_flagged(self):
        """Dropping it would hide the likely cause - a renamed asset - by
        making the declaration disappear alongside the model."""

        declarations = a_project(
            declaration_sources={"x": a_single_key_declaration(model="gone_away")}
        ).declarations()
        assert any(k.model == "gone_away" for k in declarations.declared_keys)
        assert any("does not build" in n for n in declarations.notes)

    def test_freshness_is_not_applicable_rather_than_fresh(self):
        """The reduction has no compiled artifact between it and the graph, so
        there is nothing that can go stale. Saying FRESH would be a claim
        nobody checked."""

        assert a_project().declarations().freshness is Freshness.NOT_APPLICABLE

    def test_an_unresolvable_relationship_target_is_dropped_with_a_note(self):
        broken = (
            "models:\n"
            "  - name: fact_orders\n"
            "    columns:\n"
            "      - name: date\n"
            "        tests:\n"
            "          - relationships:\n"
            "              to: \"{{ some_macro() }}\"\n"
            "              field: date\n"
        )
        declarations = a_project(declaration_sources={"b": broken}).declarations()
        assert declarations.declared_joins == ()
        assert any("resolvable" in n for n in declarations.notes)

    def test_a_join_is_read_end_to_end(self):
        declarations = a_project(declaration_sources={"j": a_join_declaration()}).declarations()
        assert len(declarations.declared_joins) == 1

    def test_a_conflicting_semantic_duplicate_converges_where_it_is_made(self):
        """Two sources declaring one semantic name with different content:
        passed straight through declarations(), the pair would surface as a
        ValueError at diff time, far from the cause. The producer converges
        keep-first with a note, and the snapshot it emits is one the delta
        layer accepts."""

        def costs_with(measure: str) -> str:
            return (
                "semantic_models:\n"
                "  - name: costs\n"
                "    model: ref('mart_revenue')\n"
                "    measures:\n"
                f"      - name: {measure}\n"
            )

        declarations = a_project(
            semantic_sources={"a": costs_with("total"), "b": costs_with("amount")}
        ).declarations()
        assert [m.name for m in declarations.semantic_models] == ["costs"]
        assert declarations.semantic_models[0].measures == ("total",)  # "a" sorts first
        assert any("first declaration wins" in n for n in declarations.notes)

        from crosslink import diff  # where an unconverged pair would raise

        assert diff(declarations, declarations).is_empty

    def test_an_identical_semantic_restatement_is_one_statement(self):
        text = (
            "semantic_models:\n"
            "  - name: costs\n"
            "    model: ref('mart_revenue')\n"
            "    measures:\n"
            "      - name: total\n"
        )
        declarations = a_project(semantic_sources={"a": text, "b": text}).declarations()
        assert [m.name for m in declarations.semantic_models] == ["costs"]
        assert not any("declared again" in n for n in declarations.notes)

    def test_a_conflicting_metric_duplicate_converges_the_same_way(self):
        def daily_as(kind: str) -> str:
            return (
                "metrics:\n"
                "  - name: daily_cost\n"
                f"    type: {kind}\n"
                "    type_params:\n"
                "      measure: total\n"
            )

        declarations = a_project(
            semantic_sources={"a": daily_as("simple"), "b": daily_as("cumulative")}
        ).declarations()
        assert [m.kind for m in declarations.metrics] == ["simple"]
        assert any("metric 'daily_cost'" in n for n in declarations.notes)

    def test_a_two_argument_ref_in_a_relationship_names_the_model_second(self):
        """``ref('package', 'model')`` resolves here exactly as the dbt SQL
        extraction resolves it - one reduction must not call unresolvable
        what its other half resolves."""

        packaged = (
            "models:\n"
            "  - name: fact_orders\n"
            "    columns:\n"
            "      - name: date\n"
            "        tests:\n"
            "          - relationships:\n"
            "              to: \"{{ ref('some_package', 'dim_date') }}\"\n"
            "              field: date\n"
        )
        declarations = a_project(declaration_sources={"p": packaged}).declarations()
        assert [j.to_model for j in declarations.declared_joins] == ["dim_date"]


# --- dbt's spellings, each form as #48's decision 3 rules it -----------------


def _column_tests(tests: str, key: str = "tests") -> str:
    """A model ``m`` whose column ``d`` lists ``tests`` under ``key``."""

    return "models: [{name: m, columns: [{name: d, %s: [%s]}]}]" % (key, tests)


def _model_tests(tests: str, key: str = "tests", extra: str = "") -> str:
    """A model ``m`` that lists ``tests`` under ``key``, then ``extra``."""

    return "models: [{name: m, %s: [%s]%s}]" % (key, tests, extra)


_AB = "{combination_of_columns: [a, b]}"
_VERSION_NOTE = (
    "m.d declares a relationship to a model version, `ref()` with `v=` or "
    "`version=`, which this package does not read; ignored"
)

#: One input per form, drawn from the inputs first task 2 on #48 ran, with
#: the keys' columns, the joins and the notes ``parse_declarations`` reads
#: from it. E4 is held above, by
#: ``test_a_two_argument_ref_in_a_relationship_names_the_model_second``.
FORMS = [
    pytest.param(
        {"f": _column_tests("unique", key="data_tests")}, [("d",)], [], [], id="A1"
    ),
    pytest.param(
        {"f": _model_tests("{unique_combination_of_columns: %s}" % _AB, key="data_tests")},
        [("a", "b")], [], [], id="A2",
    ),
    pytest.param(
        {"f": "models: [{name: m, columns: [{name: d, data_tests: [unique], tests: [not_null]}]}]"},
        [("d",)], [],
        [
            "m.d declares both `tests` and `data_tests`; both are read here, but "
            "dbt refuses an entry that declares both, so keep one key"
        ],
        id="A3",
    ),
    pytest.param(
        {"f": _model_tests("{dbt_utils.unique_combination_of_columns: %s}" % _AB)},
        [("a", "b")], [], [], id="B1",
    ),
    pytest.param(
        {"f": _model_tests("{other_package.unique_combination_of_columns: %s}" % _AB)},
        [], [], [], id="B1-another-prefix",
    ),
    pytest.param(
        {"f": _model_tests("{unique_combination_of_columns: {arguments: %s}}" % _AB)},
        [("a", "b")], [], [], id="C1",
    ),
    pytest.param(
        {"f": _column_tests("{relationships: {arguments: {to: \"ref('dim')\", field: d}}}")},
        [], [("dim", ("d",))], [], id="C2",
    ),
    pytest.param({"f": _column_tests("{test_name: unique}")}, [("d",)], [], [], id="C3"),
    pytest.param(
        {"f": _column_tests("{test_name: relationships, to: \"ref('dim')\", field: d}")},
        [], [("dim", ("d",))], [], id="C4",
    ),
    pytest.param(
        {"f": _model_tests("{unique_combination_of_columns: {combination_of_columns: [a, 1]}}")},
        [], [],
        [
            "'m' declares a composite grain listing something other than a "
            "column name; ignored"
        ],
        id="D1",
    ),
    pytest.param(
        {"f": _column_tests("{relationships: {to: dim, field: d}}")},
        [], [],
        ["m.d declares a relationship that names no resolvable model and column; ignored"],
        id="D2",
    ),
    pytest.param(
        {"f": _column_tests("{relationships: {to: \"source('s', 't')\", field: d}}")},
        [], [],
        [
            "m.d declares a relationship to a source, `source()`, which this "
            "package does not read as a join's target; ignored"
        ],
        id="D3",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: %s}, "
                "{unique_combination_of_columns: {combination_of_columns: [c, e]}}" % _AB
            )
        },
        [("a", "b"), ("c", "e")], [], [], id="D4",
    ),
    pytest.param({"f": _column_tests("unique, unique")}, [("d",)], [], [], id="D5"),
    pytest.param(
        {"f": _column_tests("{unique: null, relationships: {to: \"ref('dim')\", field: d}}")},
        [], [],
        [
            "m.d lists a test as a mapping of several keys (relationships, unique) "
            "with no string `test_name`, which dbt refuses; skipped"
        ],
        id="D6",
    ),
    pytest.param(
        {"f1": _column_tests("unique"), "f2": _column_tests("unique")},
        [("d",)], [], [], id="D7",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: %s}" % _AB,
                extra=", columns: [{name: c, tests: [unique]}]",
            )
        },
        [("a", "b"), ("c",)], [], [], id="E1",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: %s}" % _AB,
                extra=", columns: [{name: a, tests: [unique]}]",
            )
        },
        [("a", "b"), ("a",)], [], [], id="E1-unique-on-the-composites-first-column",
    ),
    # Ruling 3.2: a composite written identically twice is one key. Ruling
    # 3.3: only then, and never with a column's `unique`; the last three
    # rows read as one key in dagster-dex v1.5.0, the departure.
    pytest.param(
        {"f": _model_tests("{unique_combination_of_columns: %s}, {unique_combination_of_columns: %s}" % (_AB, _AB))},
        [("a", "b")], [], [], id="3.2-a-composite-twice-in-one-file",
    ),
    pytest.param(
        {
            "f1": _model_tests("{unique_combination_of_columns: %s}" % _AB),
            "f2": _model_tests("{unique_combination_of_columns: %s}" % _AB),
        },
        [("a", "b")], [], [], id="3.2-a-composite-in-each-of-two-files",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: %s}, "
                "{unique_combination_of_columns: {combination_of_columns: [b, a]}}" % _AB
            )
        },
        [("a", "b"), ("b", "a")], [], [], id="3.3-columns-in-another-order",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: %s}, "
                "{unique_combination_of_columns: {combination_of_columns: [A, b]}}" % _AB
            )
        },
        [("a", "b"), ("A", "b")], [], [], id="3.3-columns-in-another-case",
    ),
    pytest.param(
        {
            "f": _model_tests(
                "{unique_combination_of_columns: {combination_of_columns: [a]}}",
                extra=", columns: [{name: a, tests: [unique]}]",
            )
        },
        [("a",), ("a",)], [], [], id="3.3-a-one-column-composite-beside-a-unique",
    ),
    pytest.param(
        {"f": _column_tests("{relationships: {to: \"ref('dim', v=2)\", field: d}}")},
        [], [], [_VERSION_NOTE], id="E2",
    ),
    pytest.param(
        {"f": _column_tests("{relationships: {to: \"ref('pkg', 'dim', version=2)\", field: d}}")},
        [], [], [_VERSION_NOTE], id="E2-version-after-a-package",
    ),
    pytest.param(
        {"f": "models: [{name: m, semantic_model: {enabled: true}, columns: [{name: d, tests: [unique]}]}]"},
        [("d",)], [],
        [
            "declaration 'f' is written in dbt's newer semantic-layer spelling "
            "(a model's `semantic_model:`), a form not read yet; this package "
            "reads the older one, a top-level `semantic_models:` and a "
            "metric's `type_params:`"
        ],
        id="E3",
    ),
]


class TestDbtSpellings:
    """Each form dbt's spelling allows is read as #48's decision 3 rules it,
    one case per form. Two depart from dagster-dex's reading, each stated in
    the docstring of the code that reads it (#48, ruling 1.2): B1, where only
    the ``dbt_utils.`` prefix is read, and D3, where a source is no join."""

    @pytest.mark.parametrize(("sources", "keys", "joins", "notes"), FORMS)
    def test_the_form_reads_as_ruled(self, sources, keys, joins, notes):
        read_keys, read_joins, read_notes = parse_declarations(sources)
        assert [k.columns for k in read_keys] == keys
        assert [(j.to_model, j.to_columns) for j in read_joins] == joins
        assert read_notes == notes

    def test_the_newer_semantic_spelling_is_named_in_a_semantic_file(self):
        """E3's note from ``parse_semantics``: a model's ``metrics:`` and a
        metric with no ``type_params:`` each mark the newer spelling."""

        newer = (
            "models: [{name: m, metrics: [{name: x}]}]\n"
            "metrics: [{name: y, type: simple, measure: total}]\n"
        )
        _, metrics, notes = parse_semantics({"f": newer})
        assert [m.name for m in metrics] == ["y"]
        assert notes == [
            "semantic file 'f' is written in dbt's newer semantic-layer spelling "
            "(a model's `metrics:`, a metric with no `type_params:`), a form not "
            "read yet; this package reads the older one, a top-level "
            "`semantic_models:` and a metric's `type_params:`"
        ]

    def test_a_semantic_models_bare_model_is_still_read(self):
        """D2 reads a relationship's bare ``to:`` as no join; a semantic
        model's bare ``model:`` is read as before."""

        models, _, notes = parse_semantics(
            {"f": "semantic_models: [{name: s, model: dim}]\n"}
        )
        assert [(m.name, m.model) for m in models] == [("s", "dim")]
        assert notes == []


# --- the fingerprint --------------------------------------------------------


class TestFingerprint:
    def test_layers_come_from_the_models(self):
        assert set(a_project().fingerprint().layers) == {"silver", "gold", "platinum"}

    def test_rewiring_a_dependency_changes_the_layer_hash(self):
        """A change that moves no model between layers still changes what the
        layer computes. A fingerprint that missed it would call a real change
        no change."""

        before = a_project().fingerprint()
        rewired = DagsterProject(
            (
                ProjectModel(name="dim_date", layer="silver"),
                ProjectModel(name="fact_orders", depends_on=(), layer="gold"),
                ProjectModel(
                    name="mart_revenue", depends_on=("fact_orders",), layer="platinum"
                ),
            ),
            name="catalyst",
        ).fingerprint()

        assert before.layers["gold"] != rewired.layers["gold"]
        assert before.layers["silver"] == rewired.layers["silver"]
        assert before.changed_layers(rewired) == ("gold",)

    def test_a_model_with_no_layer_is_grouped_not_dropped(self):
        project = DagsterProject((ProjectModel(name="orphan"),), name="catalyst")
        assert "unassigned" in project.fingerprint().layers
        assert project.fingerprint().models == ("orphan",)

    def test_a_removed_layer_counts_as_changed(self):
        """Absent on one side is a difference. Treating it as unchanged is how
        a deleted layer vanishes from a drift report."""

        left = Fingerprint(layers={"gold": "a", "silver": "b"})
        right = Fingerprint(layers={"gold": "a"})
        assert left.changed_layers(right) == ("silver",)

    def test_a_project_with_no_sources_carries_no_sources_entry(self):
        """The compatibility half of sources in the fingerprint: a project
        that declares none carries no ``sources`` entry and hashes over its
        model layers alone, or the capability reads as drift on every project
        that ignores it."""

        assert "sources" not in a_project().fingerprint().layers

    def test_declaring_a_source_leaves_every_model_layer_untouched(self):
        """Guards the entry from being folded into a model layer, which would
        make a source change look like a transform change."""

        before = a_project().fingerprint()
        after = a_project(
            source_declarations={"dim_date": a_source_declaration()}
        ).fingerprint()
        assert after.changed_layers(before) == ("sources",)


# --- the model refuses what it cannot represent -----------------------------


class _Key:
    """The only part of an asset key this reduction reads."""

    def __init__(self, *path: str) -> None:
        self.path = path

    def __hash__(self) -> int:
        return hash(self.path)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Key) and self.path == other.path


class _Definition:
    """A stand-in for the orchestrator's public AssetsDefinition surface.

    Duck-typed on purpose: reducing through `keys` / `asset_deps` /
    `metadata_by_key` rather than an internal graph type is what makes this
    testable without installing an orchestrator at all.
    """

    def __init__(self, keys, deps=None, metadata=None) -> None:
        self.keys = keys
        self.asset_deps = deps or {}
        self.metadata_by_key = metadata or {}


class TestFromAssetGraph:
    def test_it_reduces_keys_deps_and_layers(self):
        parent, child = _Key("dim_date"), _Key("fact_orders")
        project = DagsterProject.from_asset_graph(
            [
                _Definition([parent], metadata={parent: {"layer": "Silver"}}),
                _Definition(
                    [child], deps={child: {parent}}, metadata={child: {"layer": "Gold"}}
                ),
            ]
        )
        models = {m.name: m for m in project.declarations().models}
        assert set(models) == {"dim_date", "fact_orders"}
        assert models["fact_orders"].depends_on == ("dim_date",)
        assert models["dim_date"].layer == "silver"

    def test_a_duplicate_key_is_refused(self):
        """The guard has to run against the raw definitions: a built graph
        collapses two definitions sharing a key into one node silently, so a
        check made after that point can never fire."""

        key = _Key("dim_date")
        with pytest.raises(ValueError, match="same model name"):
            DagsterProject.from_asset_graph([_Definition([key]), _Definition([key])])

    def test_a_case_only_collision_is_refused(self):
        """Two names differing only in case collide the moment anything writes
        them to a case-insensitive filesystem, dropping one without a word."""

        with pytest.raises(ValueError, match="same model name"):
            DagsterProject.from_asset_graph(
                [_Definition([_Key("dim_date")]), _Definition([_Key("Dim_Date")])]
            )

    def test_an_asset_with_no_layer_metadata_is_kept(self):
        """Layer metadata is the orchestrator's convention, not this model's
        requirement; a model without it still exists."""

        key = _Key("stray")
        project = DagsterProject.from_asset_graph([_Definition([key])])
        assert project.declarations().models[0].layer is None
        assert "unassigned" in project.fingerprint().layers


class TestModelInvariants:
    def test_the_constructor_refuses_a_duplicate_model_name(self):
        """The constructor refuses what from_asset_graph refuses. Without
        the refusal, two models under one name surface only when a diff
        refuses the snapshot, far from the constructor that made it."""

        with pytest.raises(ValueError, match="same name"):
            DagsterProject(
                (ProjectModel(name="dim_date"), ProjectModel(name="dim_date")),
                name="catalyst",
            )

    def test_the_refusal_is_casefolded_like_from_asset_graph(self):
        """The casefold exists for the filesystem the write path lands on,
        which does not care how the project was constructed."""

        with pytest.raises(ValueError, match="same name"):
            DagsterProject(
                (ProjectModel(name="Dim_Date"), ProjectModel(name="dim_date")),
                name="catalyst",
            )

    def test_a_key_with_no_columns_is_refused(self):
        with pytest.raises(ValueError):
            DeclaredKey(model="m", columns=())

    def test_a_lopsided_join_is_refused(self):
        """Two columns on one side and one on the other is not a join anyone
        can act on, and storing it would push the error to whoever reads it."""

        with pytest.raises(ValueError, match="one side"):
            DeclaredJoin(
                from_model="a",
                from_columns=("x", "y"),
                to_model="b",
                to_columns=("x",),
            )

    def test_a_single_column_key_is_not_composite(self):
        assert not DeclaredKey(model="m", columns=("id",)).is_composite
