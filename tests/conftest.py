import pytest

from tenthousand import accounts, app, server


@pytest.fixture(autouse=True)
def quick_hashing(monkeypatch):
    """Real passwords take a fifth of a second each, on purpose."""
    monkeypatch.setattr(accounts, "COST", (16, 8, 1))


@pytest.fixture(autouse=True)
def no_show(monkeypatch):
    """Most tests are about the game itself; test_show.py is about what is around it."""
    monkeypatch.setattr(app.App, "SHOW", False)
    monkeypatch.setitem(server.PACE, "show", 0)
