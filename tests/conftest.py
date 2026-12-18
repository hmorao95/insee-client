"""
This module provides shared pytest fixtures for the insee test-suite.

The XML files in ``tests/fixtures`` are answers of INSEE's BDM web service
recorded on 2026-12-11, some trimmed, plus one made-up file (see
``tests/fixtures/NOTICE.md``). The mocked routes serve them as the service
does: ``application/xml`` in UTF-8.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pathlib import Path  # For the fixtures folder and home paths
from typing import TYPE_CHECKING  # For imports needed only by the type checker

import pytest  # For fixtures
import responses  # For registering mocked answers
from responses import matchers  # For matching the query parameters
from wrapkit.testing import cli_logger_fixture  # For wrapkit's CLI logger fixture

from insee import InseeClient  # For the client fixture
from insee.cli import (
    _CLI_HANDLER_FLAG,  # For the CLI handler flag the logger fixture resets
)

if TYPE_CHECKING:
    from collections.abc import Iterator  # For the generator fixture type hint

# wrapkit's fixtures: a fresh throttle history, recorded sleeps, a fake home.
pytest_plugins = ["wrapkit.testing"]

# Root URL every mocked ``responses`` route is registered against.
BASE = "https://api.insee.fr/series/BDM"

# Where the recorded answers live.
FIXTURES = Path(__file__).parent / "fixtures"

# Idbanks used across the tests.
CPI = "001763852"
UNEMPLOYMENT = "011818543"
UNKNOWN = "999999999"
FLOW = "CHOMAGE-TRIM-NATIONAL"
KEY = "T.CTTXC..FE.0.00-..."


def load(name: str) -> str:
    """
    This function returns a fixture's text.

    Args:
        name: The file name, with its extension.

    Returns:
        The file's text.
    """
    return (FIXTURES / name).read_text("utf-8")


def add_route(
    path: str,
    body: str,
    *,
    status: int = 200,
    params: dict[str, str] | None = None,
    content_type: str = "application/xml;charset=UTF-8",
) -> None:
    """
    This function registers an answer under the base URL.

    Args:
        path: The path after the base URL.
        body: A fixture file name (ending in ``.xml``) or the body itself.
        status: The HTTP status.
        params: When given, the route only matches exactly this query.
        content_type: The Content-Type header.
    """
    text = load(body) if body.endswith(".xml") else body
    match = [matchers.query_param_matcher(params)] if params is not None else []
    responses.add(
        responses.GET,
        f"{BASE}/{path}",
        body=text.encode("utf-8"),
        status=status,
        content_type=content_type,
        match=match,
    )


def add_structure(codes: bool = False) -> None:
    """
    This function registers the unemployment dataflow's structure.

    Args:
        codes: Register the full structure (``references=all``) instead of
            the light one.
    """
    add_route(
        f"dataflow/FR1/{FLOW}",
        "structure_chomage_full.xml" if codes else "structure_chomage.xml",
        params={"references": "all" if codes else "datastructure"},
    )


@pytest.fixture
def client() -> Iterator[InseeClient]:
    """This function returns a client without an on-disk cache."""
    with InseeClient(cache_dir=None) as instance:
        yield instance


@pytest.fixture(autouse=True)
def _home(isolated_home: Path) -> None:
    """
    This function points the home directory at a temporary folder.

    ``DEFAULT_CACHE_DIR`` means ``~/.cache/insee``; a test that opts in to it
    must not touch the real home directory.
    """


# Undo any CLI logging setup a test made, so tests stay independent.
_reset_package_logger = cli_logger_fixture("insee", _CLI_HANDLER_FLAG)


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """
    This function records wrapkit's throttle and retries sleeps instead of sleeping.

    The throttle's request history is shared per host across clients, so it
    is also cleared, letting each test start with a fresh budget. Tests marked
    ``live`` really sleep, so they keep to INSEE's limit.

    Returns:
        The seconds each sleep asked for, in order.
    """
    return wrapkit_sleeps
