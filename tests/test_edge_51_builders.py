"""Edge cases for part of #51, run on the branch and removed before the merge.

Not kept: the builders' defaults matching what they wrote at 98d1da9 is a
property ruling 5.4 states and no kept case asserts, and a join under
`data_tests:` reaches `_tests_key`, a place the kept column case already
reaches. Each literal below is the base builder's output, generated from
`git show 98d1da9:src/crosslink/conformance.py`.
"""

import pytest

from crosslink import conformance
from crosslink.conformance_calibration import (
    AFormatThatReadsInputsOnlyBesideTheName,
    AFormatThatReadsOnlyTests,
    a_conforming_core,
)

BASE = [
    ('a_single_key_declaration', (), 'models:\n  - name: dim_date\n    columns:\n      - name: date\n        tests:\n          - unique\n          - not_null\n'),
    ('a_single_key_declaration', ('m', 'c'), 'models:\n  - name: m\n    columns:\n      - name: c\n        tests:\n          - unique\n          - not_null\n'),
    ('a_composite_key_declaration', (), 'models:\n  - name: fact_orders\n    tests:\n      - unique_combination_of_columns:\n          combination_of_columns:\n            - date\n            - provider\n            - product_id\n            - order_type\n'),
    ('a_composite_key_declaration', ('m', ()), 'models:\n  - name: m\n    tests:\n      - unique_combination_of_columns:\n          combination_of_columns:\n\n'),
    ('a_composite_key_declaration', ('m', ('a',)), 'models:\n  - name: m\n    tests:\n      - unique_combination_of_columns:\n          combination_of_columns:\n            - a\n'),
    ('a_join_declaration', (), "models:\n  - name: fact_sessions\n    columns:\n      - name: date\n        tests:\n          - relationships:\n              to: ref('dim_date')\n              field: date\n"),
    ('a_join_declaration', ('f', 'c', 't', 'd'), "models:\n  - name: f\n    columns:\n      - name: c\n        tests:\n          - relationships:\n              to: ref('t')\n              field: d\n"),
    ('a_semantic_definition', (), "semantic_models:\n  - name: mart_revenue\n    model: ref('mart_revenue')\n    dimensions:\n      - name: date\n        type: time\n    measures:\n      - name: daily_revenue_net\n        agg: sum\n\nmetrics:\n  - name: daily_revenue\n    type: simple\n    type_params:\n      measure: daily_revenue_net\n"),
]


@pytest.mark.parametrize(("name", "args", "written"), BASE)
def test_a_default_writes_what_the_builder_wrote_at_the_base(name, args, written):
    assert getattr(conformance, name)(*args) == written


def test_a_join_listed_under_data_tests_is_read_by_the_core():
    for text in (
        conformance.a_join_declaration(data_tests=True),
        conformance.a_join_declaration(to_column="day", data_tests=True, arguments=True),
    ):
        joins = a_conforming_core({"j": text}, {}, {}).declarations().declared_joins
        assert [(j.from_model, j.to_model) for j in joins] == [("fact_sessions", "dim_date")]


def test_a_test_named_by_test_name_loses_its_arguments_in_the_beside_the_name_format():
    text = (
        "models:\n"
        "  - name: fact_orders\n"
        "    data_tests:\n"
        "      - test_name: unique_combination_of_columns\n"
        "        arguments:\n"
        "          combination_of_columns: [a, b]\n"
    )
    assert [k.columns for k in a_conforming_core({"f": text}, {}, {}).declarations().declared_keys] == [("a", "b")]
    beside = AFormatThatReadsInputsOnlyBesideTheName({"f": text}, {}, {}).declarations()
    assert beside.declared_keys == ()
    assert any("no columns" in note for note in beside.notes)
    assert AFormatThatReadsOnlyTests({"f": text}, {}, {}).declarations().declared_keys == ()


def test_the_wrong_formats_pass_malformed_text_through_so_the_core_notes_it():
    for fmt in (AFormatThatReadsOnlyTests, AFormatThatReadsInputsOnlyBesideTheName):
        declarations = fmt({"broken": conformance.malformed_yaml()}, {}, {}).declarations()
        assert any("not readable YAML" in note for note in declarations.notes)
