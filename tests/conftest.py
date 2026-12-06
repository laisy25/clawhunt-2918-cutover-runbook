"""Shared fixtures. Database-backed tests skip cleanly when no PostgreSQL is reachable."""
import json
import os
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read_json(relative: str):
    path = ROOT / relative
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def timeline():
    return read_json("docs/timeline.json")


@pytest.fixture(scope="session")
def database_url():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set; database-backed tests are skipped")
    return url


@pytest.fixture(scope="session")
def stage_url():
    url = os.environ.get("STAGE_DATABASE_URL")
    if not url:
        pytest.skip("STAGE_DATABASE_URL is not set; staging-backed tests are skipped")
    return url
