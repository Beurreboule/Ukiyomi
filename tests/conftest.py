"""The tests check the interface texts in French, whatever the PC's Windows language, and never touch the
user's own imported dictionaries."""
import pytest

from ukiyomi.i18n import set_language


@pytest.fixture(autouse=True)
def french_interface():
    set_language("fr")
    yield
    set_language("fr")


@pytest.fixture(autouse=True)
def temporary_dictionaries(tmp_path, monkeypatch):
    """The built-in dictionary opened without a path (settings window, app) lives in the test's own folder."""
    from ukiyomi import source
    from ukiyomi.dictionary import local
    monkeypatch.setattr(local, "default_path", lambda: tmp_path / "default_dictionaries.sqlite")
    monkeypatch.setattr(source, "_local", None)
