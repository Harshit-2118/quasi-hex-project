"""Shared pytest fixtures (session-scoped: the grid takes ~1.5 s to build)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quasi_hex_grid import QuasiHexGrid  # noqa: E402

DB_FILE = ROOT / "quasi_hex_names.db"


@pytest.fixture(scope="session")
def grid():
    return QuasiHexGrid(db_path=str(DB_FILE), verbose=False)


@pytest.fixture(scope="session")
def parts(grid):
    parts = grid.load_name_parts()
    assert parts, "Dictionary is empty — run generate_names.py first"
    return parts


@pytest.fixture(scope="session")
def client():
    """Flask test client (imports app once per session)."""
    from app import app

    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c
