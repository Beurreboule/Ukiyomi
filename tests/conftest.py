"""The tests check the interface texts in French, whatever the PC's Windows language."""
import pytest

from ukiyomi.i18n import set_language


@pytest.fixture(autouse=True)
def french_interface():
    set_language("fr")
    yield
    set_language("fr")
