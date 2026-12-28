"""Shared pieces for the tests: one made-up log and one case built from it."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from worlds.shop import synthetic, world  # noqa: E402

WEEK = "2015-06-29"


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("data") / "synthetic.parquet")
    synthetic.write(path)
    return path


@pytest.fixture(scope="session")
def bot_case(base, tmp_path_factory):
    """A case with planted bot traffic. Returns the database path and its alerts."""
    db = str(tmp_path_factory.mktemp("case") / "case.duckdb")
    alerts = world.build_case(base, db, WEEK, "bot_traffic", dict(bots=5, views_each=3000, step_s=3), seed="t")
    return db, alerts
