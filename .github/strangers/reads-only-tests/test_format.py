"""A stranger whose format reads an entry's tests under `tests:` and never under `data_tests:`.

The format is the package's `AFormatThatReadsOnlyTests`, wired to the tier it
claims under a stranger's test class. A key listed under dbt's current key
reads as no key, so the arms that list one there must fail, the ones its
`expected_reds` names, and every other arm must pass.
"""

from __future__ import annotations

from crosslink.conformance import ProjectSourceContract
from crosslink.conformance_calibration import AFormatThatReadsOnlyTests


class TestStrangerFormat(ProjectSourceContract):
    def make_project(self, declarations, semantics, sources):
        return AFormatThatReadsOnlyTests(declarations, semantics, sources)
