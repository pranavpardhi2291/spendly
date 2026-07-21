"""
Shared pytest fixtures for the Spendly test suite.

Important structural fact about this codebase (NOT a behavioral assumption):
`database/db.py` talks to a real SQLite *file* on disk (`DB_PATH`), not an
in-memory database, and `app.py` runs `init_db()` / `seed_db()` against that
file the moment the module is imported. To keep the test suite from reading
or writing the real `expense_tracker.db` used by the dev server, we redirect
`database.db.DB_PATH` to an isolated temp file *before* `app` (and therefore
its module-level `init_db()`/`seed_db()` call) is ever imported.

This file must be imported by pytest before any test module does
`from app import app`, which pytest guarantees for conftest.py files that
live alongside (or above) the test modules.
"""
import os
import sys
import tempfile

# Make sure the project root (which contains app.py and the database/
# package) is importable regardless of how pytest was invoked.
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import database.db as db_module  # noqa: E402  (import order is load-bearing)

_TEST_DB_DIR = tempfile.mkdtemp(prefix="spendly_test_")
db_module.DB_PATH = os.path.join(_TEST_DB_DIR, "test_expense_tracker.db")

import pytest  # noqa: E402
from app import app as flask_app  # noqa: E402  (imported AFTER the DB_PATH patch)


@pytest.fixture(scope="session", autouse=True)
def _configure_app():
    """Ensure TESTING is on (exceptions propagate instead of becoming opaque
    500 pages) and the secret key is stable for flash/session handling."""
    flask_app.config.update(TESTING=True, SECRET_KEY="test-secret")
    yield


@pytest.fixture
def client():
    """A fresh Flask test client with its own isolated cookie jar/session."""
    return flask_app.test_client()
