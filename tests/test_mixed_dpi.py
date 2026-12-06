import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect

from ukiyomi import app


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop coordinates")
@pytest.mark.parametrize("origin", [(1920, 0), (-2560, -240), (120, -1440)])
def test_secondary_monitor_uses_native_origin(monkeypatch, origin):
    primary = SimpleNamespace(geometry=lambda: QRect(0, 0, 1920, 1080), devicePixelRatio=lambda: 1)
    secondary = SimpleNamespace(geometry=lambda: QRect(*origin, 1707, 960), devicePixelRatio=lambda: 1.5)
    monkeypatch.setattr(app, "QGuiApplication", SimpleNamespace(
        screens=lambda: [primary, secondary], primaryScreen=lambda: primary))
    for dx, dy in [(1, 1), (2559, 1439)]:
        assert app.qt_screen_at_physical(origin[0] + dx, origin[1] + dy) is secondary
