"""A stranger whose format reads a test's inputs beside its name and never under `arguments:`.

The format is the package's `AFormatThatReadsInputsOnlyBesideTheName`, wired
to the tier it claims under a stranger's test class. A composite or a
relationship whose inputs sit under `arguments:` reads as none, so the arms
that write them there must fail, the ones its `expected_reds` names, and
every other arm must pass.
"""

from __future__ import annotations

from crosslink.conformance import ProjectSourceContract
from crosslink.conformance_calibration import AFormatThatReadsInputsOnlyBesideTheName


class TestStrangerFormat(ProjectSourceContract):
    def make_project(self, declarations, semantics, sources):
        return AFormatThatReadsInputsOnlyBesideTheName(declarations, semantics, sources)
