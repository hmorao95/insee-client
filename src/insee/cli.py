"""
This module provides the command-line interface for the :mod:`insee` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns the :class:`InseeCLI`
class into a CLI: each public method becomes a subcommand and its parameters
become flags. ``--lang``, ``--log-level``, ``--log-file``,
``--requests-per-second``, ``--cache-dir`` and ``--no-cache`` are constructor
flags shared by every subcommand.

Tables print as CSV, or go to a file with ``--out`` (CSV, Excel, Parquet or
JSON, by extension). A bare file name such as ``cpi.csv`` is written under
``outputs/``.

Examples:
    Series by idbank (join several with ``,`` or ``+``)::

        insee series 001763852,011818543 --start 2020
        insee series 011818543 --last-n 8 --tidy --out unemployment.csv

    A dataflow: list them, read its dimensions and codes, fetch by key::

        insee dataflows --search chomage
        insee dimensions CHOMAGE-TRIM-NATIONAL
        insee codes CHOMAGE-TRIM-NATIONAL SEXE
        insee data CHOMAGE-TRIM-NATIONAL T.CTTXC..FE.0.00-... --start 2020

    Keep a CSV up to date::

        insee update-csv rates.csv 011818543,001763852
"""

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For rewrapping stdout and stderr as UTF-8
import sys  # For the standard output streams
from typing import TYPE_CHECKING, Any  # For type-only imports and Fire's untyped values

import requests  # For network errors reported as one line
from wrapkit.cli import (
    resolve_out,  # For output paths
    run,  # For running Fire
    set_parse_fns,  # For Fire's parsers
)
from wrapkit.log import (
    configure_logging,  # For attaching the CLI log handlers
    package_logger,  # For the package logger
)

from insee.client import InseeClient  # For the client the CLI drives and its writer
from insee.exceptions import InseeError  # For package errors reported as one line

if TYPE_CHECKING:
    import pandas as pd  # For the DataFrame type hint
    from wrapkit.cache import CacheDir  # For the cache folder type hint

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("insee")

# Marks the handlers the CLI installs, so reconfiguring replaces them instead of
# stacking duplicates.
_CLI_HANDLER_FLAG = "_insee_cli_handler"

# Boolean flags, pinned to ``True`` so a bare flag works in any position
# (``insee series --tidy 001763852``, ``insee --no-cache series ...``).
_BOOL_FLAGS = ("wide", "tidy", "no_cache")

# Parameters taken as typed, never parsed by Fire: an idbank such as
# 001763852 would become the int 1763852, a list ``A,B`` a tuple, a period
# ``2024`` an int and a key ``....`` who knows what.
_TEXT_PARAMS = (
    "idbanks",
    "flow",
    "key",
    "start",
    "end",
    "search",
    "dimension",
    "codelist",
    "path",
    "out",
)


def _number(value: Any, flag: str) -> int | None:
    """
    This function validates an optional whole-number flag.

    Args:
        value: What Fire parsed, or ``None``.
        flag: The flag's name, for the message.

    Returns:
        The number, or ``None``.

    Raises:
        ValueError: If ``value`` is not a whole number.
    """
    if value is None or (isinstance(value, int) and not isinstance(value, bool)):
        return value
    msg = f"--{flag} must be a whole number, got {value!r}."
    raise ValueError(msg)


class InseeCLI:
    """This class reads INSEE's BDM time series (France) from the command line."""

    def __init__(
        self,
        lang: str = "en",
        log_level: str = "WARNING",
        log_file: str | None = None,
        requests_per_second: float | None = None,
        cache_dir: str | None = None,
        no_cache: bool = False,
    ) -> None:
        """
        This method captures options shared by every subcommand and sets up logging.

        Args:
            lang: Language of titles and names (``en`` or ``fr``).
            log_level: Console log threshold: ``DEBUG``, ``INFO``, ``WARNING``
                (default, quiet) or ``ERROR``. Log lines go to stderr, so
                command output on stdout stays clean.
            log_file: Append a full DEBUG log with timestamps to this file.
            requests_per_second: Request rate; default 30 a minute, the most
                INSEE allows. A slower rate is fine; a faster one is an error.
            cache_dir: Cache answers in this directory (off by default).
            no_cache: Do not use a cache, even with ``--cache-dir``.
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        # Stored privately so Fire does not expose them as their own subcommands.
        self._lang = str(lang)
        self._requests_per_second = requests_per_second
        self._cache_dir = cache_dir
        self._no_cache = no_cache

    def _client(self) -> InseeClient:
        """
        This method builds a client configured with the shared options.

        Returns:
            A new :class:`InseeClient`.
        """
        cache_dir: CacheDir = None
        if self._cache_dir and not self._no_cache:
            cache_dir = str(self._cache_dir)
        return InseeClient(
            lang=self._lang,
            requests_per_second=self._requests_per_second,
            cache_dir=cache_dir,
        )

    @staticmethod
    def _emit(frame: pd.DataFrame, out: str | None) -> str:
        """
        This method returns a frame as CSV text, or writes it to ``out``.

        Args:
            frame: The result frame.
            out: A destination path, or ``None`` for CSV text.

        Returns:
            The CSV text, or a status line naming the file written.
        """
        if out is None:
            # Python writes each "\n" as the system's line end, and Fire adds one
            # after the text.
            text = frame.to_csv(
                index=False, date_format="%Y-%m-%d", lineterminator="\n"
            )
            return str(text).removesuffix("\n")
        path = InseeClient.write(frame, resolve_out(out))
        return f"Wrote {len(frame)} rows to {path}"

    def series(  # ruff: ignore[too-many-parameters] - one flag per query option
        self,
        idbanks: str,
        *,
        start: str | None = None,
        end: str | None = None,
        first_n: int | None = None,
        last_n: int | None = None,
        wide: bool = False,
        tidy: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method fetches series by idbank.

        Args:
            idbanks: One or more idbanks, joined by ``,`` or ``+``.
            start: First period (``2020``, ``2020-Q2``, ``2020-06``).
            end: Last period, inclusive.
            first_n: The oldest N observations per series.
            last_n: The latest N observations per series.
            wide: One column per idbank.
            tidy: The tidy shape (date, idbank, title, value, unit).
            out: Write to this file (``.csv``, ``.xlsx``, ``.parquet``,
                ``.json``) instead of printing CSV.

        Returns:
            The observations as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.series(
                idbanks,
                start=start,
                end=end,
                first_n=_number(first_n, "first-n"),
                last_n=_number(last_n, "last-n"),
                wide=bool(wide),
                tidy=bool(tidy),
            )
        return self._emit(frame, out)

    def data(  # ruff: ignore[too-many-parameters] - one flag per query option
        self,
        flow: str,
        key: str = "all",
        *,
        start: str | None = None,
        end: str | None = None,
        first_n: int | None = None,
        last_n: int | None = None,
        wide: bool = False,
        tidy: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method fetches the series of a dataflow that match a key.

        Args:
            flow: The dataflow id (see ``dataflows``).
            key: One part per dimension, joined by dots (``T.CTTXC..FE.0.00-...``);
                empty parts are wildcards, ``+`` joins codes; ``all`` (default)
                for every series.
            start: First period.
            end: Last period, inclusive.
            first_n: The oldest N observations per series.
            last_n: The latest N observations per series.
            wide: One column per series key.
            tidy: The tidy shape (date, dimensions, value, unit).
            out: Write to this file instead of printing CSV.

        Returns:
            The observations as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.data(
                flow,
                key,
                start=start,
                end=end,
                first_n=_number(first_n, "first-n"),
                last_n=_number(last_n, "last-n"),
                wide=bool(wide),
                tidy=bool(tidy),
            )
        return self._emit(frame, out)

    def dataflows(self, search: str | None = None, out: str | None = None) -> str:
        """
        This method lists the BDM dataflows.

        Args:
            search: Keep the dataflows whose id or name contains this text.
            out: Write to this file instead of printing CSV.

        Returns:
            The dataflows as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.dataflows(search)
        return self._emit(frame, out)

    def dimensions(self, flow: str) -> str:
        """
        This method lists a dataflow's dimensions, in key order.

        Args:
            flow: The dataflow id.

        Returns:
            The dimensions as CSV text.
        """
        with self._client() as client:
            frame = client.dimensions(flow)
        return self._emit(frame, None)

    def codes(self, flow: str, dimension: str, out: str | None = None) -> str:
        """
        This method lists the codes of one dimension of a dataflow.

        Args:
            flow: The dataflow id.
            dimension: The dimension id (``REF_AREA``).
            out: Write to this file instead of printing CSV.

        Returns:
            The codes as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.codes(flow, dimension)
        return self._emit(frame, out)

    def codelist(self, codelist: str, out: str | None = None) -> str:
        """
        This method shows one of INSEE's code lists.

        Args:
            codelist: The list's id (``CL_PERIODICITE``).
            out: Write to this file instead of printing CSV.

        Returns:
            The codes as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.codelist(codelist)
        return self._emit(frame, out)

    def update_csv(self, path: str, idbanks: str | None = None) -> str:
        """
        This method creates or updates a tidy CSV of idbank series.

        Args:
            path: The CSV file.
            idbanks: The idbanks (``,`` or ``+`` between them); defaults to
                those already in the file.

        Returns:
            A status line with the number of rows added or revised.
        """
        with self._client() as client:
            changed = client.update_csv(path, idbanks)
        return f"Added or revised {len(changed)} observations in {path}"


# Fire reads these parameters as typed text (see _TEXT_PARAMS).
set_parse_fns(InseeCLI, dict.fromkeys(_TEXT_PARAMS, str))


def main(argv: list[str] | None = None) -> Any:
    """
    This function is the entry point for the ``insee`` console script.

    Args:
        argv: Optional argument list; defaults to ``sys.argv`` when ``None``.
            Passing a list lets tests drive the CLI without touching argv.

    Returns:
        Whatever the invoked subcommand returns (also printed by Fire).

    Raises:
        SystemExit: With code 1 after printing a concise message for an
            expected error (service failure, network failure, unknown idbank,
            invalid arguments, an output path that cannot be written).
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        InseeCLI,
        name="insee",
        logger=_log,
        expected=(InseeError, ValueError, requests.RequestException, OSError),
        argv=argv,
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """
    This function writes UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page
    (cp1252), so French titles piped to another program or redirected to a
    file arrive garbled. An interactive console is left alone: Python
    already writes Unicode to it. The original streams are changed, as
    colorama (imported with colorlog) wraps ``sys.stdout`` on Windows and
    writes through to them.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """
    This function runs the ``insee`` console script (and ``python -m insee``).

    The console-script wrapper passes the entry point's return value to
    ``sys.exit``, which would print a command's output a second time, to
    stderr, and exit with status 1. Fire has already printed it, so it is
    dropped here and a successful command exits 0. Piped output is UTF-8.
    """
    _utf8_pipes()
    main()
