"""Workspace split ratios: validation, persistence and safe restoration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vsl.application.layout import (
    DEFAULT_BOTTOM,
    DEFAULT_LEFT_ROWS,
    DEFAULT_OUTER,
    DEFAULT_RIGHT_ROWS,
    DEFAULT_TOP,
    FILE_NAME,
    WorkspaceLayout,
)


def test_defaults_match_reference_a_column_shares() -> None:
    layout = WorkspaceLayout(Path("/nonexistent"))
    # Reference A: 16 / 32 / 23 / 28 across the workspace. The left area holds
    # the first three columns, so its share is 0.71 of a full-width layout.
    assert layout.outer == pytest.approx(0.71)
    assert layout.leftRows == pytest.approx(0.55)
    assert layout.topColumns == pytest.approx([0.16 / 0.71, 0.32 / 0.71, 0.23 / 0.71], abs=1e-6)
    assert layout.bottom == pytest.approx(0.48 / 0.71, abs=1e-6)
    # Queue shares the upper/lower boundary with the browser row.
    assert layout.rightRows == pytest.approx(0.55)
    assert sum(layout.topColumns) == pytest.approx(1.0)


def test_commit_persists_and_a_restart_restores(data_dir: Path) -> None:
    layout = WorkspaceLayout(data_dir)
    layout.setOuter(0.62)
    layout.setLeftRows(0.45)
    layout.setTopColumns(0.4, 0.3, 0.3)
    layout.setBottom(0.7)
    layout.commit()

    document = json.loads((data_dir / FILE_NAME).read_text(encoding="utf-8"))
    assert document["schema_version"] == 2
    assert document["outer"] == pytest.approx(0.62, abs=1e-4)

    restored = WorkspaceLayout(data_dir)
    assert restored.outer == pytest.approx(0.62, abs=1e-4)
    assert restored.leftRows == pytest.approx(0.45, abs=1e-4)
    assert restored.topColumns == pytest.approx([0.4, 0.3, 0.3], abs=1e-4)
    assert restored.bottom == pytest.approx(0.7, abs=1e-4)
    # One shared row boundary: the queue follows the left rows split.
    assert restored.rightRows == pytest.approx(0.45, abs=1e-4)
    assert restored.message == ""


def test_invalid_json_falls_back_to_defaults_and_reports_it(data_dir: Path) -> None:
    (data_dir / FILE_NAME).write_text("{not json", encoding="utf-8")
    layout = WorkspaceLayout(data_dir)
    assert layout.outer == DEFAULT_OUTER
    assert layout.leftRows == DEFAULT_LEFT_ROWS
    assert layout.topColumns == pytest.approx(list(DEFAULT_TOP))
    assert layout.bottom == DEFAULT_BOTTOM
    assert layout.rightRows == DEFAULT_RIGHT_ROWS
    assert "could not read" in layout.message


def test_outdated_or_bad_values_are_ignored_per_field(data_dir: Path) -> None:
    (data_dir / FILE_NAME).write_text(
        json.dumps(
            {
                "schema_version": 99,
                "outer": "wide",
                "leftRows": -4,
                "top": [0.5, None, 0.5],
                "bottom": 4.2,
                "rightRows": 0.51,
                "future": {"kept": False},
            }
        ),
        encoding="utf-8",
    )
    layout = WorkspaceLayout(data_dir)
    # A document from another schema cannot describe the current panel tree,
    # so it is reset once instead of being reinterpreted field by field.
    assert layout.outer == DEFAULT_OUTER
    assert layout.leftRows == DEFAULT_LEFT_ROWS
    assert layout.topColumns == pytest.approx(list(DEFAULT_TOP))
    assert layout.bottom == DEFAULT_BOTTOM
    assert layout.rightRows == DEFAULT_RIGHT_ROWS
    assert "VSL default grid" in layout.message


def test_pre_grid_layout_is_migrated_to_the_shared_row_boundary(data_dir: Path) -> None:
    (data_dir / FILE_NAME).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "outer": 0.748,
                "leftRows": 0.566,
                "top": [0.227, 0.281, 0.492],
                "bottom": 0.671,
                "rightRows": 0.437,
            }
        ),
        encoding="utf-8",
    )
    layout = WorkspaceLayout(data_dir)
    assert layout.outer == DEFAULT_OUTER
    assert layout.leftRows == DEFAULT_LEFT_ROWS
    assert layout.rightRows == layout.leftRows
    assert "VSL default grid" in layout.message


def test_top_columns_are_normalised_and_never_negative(data_dir: Path) -> None:
    layout = WorkspaceLayout(data_dir)
    layout.setTopColumns(0.8, 0.4, 0.4)
    assert layout.topColumns == pytest.approx([0.5, 0.25, 0.25])
    layout.setTopColumns(-1.0, 0.5, 0.5)
    assert min(layout.topColumns) > 0
    assert sum(layout.topColumns) == pytest.approx(1.0)


def test_reset_writes_the_default_layout(data_dir: Path) -> None:
    layout = WorkspaceLayout(data_dir)
    layout.setOuter(0.4)
    layout.commit()
    layout.reset()
    assert layout.outer == DEFAULT_OUTER
    document = json.loads((data_dir / FILE_NAME).read_text(encoding="utf-8"))
    assert document["outer"] == pytest.approx(DEFAULT_OUTER, abs=1e-6)
