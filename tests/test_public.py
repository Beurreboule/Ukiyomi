"""Dépôt public : versions alignées, scène de démonstration publiable lue par l'OCR, export sans rien de personnel."""
import re
import subprocess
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
        pytest.skip(f"aucun moteur OCR : {e}")
    from ukiyomi.pipeline import ocr_image
    text = "".join(b.text for b in ocr_image(image, engine).blocks)
    for line in make_demo.LINES:
        assert line[:8] in text                     # texte du domaine public, police libre : publiable
    assert all(word in text for word in make_demo.HOVERED)


@pytest.mark.skipif(not (ROOT / "tools" / "export_public.py").exists(), reason="outil propre au dépôt d'origine")
def test_public_export_keeps_personal_files_out(tmp_path):
    import export_public
    files = export_public.public_files()
    for private in ("LISEZMOI.md", "PLAN_EXPORT.md", "tests/test_samples.py", "bench/ground_truth.json",
                    "tools/export_public.py"):
        assert private not in files
    assert {"README.md", "LICENSE", "ukiyomi/app.py", "docs/demo.gif"} <= set(files)
    assert export_public.private_traces(ROOT, files) == []
    target = tmp_path / "public"
    export_public.export(target)
    assert (target / "README.md").exists() and not (target / "LISEZMOI.md").exists()
    log = subprocess.run(["git", "log", "--oneline"], cwd=target, capture_output=True, text=True)
    assert log.returncode != 0 or not log.stdout.strip()            # historique neuf : aucun commit repris
    with pytest.raises(SystemExit):
        export_public.export(target)                                 # dossier non vide : jamais écrasé
