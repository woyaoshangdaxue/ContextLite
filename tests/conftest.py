"""Unit tests never load local credentials or instantiate a paid API client."""
import pytest

@pytest.fixture(autouse=True)
def offline_model_clients(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('Real API clients are forbidden in unit tests')
    monkeypatch.setattr('contextlite.provider.credentials',lambda:{})
    monkeypatch.setattr('contextlite.config.credentials',lambda:{})
    monkeypatch.setattr('contextlite.provider.AsyncOpenAI',denied)
