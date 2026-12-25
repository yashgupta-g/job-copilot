"""Shared fixtures. `session` = a fresh schema in the separate jobcopilot_test database.

Needs the docker postgres running (port 5433). Skipped automatically if it is not reachable.
"""

from __future__ import annotations

import os

import asyncpg
import pytest

TEST_DB = "jobcopilot_test"


@pytest.fixture
async def session():
    os.environ["POSTGRES_DB"] = TEST_DB
    from app.config import get_settings

    get_settings.cache_clear()
    st = get_settings()
    try:
        conn = await asyncpg.connect(
            user=st.POSTGRES_USER, password=st.POSTGRES_PASSWORD, host=st.POSTGRES_HOST,
            port=st.POSTGRES_PORT, database="postgres", timeout=3,
        )
    except (OSError, asyncpg.PostgresError) as e:
        pytest.skip(f"postgres not reachable: {e}")
    if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname=$1", TEST_DB):
        await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    await conn.close()

    from app import models  # noqa: F401
    from app.db import Base, dispose_engine, get_engine, get_session_factory

    await dispose_engine()
    async with get_engine().begin() as c:
        # Rebuild so new columns from models.py exist (create_all never alters a table).
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    async with get_session_factory()() as s:
        yield s
    await dispose_engine()
    os.environ.pop("POSTGRES_DB", None)
    get_settings.cache_clear()
