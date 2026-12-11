"""Packaging metadata checks: versions agree and the package ships typed."""

from __future__ import annotations

import logging
from pathlib import Path

import insee

# Repository root (this file lives in ``tests/``).
ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    """Return the ``version`` declared in ``pyproject.toml``."""
    pyproject = (ROOT / "pyproject.toml").read_text("utf-8")
    return next(
        line.split('"')[1]
        for line in pyproject.splitlines()
        if line.startswith("version = ")
    )


def test_version_matches_citation():
    """The pyproject and CITATION.cff versions agree."""
    citation = (ROOT / "CITATION.cff").read_text("utf-8")
    assert f'version: "{_pyproject_version()}"' in citation


def test_version_matches_package():
    """``insee.__version__`` matches pyproject."""
    assert insee.__version__ == _pyproject_version()


def test_version_matches_readme_citation():
    """The README citation line names the pyproject version."""
    readme = (ROOT / "README.md").read_text("utf-8")
    assert f"(version {_pyproject_version()})" in readme


def test_package_is_typed():
    """The PEP 561 ``py.typed`` marker ships with the package."""
    assert (ROOT / "src" / "insee" / "py.typed").is_file()


def test_public_api():
    """Everything in ``__all__`` is importable from the package."""
    for name in insee.__all__:
        assert hasattr(insee, name)


def test_library_is_silent_by_default():
    """Importing the package only attaches a NullHandler to its logger."""
    log = logging.getLogger("insee")
    assert any(isinstance(h, logging.NullHandler) for h in log.handlers)
