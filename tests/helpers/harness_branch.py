"""Harness branch: `main`'s cells numbered 86-109 are not registered here; harness cells use
those numbers (DECISIONS 2026-12-01). Tests of those cells run on `main`."""

import pytest

MAIN_CELL_ONLY = pytest.mark.skip(
    reason="main's cells 86-109 are not registered on the harness branch (DECISIONS 2026-12-01)"
)
