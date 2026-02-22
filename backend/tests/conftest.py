"""
tests/conftest.py — Shared pytest fixtures.
"""
import asyncio
import pytest


@pytest.fixture(scope="session")
def event_loop():
    """Create a single event loop for the session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()
