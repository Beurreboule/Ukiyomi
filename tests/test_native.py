"""Code tied to the operating system: only in ukiyomi/native/<platform>/, reached through ukiyomi.native."""
import ast
from pathlib import Path

import pytest

from ukiyomi import native

PACKAGE = Path(__file__).resolve().parent.parent / "ukiyomi"
SYSTEM_ONLY = {"ctypes", "winreg", "winrt", "oneocr", "msvcrt", "_winapi", "AppKit", "Quartz", "objc", "Vision"}


def test_every_name_of_the_contract_exists_on_this_platform():
    if not (PACKAGE / "native" / native.PLATFORM).is_dir():
        pytest.skip(f"no native/{native.PLATFORM}/ folder yet")
    missing = [name for name in native.API if name not in native.OPTIONAL and getattr(native, name) is None]
    assert missing == []
    for name, module in native.API.items():
        assert (PACKAGE / "native" / native.PLATFORM / f"{module}.py").exists(), name


def test_shared_code_never_imports_system_libraries():
    """Only native/<platform>/ may import ctypes, winreg, winrt, pyobjc…: the rest must run on any system."""
    found = []
    for path in sorted(PACKAGE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
            found += [f"{path.name}: {n}" for n in names if n.split(".")[0] in SYSTEM_ONLY]
    assert found == []


def test_unknown_names_are_errors_not_none():
    with pytest.raises(AttributeError):
        native.not_a_native_name  # noqa: B018
