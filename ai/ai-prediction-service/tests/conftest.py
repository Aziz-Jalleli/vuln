import pytest


@pytest.fixture(autouse=True)
def _legacy_v1_by_default(monkeypatch):
    """Existing v1 tests exercise the legacy v1 model; compat-mode tests opt in explicitly."""
    monkeypatch.setenv("V1_USES_V2", "false")
