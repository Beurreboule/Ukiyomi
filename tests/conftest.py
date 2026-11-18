"""Les tests vérifient les textes de l'interface en français, quelle que soit la langue de Windows du PC."""
import pytest

from ukiyomi.i18n import set_language


@pytest.fixture(autouse=True)
def french_interface():
    set_language("fr")
    yield
    set_language("fr")
