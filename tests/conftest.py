"""Shared pytest fixtures for CGRchive tests."""
from pathlib import Path

import pytest

from src.lib.db import create_schema, get_connection


@pytest.fixture
def tmp_db(tmp_path: Path):
    """Open SQLite connection with CGR schema applied, closed after test."""
    db_path = tmp_path / "test.db"
    with get_connection(db_path) as conn:
        create_schema(conn)
        yield conn


@pytest.fixture
def fixture_dir() -> Path:
    return Path(__file__).parent / "fixtures"
