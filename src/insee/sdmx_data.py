"""
This module provides SDMX-ML pieces INSEE needs that :mod:`wrapkit.sdmx` does not have yet.

INSEE's BDM service sends data only as SDMX-ML 2.1 (``StructureSpecificData``
by default, ``GenericData`` on request); it offers no SDMX-CSV, which is what
:func:`wrapkit.sdmx.typed_frame` reads. This module turns a
``StructureSpecificData`` message into the same typed long frame (``key``, the
dimensions, ``time_period``, ``date``, ``obs_value`` and the attributes, as
text under lower-case ids), so :func:`wrapkit.sdmx.to_tidy` and
:func:`wrapkit.sdmx.to_wide` work on it unchanged.

It also reads INSEE's bimonthly periods (``2024-B1`` is January and February
2024), which :func:`wrapkit.sdmx.period_start` does not know. Both are
candidates for wrapkit.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import contextlib  # For days that do not exist
import datetime as dt  # For the date type hints and checking days
import re  # For INSEE's period label patterns
from typing import TYPE_CHECKING  # For imports needed only by the type checker

import pandas as pd  # For building, dating and typing the long frame
from wrapkit import sdmx  # For wrapkit's SDMX columns and parsers

from insee.exceptions import InseeError  # For refusing other messages

if TYPE_CHECKING:
    import xml.etree.ElementTree as ET  # For the XML element type hints
    from collections.abc import Sequence  # For the sequence type hints

__all__ = [
    "OBS_ATTRIBUTES",
    "SERIES_ATTRIBUTES",
    "error_message",
    "parse_structure_specific",
    "period_bound",
    "period_start",
]

#: The series attributes INSEE sends, in the order the long frame keeps them
#: (any other attribute follows, sorted).
SERIES_ATTRIBUTES = (
    "IDBANK",
    "FREQ",
    "TITLE_FR",
    "TITLE_EN",
    "LAST_UPDATE",
    "UNIT_MEASURE",
    "UNIT_MULT",
    "REF_AREA",
    "DECIMALS",
    "BASE_PER",
)

#: The observation attributes INSEE sends, in the order the long frame keeps
#: them (any other attribute follows, sorted).
OBS_ATTRIBUTES = (
    "OBS_STATUS",
    "OBS_QUAL",
    "OBS_TYPE",
    "OBS_REV",
    "OBS_CONF",
    "DATE_JO",
)

# The source named in error messages.
_SOURCE = "INSEE"

# A bimonthly period: 2024-B1 (January-February) to 2024-B6.
_BIMONTH = re.compile(r"^(\d{4})-B([1-6])$")

# A month written the SDMX way, 2024-M06, which INSEE writes 2024-06.
_SDMX_MONTH = re.compile(r"^(\d{4})-M(0[1-9]|1[0-2])$")

# A day written another way than 2024-06-03: with its year first (20240603,
# 2024/06/03, 2024-06-03T00:00:00) or last (03/06/2024).
_YEAR_FIRST = re.compile(
    r"^(\d{4})([-/.]?)(\d{2})\2(\d{2})(?:[T ]\d{2}:\d{2}[\d:.]*)?$"
)
_YEAR_LAST = re.compile(r"^(\d{1,2})([-/.])(\d{1,2})\2(\d{4})$")

_PERIOD_HINT = "use 2024, 2024-S1, 2024-Q2, 2024-B3, 2024-06 or 2024-06-03."

# The longest error text kept. A 413 lists the smaller queries to send instead,
# and a large dataflow may need many.
_ERROR_LENGTH = 500

# The SDMX-ML message namespace (``mes:Error``).
_MESSAGE = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
_COMMON = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common"


# --------------------------------------------------------------------------- #
# Periods
# --------------------------------------------------------------------------- #
def period_start(label: object) -> pd.Timestamp | None:
    """
    This function returns the first day of an INSEE period label, or ``None``.

    Bimonthly labels are read here; every other label goes to
    :func:`wrapkit.sdmx.period_start`.

    Args:
        label: A label such as ``2024``, ``2024-S2``, ``2024-Q3``,
            ``2024-B4`` (July and August), ``2024-07`` or ``2024-07-01``.

    Returns:
        The period's first day, or ``None`` for anything else.
    """
    text = str(label).strip().upper()
    if m := _BIMONTH.match(text):
        return pd.Timestamp(dt.date(int(m[1]), 2 * int(m[2]) - 1, 1))
    return sdmx.period_start(text)


def _days(text: str) -> list[str]:
    """
    This function returns the days a text can mean, for days not written ``2024-06-03``.

    Args:
        text: The text, stripped and in upper case.

    Returns:
        The days in ISO form: one for ``20240603`` or ``13/06/2024``, two for
        ``03/06/2024`` (3 June or 6 March), none for anything else.
    """
    if m := _YEAR_FIRST.match(text):
        readings = [(m[1], m[3], m[4])]
    elif m := _YEAR_LAST.match(text):
        readings = [(m[4], m[3], m[1]), (m[4], m[1], m[3])]
    else:
        return []
    days = set()
    for year, month, day in readings:
        with contextlib.suppress(ValueError):  # no such day
            days.add(dt.date(int(year), int(month), int(day)).isoformat())
    return sorted(days)


def period_bound(value: str | dt.date | None, name: str, *, end: bool) -> str | None:
    """
    This function checks a ``start``/``end`` argument and returns INSEE's query value.

    INSEE takes years, half-years, quarters, months (``2024-06``) and dates.
    It refuses a bimonthly label as a bound, so one becomes its first month
    (for ``start``) or its last month (for ``end``); ``2024-M06`` becomes
    ``2024-06``. A day may be written in any way that has one reading
    (``20240603``, ``2024/06/03``, ``13/06/2024``).

    Args:
        value: A period label or a date, or ``None``.
        name: The argument name, for the error message.
        end: Whether this is the upper bound.

    Returns:
        The value to send as ``startPeriod``/``endPeriod``, or ``None``.

    Raises:
        ValueError: If the value is not a period, or is a day with two
            readings (``03/06/2024``).
    """
    if value is None or isinstance(value, dt.date):
        return sdmx.period_bound(value, name)
    text = str(value).strip().upper()
    if m := _BIMONTH.match(text):
        month = 2 * int(m[2]) - (0 if end else 1)
        return f"{m[1]}-{month:02d}"
    if m := _SDMX_MONTH.match(text):
        return f"{m[1]}-{m[2]}"
    if sdmx.period_start(text) is None:
        days = _days(text)
        if len(days) == 1:
            return days[0]
        if days:
            msg = f"{name}={value!r} can mean {' or '.join(days)}; write the one you mean."
            raise ValueError(msg)
        msg = f"{name}={value!r} is not a period; {_PERIOD_HINT}"
        raise ValueError(msg)
    return text


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #
def _local(tag: str) -> str:
    """
    This function returns an element tag without its namespace.

    Args:
        tag: ``{namespace}Name`` or ``Name``.

    Returns:
        ``Name``.
    """
    return tag.rsplit("}", 1)[-1]


def error_message(text: str) -> tuple[str, str] | None:
    """
    This function reads an SDMX ``mes:Error`` message.

    A message can hold several texts: a query that is too large (code 510)
    gets the smaller queries that split it, one path in each. They are joined
    in order, up to 500 characters; none is cut in the middle, except a first
    one longer than that.

    Args:
        text: An answer body.

    Returns:
        The error's code and text (``("100", "Aucun résultat ...")``), or
        ``None`` when the body is not an SDMX error message.
    """
    if "ErrorMessage" not in text:
        return None
    try:
        root = sdmx.parse_xml(text, source=_SOURCE, error=InseeError)
    except InseeError:
        return None
    found = root.find(f"{{{_MESSAGE}}}ErrorMessage")
    if found is None:
        return None
    parts = [" ".join((t.text or "").split()) for t in found.iter(f"{{{_COMMON}}}Text")]
    parts = [part for part in parts if part]
    detail = ""
    for i, part in enumerate(parts):
        joined = f"{detail} {part}".strip()
        if len(joined) > _ERROR_LENGTH:
            detail = detail or f"{part[:_ERROR_LENGTH]}..."
            if left := len(parts) - max(i, 1):
                detail += f" (and {left} more)"
            break
        detail = joined
    return found.get("code", ""), detail


def _ordered(names: set[str], first: Sequence[str]) -> list[str]:
    """
    This function orders attribute ids: the known ones as listed, then the rest sorted.

    Args:
        names: The attribute ids found.
        first: The known ids, in order.

    Returns:
        The ids in column order.
    """
    known = [n for n in first if n in names]
    return known + sorted(names - set(first))


def parse_structure_specific(
    text: str, dimensions: Sequence[str]
) -> tuple[pd.DataFrame, list[str]]:
    """
    This function builds the typed long frame from a ``StructureSpecificData`` message.

    Each ``Series`` element carries its dimensions and series attributes as
    XML attributes; each ``Obs`` child its ``TIME_PERIOD``, ``OBS_VALUE`` and
    observation attributes. INSEE writes a missing value as ``NaN`` and lists
    observations newest first; the frame is sorted by key, then date.

    Args:
        text: The message.
        dimensions: The key's dimension ids, in key order (``["IDBANK"]`` for
            the idbank query, the data structure's dimensions for a
            dataflow). Their codes joined by dots make the ``key``.

    Returns:
        The frame (empty, without columns, when no series has an
        observation) and its dimension columns, in key order.

    Raises:
        InseeError: If the text is not a ``StructureSpecificData`` message.
    """
    root = sdmx.parse_xml(text, source=_SOURCE, error=InseeError)
    if _local(root.tag) != "StructureSpecificData":
        msg = (
            "Unexpected answer from INSEE (not a StructureSpecificData message): "
            f"{text[:200]!r}"
        )
        raise InseeError(msg)
    dims = [d.upper() for d in dimensions]
    series = [el for el in root.iter() if _local(el.tag) == "Series"]
    rows = _rows(series, dims)
    columns = [d.lower() for d in dims]
    if not rows:
        return pd.DataFrame(), columns
    series_attrs = {k for el in series for k in el.attrib} - set(dims)
    obs_attrs = {
        k for el in series for obs in _observations(el) for k in obs.attrib
    } - {"TIME_PERIOD", "OBS_VALUE"}
    order = [
        *dims,
        "TIME_PERIOD",
        "OBS_VALUE",
        *_ordered(series_attrs, SERIES_ATTRIBUTES),
        *_ordered(obs_attrs, OBS_ATTRIBUTES),
    ]
    frame = pd.DataFrame(rows, columns=order).astype("object")
    frame.columns = pd.Index([c.lower() for c in order])
    frame.insert(0, sdmx.KEY, frame[columns].fillna("").agg(".".join, axis=1))
    return _with_dates(frame), columns


def _observations(series: ET.Element) -> list[ET.Element]:
    """
    This function returns a series element's observations.

    Args:
        series: A ``Series`` element.

    Returns:
        Its ``Obs`` children.
    """
    return [el for el in series if _local(el.tag) == "Obs"]


def _rows(series: list[ET.Element], dims: Sequence[str]) -> list[dict[str, str]]:
    """
    This function flattens series elements into one row per observation.

    Args:
        series: The ``Series`` elements.
        dims: The dimension ids (upper case).

    Returns:
        One mapping per observation: the series' XML attributes, then the
        observation's (an observation attribute wins on a clash).
    """
    rows: list[dict[str, str]] = []
    for el in series:
        head = dict(el.attrib)
        for d in dims:
            head.setdefault(d, "")
        rows.extend({**head, **obs.attrib} for obs in _observations(el))
    return rows


def _with_dates(frame: pd.DataFrame) -> pd.DataFrame:
    """
    This function adds ``date`` after ``time_period``, types ``obs_value`` and sorts.

    :func:`wrapkit.sdmx.with_dates` does the same with wrapkit's period
    reader, which gives no date for a bimonthly label.

    Args:
        frame: Rows with ``key``, ``time_period`` and ``obs_value`` as text.

    Returns:
        A copy with ``date`` (the period's first day), ``obs_value`` as float
        (``NaN`` for INSEE's missing values), sorted by key then date.
    """
    out = frame.copy()
    labels = out[sdmx.PERIOD].astype(str)
    starts = {label: period_start(label) for label in labels.unique()}
    dates = pd.to_datetime(labels.map(starts)).astype("datetime64[ns]")
    out.insert(list(out.columns).index(sdmx.PERIOD) + 1, sdmx.DATE, dates)
    out[sdmx.VALUE] = pd.to_numeric(out[sdmx.VALUE], errors="coerce").astype("float64")
    return out.sort_values([sdmx.KEY, sdmx.DATE], kind="stable").reset_index(drop=True)
