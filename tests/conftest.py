import pytest

from tenthousand import accounts


@pytest.fixture(autouse=True)
def quick_hashing(monkeypatch):
    """Real passwords take a fifth of a second each, on purpose."""
    monkeypatch.setattr(accounts, "COST", (16, 8, 1))
