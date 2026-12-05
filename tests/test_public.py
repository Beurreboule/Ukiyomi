"""Public repository: aligned versions, publishable demo scene read by the OCR."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def test_version_is_the_same_everywhere():
    from ukiyomi import __version__
    project = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    info = (ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")
    assert __version__ == project
    assert f'"FileVersion", "{project}"' in info and f'"ProductVersion", "{project}"' in info
    assert f"filevers=({', '.join(project.split('.'))}, 0)" in info


def test_demo_scene_is_read_by_the_ocr():
    import make_demo
    try:
        image = make_demo.scene()
    except FileNotFoundError as e:
        pytest.skip(str(e))
    assert image.size == make_demo.SIZE
    try:
        from ukiyomi.engines import open_engine
        engine, _ = open_engine()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no OCR engine: {e}")
    from ukiyomi.pipeline import ocr_image
    text = "".join(b.text for b in ocr_image(image, engine).blocks)
    for line in make_demo.LINES:
        assert line[:8] in text                     # public-domain text, free font: publishable
    assert all(word in text for word in make_demo.HOVERED)
