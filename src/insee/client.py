"""
This module provides the HTTP client for INSEE's BDM time series (the SDMX 2.1 web service).

The public entry point is :class:`InseeClient`. It wraps the service under
``https://api.insee.fr/series/BDM``: series by idbank
(``data/SERIES_BDM/{idbanks}``), data of a dataflow by key
(``data/{dataflow}/{key}``), the dataflow list (``dataflow/FR1/all``), a
dataflow's structure and its code lists, and returns pandas (or polars)
DataFrames.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import contextlib  # For series INSEE no longer knows
import re  # For the idbank, challenge and count patterns
from collections.abc import Mapping  # For keys given as dimension mappings
from pathlib import Path  # For the output and CSV paths
from typing import (
    TYPE_CHECKING,  # For type-only imports
    Any,  # For untyped JSON-like values
    Literal,  # For the shape options
    overload,  # For the typed fetch overloads
    override,  # For marking BaseClient hook overrides
)
from urllib.parse import (
    quote,  # For encoding path parts
    urlencode,  # For encoding the logged query
    urlsplit,  # For the host in throttle keys and errors
)

import pandas as pd  # For building and reshaping DataFrames
from wrapkit import sdmx  # For wrapkit's SDMX structure and key helpers
from wrapkit.client import BaseClient  # For the shared HTTP client base
from wrapkit.frames import as_polars as _to_polars  # For converting results to polars
from wrapkit.frames import empty_tidy  # For the empty tidy frame
from wrapkit.http import (
    RateLimit,  # For the request limit
    RetryPolicy,  # For the retry rules
)
from wrapkit.incremental import (
    SchemaChangeError,  # For stored files of another shape
    read_existing,  # For reading a prior extract
    update_frame,  # For updating a CSV in place
)
from wrapkit.io import write_frame  # For writing frames to files
from wrapkit.log import package_logger  # For the package logger

from insee.exceptions import (
    BotChallengeError,  # For challenge pages instead of data
    InseeError,  # For the client's error class
    InseeHTTPError,  # For refused requests
    RequestTooLargeError,  # For queries that match too many series
    SeriesNotFoundError,  # For idbanks INSEE does not know
)
from insee.sdmx_data import (
    error_message,  # For error messages
    parse_structure_specific,  # For parsing data messages
    period_bound,  # For period bounds
)

if TYPE_CHECKING:
    import datetime as dt  # For the date type hints
    import xml.etree.ElementTree as ET  # For the XML element type hint
    from collections.abc import Iterable, Sequence  # For the lists of idbanks

    import polars as pl  # For the polars DataFrame type hint
    import requests  # For the session and response type hints
    from wrapkit.cache import CacheDir  # For the cache folder type hint

DEFAULT_BASE_URL = "https://api.insee.fr/series/BDM"
DEFAULT_TIMEOUT = 60.0
# Cached answers (only when a cache is asked for) stay fresh for six hours.
DEFAULT_CACHE_TTL = 6 * 3600.0

#: INSEE's SDMX agency id; every BDM dataflow belongs to it.
AGENCY = "FR1"

#: The dataflow behind the idbank query.
SERIES_FLOW = "SERIES_BDM"

#: The most idbanks INSEE serves in one request; longer lists are split.
MAX_IDBANKS = 400

#: The languages of titles and names: English or French.
LANGUAGES = ("en", "fr")

# Their names, for messages.
_LANGUAGE_NAMES = {"en": "English", "fr": "French"}

#: The dimension columns of the tidy shape of :meth:`InseeClient.series`.
SERIES_TIDY_DIMS = ("idbank", "title")

# What identifies a row of a stored CSV, and its order. The title is a label: it
# follows the client's language and changes when INSEE renames a series.
_STORED_KEY = ("idbank", "date")

#: Where INSEE states the limit: the BDM API's terms of use (CGU, section 4)
#: on its API portal.
TERMS_URL = (
    "https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552"
)

# INSEE's terms of use (CGU, section 4, last changed 14 May 2020, read
# 2026-12-11): "30 interrogations par minute, indépendamment du volume
# réceptionné". The keyless gateway plan allows 100 a minute, but the terms
# are the stricter rule and the one followed. Every client of the same host
# shares this budget in the process.
RATE_LIMIT = RateLimit(
    per_minute=30,
    source=f"INSEE BDM API terms of use, section 4 ({TERMS_URL}, read 2026-12-11)",
)

# Retries for transient failures (429, gateway errors, dropped connections).
# A 500 is not retried: INSEE answers 500 to a data query on an unknown
# dataflow, every time.
RETRY_POLICY = RetryPolicy(statuses=frozenset({429, 502, 503, 504}))

# Content negotiation (INSEE's user guide, June 2020). The data format is the
# service's default too; it offers no SDMX-CSV.
_DATA_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"

# The package logger. As a library it only emits records; its NullHandler keeps
# them silent until an application (or the CLI) attaches a handler. The
# service is keyless, so there is nothing to redact.
_log = package_logger("insee")

# An idbank: nine digits.
_IDBANK = re.compile(r"^\d{1,9}$")

# A separator between idbanks in a string: "+", "," or blanks.
_IDBANK_SEP = re.compile(r"[+,\s]+")

# A stored idbank that another program took for a number: 1763852, 1763852.0.
_NUMBER = re.compile(r"^(\d{1,9})(?:\.0*)?$")

# At most this many idbanks (or columns) are named in a message.
_SHOWN = 20

# The SDMX error code of "no results" (HTTP 404).
_NO_RESULTS = "100"

# HTTP statuses with a meaning of their own.
_NOT_FOUND = 404
_TOO_LARGE = 413
_TOO_MANY = 429
_SERVER_ERROR = 500

# Words of a challenge page (a CAPTCHA or bot check) instead of data.
_CHALLENGE = re.compile(
    r"captcha|challenge|are you a robot|bot detection", re.IGNORECASE
)

# SDMX-ML structure namespaces, for what wrapkit.sdmx does not read: the
# French names, the dataflows' annotations and a code list on its own.
_STR = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure"
_COM = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common"
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

# "Nombre de séries : 197": the dataflow annotation with the series count.
_SERIES_COUNT = re.compile(r"(\d[\d\s]*)\s*$")

#: A key argument: a key string, a mapping of dimension to codes, or None.
type KeySpec = str | Mapping[str, Any] | None


class InseeClient(BaseClient):
    """
    This class is a thin, typed wrapper over INSEE's BDM SDMX web service.

    The session, the User-Agent, the timeout, the throttle, the retries and
    the opt-in cache come from :class:`wrapkit.client.BaseClient`.

    Example:
        >>> client = InseeClient()
        >>> df = client.series("001763852", last_n=12)
        >>> df[["idbank", "time_period", "obs_value"]].head(2)  # doctest: +SKIP

    The client can be used as a context manager to close its HTTP session::

        with InseeClient(lang="fr") as client:
            flows = client.dataflows("chômage")
    """

    distribution = "insee-client"
    project_url = "https://github.com/hmorao95/insee-client"
    default_base_url = DEFAULT_BASE_URL
    default_timeout = DEFAULT_TIMEOUT
    rate_limit = RATE_LIMIT
    retry_policy = RETRY_POLICY
    logger = _log
    error_class = InseeError
    default_cache_ttl = DEFAULT_CACHE_TTL
    # The client's User-Agent is sent even through a caller's session.
    force_user_agent = True

    def __init__(  # ruff: ignore[too-many-parameters] - keyword-only configuration
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        lang: str = "en",
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        requests_per_second: float | None = None,
        cache_dir: CacheDir = None,
        cache_ttl: float = DEFAULT_CACHE_TTL,
    ) -> None:
        """
        This method configures the client.

        Args:
            base_url: Root URL of the web service.
            lang: Language of series titles and of the names of dataflows,
                dimensions and codes, ``"en"`` (default) or ``"fr"``. A name
                INSEE does not give in that language comes in the other.
            timeout: Per-request timeout in seconds.
            session: An existing :class:`requests.Session` to reuse. When
                omitted, the client creates and owns one.
            requests_per_second: Request rate. ``None`` (default) or ``0``
                means :data:`RATE_LIMIT`, 30 requests a minute; a slower rate
                is allowed. Every client of the same host shares one budget.
            cache_dir: Directory of an on-disk answer cache. Off by default
                (``None``): every call asks the service. Pass a folder, or
                :data:`wrapkit.cache.DEFAULT_CACHE_DIR` for ``~/.cache/insee``.
            cache_ttl: Seconds a cached answer stays fresh (six hours by
                default).

        Raises:
            ValueError: If ``lang`` is not ``"en"`` or ``"fr"``.
            RateLimitError: If ``requests_per_second`` is faster than
                :data:`RATE_LIMIT` (``wrapkit.http.RateLimitError``).
        """  # ruff: ignore[extraneous-docstring-exception] - RateLimitError propagates from wrapkit Throttle
        language = str(lang).strip().lower()
        if language not in LANGUAGES:
            msg = f"lang must be one of {', '.join(LANGUAGES)}, got {lang!r}."
            raise ValueError(msg)
        self.lang = language
        # BaseClient owns the session (closed by close() and ``with`` when it
        # created it), the User-Agent, the cache and the throttle: one per
        # host, shared by every client in the process, gating every network
        # request (retries included, cache hits excluded).
        super().__init__(
            # The base_url attribute is kept without a trailing slash.
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            session=session,
            requests_per_second=requests_per_second,
            cache_dir=cache_dir,
            cache_ttl=cache_ttl,
        )
        # In-memory memos, per client: the dataflow list and the structures.
        self._flows: pd.DataFrame | None = None
        self._structures: dict[tuple[str, bool], sdmx.Structure] = {}

    @override
    def _repr_fields(self) -> dict[str, object]:
        """
        This method shows the language and the timeout in ``repr``.

        Returns:
            ``lang``, then BaseClient's fields (``timeout``).
        """
        return {"lang": self.lang, **super()._repr_fields()}

    @override
    def _throttle_key(self) -> str | None:
        """
        This method shares the throttle by the base URL's host and port.

        Returns:
            The base URL's ``host[:port]``, or the base URL itself when it
            has none.
        """
        return urlsplit(self.base_url).netloc or self.base_url

    # -- low-level ---------------------------------------------------------

    @override
    def _announce(
        self,
        method: str,
        label: str,
        pairs: list[tuple[str, Any]],
        body: object = None,
    ) -> None:
        """
        This method logs a request at DEBUG with its URL-encoded query (the API is keyless).

        Args:
            method: The HTTP method.
            label: The path under the base URL.
            pairs: The query parameters.
            body: The request body (none: every request is a GET).
        """
        del body
        self.logger.debug("%s %s %s", method, label, urlencode(pairs))

    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """
        This method turns a challenge page, a refused request or a non-XML body into an error.

        INSEE's "no results" answer (HTTP 404, SDMX code 100) passes: whether
        it is an error depends on the call (see :meth:`_get`).

        Args:
            resp: The answer, decoded as UTF-8.
            label: The path under the base URL.

        Raises:
            BotChallengeError: If the answer is a challenge page.
            InseeError: If a success answer is not XML.
        """  # ruff: ignore[extraneous-docstring-exception] - also raised by _raise_for_error
        del label
        text = resp.text.lstrip("\ufeff")
        _check_challenge(resp, text)
        if not resp.ok:
            found = error_message(text)
            if (
                resp.status_code == _NOT_FOUND
                and found is not None
                and found[0] == _NO_RESULTS
            ):
                return
            _raise_for_error(resp, found, text)
        if not text.lstrip().startswith("<"):
            msg = (
                f"INSEE answered {resp.url} with a body that is not XML: {text[:200]!r}"
            )
            raise InseeError(msg)

    @override
    def _cacheable(self, resp: requests.Response) -> bool:
        """
        This method keeps only successful answers: "no results" is asked again next time.

        Args:
            resp: An answer that passed :meth:`_check`.

        Returns:
            Whether the status is a success.
        """
        return resp.ok

    def _get(
        self,
        path: str,
        params: list[tuple[str, str]] | None = None,
        *,
        accept: str | None = None,
        missing_ok: bool = False,
    ) -> str | None:
        """
        This method performs a GET request (or reads the cache) and returns the body.

        Args:
            path: The path under the base URL (``data/SERIES_BDM/001763852``).
            params: The query parameters, in order.
            accept: The ``Accept`` header, if any.
            missing_ok: Return ``None`` for INSEE's "no results" answer (HTTP
                404, SDMX code 100) instead of raising.

        Returns:
            The body as text, or ``None`` for no results with ``missing_ok``.

        Raises:
            BotChallengeError: If the answer is a challenge page.
            InseeError: If a success answer is not XML.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _check and _raise_for_error
        query = list(params or [])
        # INSEE declares UTF-8; BaseClient pins it (response_encoding) so
        # accents never depend on guessing.
        response = self._send(
            "GET",
            path,
            params=query,
            headers={"Accept": accept} if accept else None,
            label=path,
            cache=True,
        )
        text = response.text.lstrip("\ufeff")
        if not response.ok:
            # Only INSEE's "no results" gets past _check.
            if missing_ok:
                _log.debug("No results for %s", path)
                return None
            _raise_for_error(response, error_message(text), text)
        return text

    # -- catalogue ---------------------------------------------------------

    def dataflows(self, search: str | None = None) -> pd.DataFrame:
        """
        This method lists the BDM dataflows (thematic groups of series).

        The list (about 230 dataflows) is fetched once per client.

        Args:
            search: Keep the dataflows whose id or name (English or French)
                contains this text, ignoring case.

        Returns:
            Columns ``flow``, ``name`` (in the client's language),
            ``name_en``, ``name_fr``, ``series`` (the number of series, from
            INSEE's annotation; ``<NA>`` when absent), ``url`` (the page on
            insee.fr), ``agency``, ``version`` and ``structure`` (the data
            structure's id), sorted by flow.
        """
        if self._flows is None:
            text = self._get(f"dataflow/{AGENCY}/all")
            self._flows = _parse_dataflows(str(text), self.lang)
            _log.info("Fetched %d dataflows", len(self._flows))
        flows = self._flows
        if search:
            needle = search.strip().lower()
            hay = flows["flow"] + " " + flows["name_en"] + " " + flows["name_fr"]
            flows = flows[hay.str.lower().str.contains(needle, regex=False).to_numpy()]
        return flows.reset_index(drop=True)

    def structure(self, flow: str, *, codes: bool = False) -> sdmx.Structure:
        """
        This method fetches a dataflow's structure (once per client).

        Without ``codes`` one small request brings the dataflow and its data
        structure: the dimensions in key order and the attributes. With
        ``codes`` the request also brings the concept names and the code lists
        (the whole lists, so it can reach half a megabyte). INSEE leaves out
        a few lists shared by every dataflow (``CL_PERIODICITE`` for
        ``FREQ``, ``CL_ZONE_GEO`` for ``REF_AREA``, ``CL_UNITE`` for
        ``UNIT_MEASURE``); :meth:`codes` fetches those on their own. Names
        are in the client's language. INSEE sends no content constraint, so
        ``availability`` is ``None``.

        Args:
            flow: The dataflow id (``CHOMAGE-TRIM-NATIONAL``), or
                ``FR1,ID`` / ``FR1,ID,1.0``.
            codes: Also fetch the concept names and code lists.

        Returns:
            The parsed structure (:class:`wrapkit.sdmx.Structure`).
        """
        ref = _flow_ref(flow)
        memo = (ref.id, codes)
        if memo in self._structures:
            return self._structures[memo]
        if not codes and (ref.id, True) in self._structures:
            return self._structures[ref.id, True]
        references = "all" if codes else "datastructure"
        text = self._get(
            f"dataflow/{AGENCY}/{quote(ref.id, safe='')}", [("references", references)]
        )
        parsed = sdmx.parse_structure_xml(
            str(text), ref, source="INSEE", error=InseeError
        )
        if self.lang == "fr":
            parsed = _in_french(parsed, str(text))
        self._structures[memo] = parsed
        return parsed

    def dimensions(self, flow: str) -> pd.DataFrame:
        """
        This method lists a dataflow's dimensions, in key order.

        Args:
            flow: The dataflow id.

        Returns:
            Columns ``position`` (1 for the first part of a key), ``dimension``
            (the id), ``name`` (the concept's name, in the client's language)
            and ``codelist`` (the code list's id).
        """
        structure = self.structure(flow, codes=True)
        rows = [
            {
                "position": i,
                "dimension": d.id,
                "name": sdmx.concept_name(structure, d),
                "codelist": d.codelist[1] if d.codelist else "",
            }
            for i, d in enumerate(structure.dimensions, start=1)
        ]
        return pd.DataFrame(rows, columns=["position", "dimension", "name", "codelist"])

    def codes(self, flow: str, dimension: str) -> pd.DataFrame:
        """
        This method lists the codes a dimension of a dataflow can take.

        The code lists are whole: a code may have no data in this dataflow.

        Args:
            flow: The dataflow id.
            dimension: The dimension id, in any case (``ref_area``).

        Returns:
            Columns ``code`` and ``name`` (in the client's language).

        Raises:
            ValueError: If the dataflow has no such dimension.
        """
        structure = self.structure(flow, codes=True)
        wanted = dimension.strip().upper()
        found = [d for d in structure.dimensions if d.id.upper() == wanted]
        if not found:
            names = ", ".join(d.id for d in structure.dimensions)
            msg = f"{structure.flow.id} has no dimension {dimension!r}; its dimensions are {names}."
            raise ValueError(msg)
        component = found[0]
        if component.codelist is None:
            return pd.DataFrame(columns=["code", "name"])
        if component.codelist in structure.codelists:
            items = structure.codelists[component.codelist]
            return pd.DataFrame(
                {"code": list(items), "name": list(items.values())},
                columns=["code", "name"],
            )
        frame = self.codelist(component.codelist[1])
        return frame[["code", "name"]]

    def codelist(self, codelist: str) -> pd.DataFrame:
        """
        This method fetches one of INSEE's code lists (``codelist/FR1/{id}``).

        Args:
            codelist: The list's id, such as ``CL_PERIODICITE``.

        Returns:
            Columns ``code``, ``name`` (in the client's language),
            ``name_en`` and ``name_fr``.
        """
        text = self._get(f"codelist/{AGENCY}/{quote(codelist.strip(), safe='')}")
        return _parse_codelist(str(text), self.lang)

    # -- data --------------------------------------------------------------

    @overload
    def series(
        self,
        idbanks: str | int | Iterable[str | int],
        start: str | dt.date | None = ...,
        end: str | dt.date | None = ...,
        *,
        first_n: int | None = ...,
        last_n: int | None = ...,
        wide: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def series(
        self,
        idbanks: str | int | Iterable[str | int],
        start: str | dt.date | None = ...,
        end: str | dt.date | None = ...,
        *,
        first_n: int | None = ...,
        last_n: int | None = ...,
        wide: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def series(  # ruff: ignore[too-many-parameters] - the query options, keyword-only
        self,
        idbanks: str | int | Iterable[str | int],
        start: str | dt.date | None = None,
        end: str | dt.date | None = None,
        *,
        first_n: int | None = None,
        last_n: int | None = None,
        wide: bool = False,
        tidy: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method fetches series by their idbanks (``data/SERIES_BDM/...``).

        This is the usual way to read the BDM: find the idbanks on insee.fr,
        then ask for them, from any dataflow at once. INSEE serves at most
        400 idbanks a request; a longer list is split, one request per 400.

        The default (long) frame has one row per series and observation:
        ``key`` and ``idbank``, the raw ``time_period`` (``2024``,
        ``2024-S1``, ``2024-Q1``, ``2024-B1``, ``2024-01``), ``date`` (the
        period's first day), ``obs_value`` (float; NaN where INSEE has no
        value), then the series attributes (``freq``, ``title_fr``,
        ``title_en``, ``last_update``, ``unit_measure``, ``unit_mult``,
        ``ref_area``, ``decimals``, ``base_per`` when sent) and the
        observation attributes (``obs_status``, ``obs_qual``, ``obs_type``,
        and ``obs_rev``, ``obs_conf``, ``date_jo`` when sent), as text.
        Rows are sorted by idbank, then date.

        ``tidy=True`` returns the shape shared with the other wrappers:
        ``date``, ``idbank``, ``title`` (in the client's language),
        ``value`` and ``unit`` (``UNIT_MEASURE``, with ``UNIT_MULT`` folded
        in). ``wide=True`` gives ``date`` plus one column per idbank.

        Unknown idbanks are left out by INSEE without an error; the client
        logs a warning naming them, and raises when none is known.

        Args:
            idbanks: One idbank, several joined by ``+`` or ``,``, or a list.
                An idbank is nine digits; a shorter number (from a
                spreadsheet that dropped the leading zeros) is padded.
            start: First period (``2020``, ``2020-Q2``, ``2020-06``, a date).
            end: Last period, inclusive.
            first_n: At most this many observations per series, the oldest.
            last_n: At most this many observations per series, the latest.
            wide: Return one column per idbank.
            tidy: Return the tidy long shape.
            as_polars: Return a polars DataFrame (needs the ``polars`` extra).

        Returns:
            The observations.

        Raises:
            ValueError: If an argument is invalid, or both ``wide`` and
                ``tidy`` are asked for.
            SeriesNotFoundError: If INSEE knows none of the idbanks.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by the argument helpers
        _check_shape(wide=wide, tidy=tidy)
        wanted = _normalise_idbanks(idbanks)
        params = _query(start, end, first_n, last_n)
        frames: list[pd.DataFrame] = []
        for i in range(0, len(wanted), MAX_IDBANKS):
            chunk = wanted[i : i + MAX_IDBANKS]
            text = self._get(
                f"data/{SERIES_FLOW}/{'+'.join(chunk)}",
                params,
                accept=_DATA_ACCEPT,
                missing_ok=True,
            )
            if text is not None:
                part, _ = parse_structure_specific(text, ["IDBANK"])
                if not part.empty:
                    frames.append(part)
        long = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if len(frames) > 1:
            # The parser sorts each answer; the answers follow the order asked for.
            long = long.sort_values(
                [sdmx.KEY, sdmx.DATE], kind="stable", ignore_index=True
            )
        found = set(long["idbank"]) if not long.empty else set()
        missing = [b for b in wanted if b not in found]
        if missing and len(missing) == len(wanted) and not (start or end):
            raise SeriesNotFoundError(missing)
        if missing:
            _log.warning(
                "INSEE sent no observations for %d idbank(s): %s",
                len(missing),
                _shown(missing),
            )
        _log.info(
            "Fetched %d observations for %d series",
            len(long),
            len(wanted) - len(missing),
        )
        if tidy:
            out = self._series_tidy(long)
        elif wide:
            out = sdmx.to_wide(long)
        else:
            out = long
        return _to_polars(out, "insee-client") if as_polars else out

    def _series_tidy(self, long: pd.DataFrame) -> pd.DataFrame:
        """
        This method reshapes an idbank long frame to the tidy shape.

        Args:
            long: The long frame of :meth:`series`.

        Returns:
            ``date``, ``idbank``, ``title``, ``value``, ``unit``.
        """
        if long.empty:
            return empty_tidy(SERIES_TIDY_DIMS)
        title = f"title_{self.lang}"
        # Every INSEE series has both titles; a missing column stays blank.
        titles = (
            long[title]
            if title in long.columns
            else pd.Series(pd.NA, index=long.index, dtype="object")
        )
        titled = long.assign(title=titles)
        return sdmx.to_tidy(titled, dims=SERIES_TIDY_DIMS)

    @overload
    def data(
        self,
        flow: str,
        key: KeySpec = ...,
        start: str | dt.date | None = ...,
        end: str | dt.date | None = ...,
        *,
        first_n: int | None = ...,
        last_n: int | None = ...,
        wide: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def data(
        self,
        flow: str,
        key: KeySpec = ...,
        start: str | dt.date | None = ...,
        end: str | dt.date | None = ...,
        *,
        first_n: int | None = ...,
        last_n: int | None = ...,
        wide: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def data(  # ruff: ignore[too-many-parameters] - the query options, keyword-only
        self,
        flow: str,
        key: KeySpec = None,
        start: str | dt.date | None = None,
        end: str | dt.date | None = None,
        *,
        first_n: int | None = None,
        last_n: int | None = None,
        wide: bool = False,
        tidy: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method fetches the series of a dataflow that match a key (``data/{flow}/{key}``).

        The dataflow's structure (one small request, the first time a client
        sees the dataflow) gives the dimensions in key order. The long frame
        has ``key`` (the dimension codes joined by dots), one column per
        dimension, ``time_period``, ``date``, ``obs_value`` and the
        attributes, ``idbank`` among them (see :meth:`series`). ``tidy=True``
        gives ``date``, the dimensions, ``value`` and ``unit``; ``wide=True``
        one column per key. A key that matches nothing gives an empty frame.

        INSEE serves at most a few thousand series a request; a larger query
        raises :class:`~insee.exceptions.RequestTooLargeError`: narrow the
        key, or use the smaller queries INSEE suggests in the message.

        Args:
            flow: The dataflow id (``CHOMAGE-TRIM-NATIONAL``); see
                :meth:`dataflows`.
            key: A key string (``T.CTTXC..FE.0.00-...``: one part per
                dimension, empty for any, ``+`` between codes), a mapping of
                dimension to codes (``{"freq": "T", "indicateur": "CTTXC",
                "ref_area": "FE"}``; dimensions left out are wildcards), or
                ``None`` for every series of the dataflow.
            start: First period.
            end: Last period, inclusive.
            first_n: At most this many observations per series, the oldest.
            last_n: At most this many observations per series, the latest.
            wide: Return one column per key.
            tidy: Return the tidy long shape.
            as_polars: Return a polars DataFrame (needs the ``polars`` extra).

        Returns:
            The observations.

        Raises:
            ValueError: If an argument is invalid (a mapping naming an unknown
                dimension, a key with the wrong number of parts), or both
                ``wide`` and ``tidy`` are asked for.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by the argument helpers
        _check_shape(wide=wide, tidy=tidy)
        ref = _flow_ref(flow)
        structure = self.structure(ref.text())
        dims = [d.id for d in structure.dimensions]
        key_text = self._key(dims, key, ref.id)
        params = _query(start, end, first_n, last_n)
        text = self._get(
            f"data/{quote(ref.id, safe='')}/{key_text}",
            params,
            accept=_DATA_ACCEPT,
            missing_ok=True,
        )
        if text is None:
            long, columns = pd.DataFrame(), [d.lower() for d in dims]
        else:
            long, columns = parse_structure_specific(text, dims)
        _log.info("Fetched %d observations of %s (key %s)", len(long), ref.id, key_text)
        if tidy:
            out = sdmx.to_tidy(long, dims=columns)
        elif wide:
            out = sdmx.to_wide(long)
        else:
            out = long
        return _to_polars(out, "insee-client") if as_polars else out

    @staticmethod
    def _key(dims: list[str], key: KeySpec, flow: str) -> str:
        """
        This method turns a key argument into the key of the request path.

        Args:
            dims: The dimension ids, in key order.
            key: The key argument of :meth:`data`.
            flow: The dataflow id, for the error message.

        Returns:
            The key text (``all`` for every series).

        Raises:
            ValueError: If the key is malformed or has the wrong number of
                parts.
        """
        if isinstance(key, Mapping):
            return sdmx.build_key(dims, key)
        text = sdmx.key_text(
            "" if key is None else str(key), example="T.CTTXC..FE.0.00-..."
        )
        if text != "all" and len(parts := text.split(".")) != len(dims):
            msg = (
                f"The key {text!r} has {len(parts)} part(s); {flow} has "
                f"{len(dims)} dimensions: {'.'.join(dims)}."
            )
            raise ValueError(msg)
        return text

    # -- files -------------------------------------------------------------

    @staticmethod
    def write(frame: pd.DataFrame, path: str | Path) -> Path:
        """
        This method writes a frame to CSV, Excel, Parquet or JSON, by extension.

        Args:
            frame: A frame from :meth:`series`, :meth:`data` or
                :meth:`dataflows`.
            path: The destination (``.csv``, ``.xlsx``, ``.parquet``,
                ``.json``); its folder must exist.

        Returns:
            The path written.
        """
        written = write_frame(frame, path)
        _log.info("Wrote %d rows to %s", len(frame), written)
        return written

    def update_csv(
        self,
        path: str | Path,
        idbanks: str | int | Iterable[str | int] | None = None,
    ) -> pd.DataFrame:
        """
        This method keeps a tidy CSV of idbank series up to date.

        The first run (file missing) writes the series in the tidy shape of
        :meth:`series`. Later runs fetch the series again (one request per
        400 idbanks), add new periods and overwrite values INSEE has revised;
        series not yet in the file are added. The file is left untouched when
        nothing changed. The update is wrapkit's ``update_frame``: the file is
        sorted by idbank and date and has the same bytes on every run.

        The titles are those INSEE has now, in the client's language. When one
        differs from the file's (another ``lang``, or a series INSEE has
        renamed), every stored row takes its current title, the series not
        asked for included (one more request per 400 of them), and one warning
        is logged. A new title is not a revision: only new and changed values
        are returned.

        A stored file that cannot be updated is refused before any request
        and left as it is: one with other columns raises
        ``wrapkit.incremental.SchemaChangeError`` (a ``ValueError``), and one
        whose idbanks lost their leading zeros, because a spreadsheet or
        pandas read them as numbers and saved them, a ``ValueError`` that
        says how to put them back.

        Args:
            path: The CSV to create or update.
            idbanks: The series; required on the first run, otherwise read
                from the file when ``None``.

        Returns:
            The rows added or revised (empty when no value changed).

        Raises:
            ValueError: If no idbanks are given and the file holds none, or if
                its idbanks or dates were rewritten by another program.
            SchemaChangeError: If the file has other columns than the tidy
                shape.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _check_stored
        csv_path = Path(path)
        # A missing file reads as an empty one with the tidy columns.
        stored = read_existing(
            csv_path, empty_tidy(SERIES_TIDY_DIMS), value_cols=["value"]
        )
        _check_stored(stored, csv_path)
        if idbanks is None:
            if stored.empty:
                msg = "Give the idbanks to fetch: the file holds none."
                raise ValueError(msg)
            idbanks = [str(b) for b in stored["idbank"].unique()]
        fresh = self.series(idbanks, tidy=True)
        retitled = self._retitled(stored, fresh, csv_path)
        result = update_frame(
            csv_path,
            fresh,
            _STORED_KEY,
            value_cols=["value", "unit"],
            number_cols=["value"],
            # With new titles this only finds the new and changed values.
            dry_run=not retitled.empty,
        )
        changes = result.changes
        if not retitled.empty:
            result = update_frame(
                csv_path,
                # Of a row in both, update_frame keeps the last: the fetched one.
                pd.concat([retitled, fresh], ignore_index=True),
                _STORED_KEY,
                value_cols=["value", "unit", "title"],
                number_cols=["value"],
            )
        if not result.written:
            _log.info("%s is already up to date", csv_path)
            return changes
        _log.info(
            "Added or revised %d observations in %s (%d rows)",
            len(changes),
            csv_path,
            result.rows,
        )
        return changes

    def _retitled(
        self, stored: pd.DataFrame, fresh: pd.DataFrame, path: Path
    ) -> pd.DataFrame:
        """
        This method returns the stored rows whose title is out of date, with the current one.

        If the title of a fetched series differs from the stored one, INSEE is
        asked for the titles of the file's other series too, so a file never
        holds two languages.

        Args:
            stored: The stored rows.
            fresh: The rows just fetched, in the tidy shape.
            path: The file, for the log.

        Returns:
            Those rows under their current title (usually none).
        """
        titles = _titles(fresh)
        if not _outdated(stored, titles).any():
            return stored.iloc[0:0]
        others = [b for b in stored["idbank"].unique() if b not in titles]
        if others:
            # A series INSEE no longer knows keeps its title.
            with contextlib.suppress(SeriesNotFoundError):
                titles |= _titles(self.series(others, last_n=1, tidy=True))
        rows = stored[_outdated(stored, titles)]
        rows = rows.assign(
            title=rows["idbank"].map(titles),
            date=pd.to_datetime(rows["date"], format="ISO8601"),
        )
        _log.warning(
            "%s: %d series take the title INSEE gives them now in %s, such as %r; "
            "this alone changes no value",
            path,
            rows["idbank"].nunique(),
            _LANGUAGE_NAMES[self.lang],
            rows["title"].iloc[0],
        )
        return rows


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _check_challenge(response: requests.Response, text: str) -> None:
    """
    This function raises if the answer is a challenge page rather than data.

    INSEE's gateway has not been seen to send one, but a bot check would be
    an HTML page; the client stops there and never tries to pass it.

    Args:
        response: The answer.
        text: Its body.

    Raises:
        BotChallengeError: If the answer is an HTML page with challenge words.
    """
    kind = response.headers.get("Content-Type", "").lower()
    head = text[:2000]
    is_html = "html" in kind or head.lstrip().lower().startswith(
        ("<!doctype html", "<html")
    )
    if is_html and _CHALLENGE.search(head):
        msg = (
            f"INSEE answered {response.url} with a challenge page (HTTP "
            f"{response.status_code}) instead of data. The client does not try "
            "to pass it: wait, lower requests_per_second, or use a browser."
        )
        raise BotChallengeError(msg)


def _raise_for_error(
    response: requests.Response, found: tuple[str, str] | None, text: str
) -> None:
    """
    This function turns a refused request into the package's exception.

    Args:
        response: The failed answer.
        found: The SDMX error code and text, if the body is an error message.
        text: The body.

    Raises:
        RequestTooLargeError: For HTTP 413.
        InseeHTTPError: Otherwise.
    """
    code, detail = found if found is not None else ("", " ".join(text.split())[:200])
    status = response.status_code
    if status == _TOO_MANY:
        detail = (
            f"{detail} (INSEE allows 30 requests a minute; see {TERMS_URL})".strip()
        )
    elif status == _SERVER_ERROR and "/data/" in urlsplit(response.url).path:
        detail = (
            f"{detail} (INSEE answers 500 to a data query on an unknown "
            "dataflow; check the id with dataflows())"
        ).strip()
    if status == _TOO_LARGE:
        raise RequestTooLargeError(status, response.url, code, detail)
    raise InseeHTTPError(status, response.url, code, detail)


def _check_shape(*, wide: bool, tidy: bool) -> None:
    """
    This function refuses asking for both output shapes.

    Args:
        wide: The ``wide`` argument.
        tidy: The ``tidy`` argument.

    Raises:
        ValueError: If both are set.
    """
    if wide and tidy:
        msg = "Pick one of wide=True and tidy=True."
        raise ValueError(msg)


def _flow_ref(flow: str) -> sdmx.FlowRef:
    """
    This function parses a dataflow argument.

    Args:
        flow: ``ID``, ``FR1,ID`` or ``FR1,ID,VERSION``.

    Returns:
        The reference, with the agency ``FR1``.

    Raises:
        ValueError: If it is not a dataflow reference, or names another
            agency.
    """
    ref = sdmx.parse_flow(flow, default_agency=AGENCY, example="CHOMAGE-TRIM-NATIONAL")
    if ref.agency != AGENCY:
        msg = f"INSEE's dataflows all belong to {AGENCY}, not {ref.agency!r}."
        raise ValueError(msg)
    return ref


def _normalise_idbanks(idbanks: str | int | Iterable[str | int]) -> list[str]:
    """
    This function turns the ``idbanks`` argument into a list of distinct nine-digit idbanks.

    Args:
        idbanks: One idbank, a ``+``/``,``-separated string, or an iterable.

    Returns:
        The idbanks, padded to nine digits, without duplicates, in order.

    Raises:
        ValueError: If none is given or one is not a number of up to nine
            digits.
    """
    if isinstance(idbanks, (str, int)):
        items: list[str | int] = [idbanks]
    else:
        items = list(idbanks)
    raw: list[str] = []
    for item in items:
        raw.extend(p for p in _IDBANK_SEP.split(str(item)) if p)
    bad = [b for b in raw if not _IDBANK.match(b)]
    if bad:
        msg = f"An idbank is nine digits (such as 001763852); got {', '.join(bad)}."
        raise ValueError(msg)
    wanted = list(dict.fromkeys(b.zfill(9) for b in raw))
    if not wanted:
        msg = "Give at least one INSEE idbank."
        raise ValueError(msg)
    return wanted


def _shown(values: Sequence[str]) -> str:
    """
    This function lists values for a message, the first ones only when there are many.

    Args:
        values: The values.

    Returns:
        At most twenty of them, joined by commas.
    """
    return ", ".join([*values[:_SHOWN], *(["..."] if len(values) > _SHOWN else [])])


def _check_stored(stored: pd.DataFrame, path: Path) -> None:
    """
    This function refuses a stored file that an update would damage or could not repair.

    ``update_frame`` compares idbanks as text. A file whose idbanks lost
    their leading zeros would get every series a second time, under nine
    digits, and the short copy would never be updated again.

    Args:
        stored: The stored rows, as text.
        path: The file, for the message.

    Raises:
        SchemaChangeError: If the columns are not those of the tidy shape.
        ValueError: If an idbank does not have nine digits or occurs twice at
            one date, or if a date is not written year first.
    """
    columns = list(empty_tidy(SERIES_TIDY_DIMS).columns)
    if set(stored.columns) != set(columns):
        msg = (
            f"{path} has the columns {_shown(list(stored.columns))}, and an update "
            f"needs {', '.join(columns)} (the tidy shape). The file was left as it "
            "is; give the update a file of its own."
        )
        raise SchemaChangeError(msg)
    idbanks = [str(b) for b in stored["idbank"].fillna("").unique()]
    wrong = [b for b in idbanks if not re.fullmatch(r"\d{9}", b)]
    padded = {b: m[1].zfill(9) for b in wrong if (m := _NUMBER.match(b))}
    problems = []
    if padded:
        short, full = next(iter(padded.items()))
        problems.append(
            f"It holds idbanks without their leading zeros ({_shown(list(padded))}), "
            "which a spreadsheet or pandas drops when it reads them as numbers, and "
            "an update would store these series twice. Write them with nine digits "
            f"again: {short} is {full}. The README has the lines for pandas, under "
            '"A CSV saved by another program".'
        )
    if twice := [b for b, full in padded.items() if full in idbanks]:
        problems.append(
            f"{padded[twice[0]]} is in the file as well: delete the rows under "
            f"{_shown(twice)} instead, which are older copies with old values."
        )
    again = (
        "delete those rows and name the idbanks in the next update, which fetches "
        "each series whole."
    )
    if lost := [b or "a blank" for b in wrong if b not in padded]:
        problems.append(
            f"It holds {_shown(lost)} where an idbank of nine digits should be: {again}"
        )
    copies = stored.loc[stored.duplicated(["idbank", "date"]), "idbank"]
    if copies.notna().any():
        problems.append(
            f"It holds {_shown(list(copies.dropna().unique()))} more than once for "
            f"the same date, and one copy may have old values: {again}"
        )
    days = stored["date"].dropna().drop_duplicates()
    undated = pd.to_datetime(days, format="ISO8601", errors="coerce").isna()
    if undated.any():
        problems.append(
            f"It holds dates that are not year first ({days[undated].iloc[0]}): "
            "write them such as 2025-11-01."
        )
    if problems:
        msg = f"{path} was not updated and is unchanged. {' '.join(problems)}"
        raise ValueError(msg)


def _titles(tidy: pd.DataFrame) -> dict[str, str]:
    """
    This function returns the title of each series.

    Args:
        tidy: Rows with ``idbank`` and ``title``.

    Returns:
        Idbank to title; a series without one is left out.
    """
    named = tidy[tidy["title"].fillna("") != ""]
    return dict(zip(named["idbank"], named["title"], strict=True))


def _outdated(stored: pd.DataFrame, titles: Mapping[str, str]) -> pd.Series:
    """
    This function tells which stored rows have another title than the current one.

    Args:
        stored: The stored rows.
        titles: The current title of some series, by idbank.

    Returns:
        Whether each row's series is in ``titles`` under another title.
    """
    current = stored["idbank"].map(titles)
    return current.notna() & (stored["title"].fillna("") != current)


def _count(value: int | None, name: str) -> str | None:
    """
    This function checks a ``first_n``/``last_n`` argument.

    Args:
        value: The count, or ``None``.
        name: The argument name, for the error message.

    Returns:
        The count as text, or ``None``.

    Raises:
        ValueError: If it is not a positive whole number.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        msg = f"{name} must be a positive whole number, got {value!r}."
        raise ValueError(msg)
    return str(value)


def _query(
    start: str | dt.date | None,
    end: str | dt.date | None,
    first_n: int | None,
    last_n: int | None,
) -> list[tuple[str, str]]:
    """
    This function builds the query parameters of a data request.

    Args:
        start: First period.
        end: Last period.
        first_n: Oldest observations per series.
        last_n: Latest observations per series.

    Returns:
        The parameters, in a fixed order.
    """
    values = {
        "startPeriod": period_bound(start, "start", end=False),
        "endPeriod": period_bound(end, "end", end=True),
        "firstNObservations": _count(first_n, "first_n"),
        "lastNObservations": _count(last_n, "last_n"),
    }
    return [(k, v) for k, v in values.items() if v is not None]


def _names(element: ET.Element) -> dict[str, str]:
    """
    This function returns an item's names by language.

    Args:
        element: A dataflow or code.

    Returns:
        Language to name (``{"fr": ..., "en": ...}``).
    """
    return {
        str(n.get(_XML_LANG, "")): " ".join((n.text or "").split())
        for n in element.findall(f"{{{_COM}}}Name")
    }


def _in_french(structure: sdmx.Structure, text: str) -> sdmx.Structure:
    """
    This function puts INSEE's French names into a structure, which wrapkit reads in English.

    Args:
        structure: The parsed structure.
        text: The message it was parsed from.

    Returns:
        The structure with the French name of the dataflow, the concepts and
        the codes; the English one stays where INSEE gives no French name.
    """
    root = sdmx.parse_xml(text, source="INSEE", error=InseeError)

    def french(item: ET.Element, english: str) -> str:
        return _names(item).get("fr") or english

    flows = [f for f in root.iter(f"{{{_STR}}}Dataflow") if f.get("id") == structure.flow.id]  # fmt: skip
    concepts = dict(structure.concepts)
    for scheme in root.iter(f"{{{_STR}}}ConceptScheme"):
        for item in scheme.findall(f"{{{_STR}}}Concept"):
            key = (scheme.get("id", ""), item.get("id", ""))
            concepts[key] = french(item, concepts[key])
    codelists = {key: dict(names) for key, names in structure.codelists.items()}
    for codelist in root.iter(f"{{{_STR}}}Codelist"):
        names = codelists[codelist.get("agencyID", ""), codelist.get("id", ""), codelist.get("version", "")]  # fmt: skip
        for item in codelist.findall(f"{{{_STR}}}Code"):
            code = item.get("id", "")
            names[code] = french(item, names[code])
    return structure._replace(
        name=french(flows[0], structure.name), concepts=concepts, codelists=codelists
    )


def _parse_dataflows(text: str, lang: str) -> pd.DataFrame:
    """
    This function reads the dataflow list, with INSEE's names and annotations.

    Args:
        text: The ``dataflow/FR1/all`` message.
        lang: The language of ``name``.

    Returns:
        See :meth:`InseeClient.dataflows`.
    """
    base = sdmx.parse_dataflows_xml(text, source="INSEE", error=InseeError)
    extra: dict[str, dict[str, Any]] = {}
    root = sdmx.parse_xml(text, source="INSEE", error=InseeError)
    for flow in root.iter(f"{{{_STR}}}Dataflow"):
        names = _names(flow)
        count: int | None = None
        url = ""
        for note in flow.iter(f"{{{_COM}}}Annotation"):
            url = note.findtext(f"{{{_COM}}}AnnotationURL", default=url) or url
            note_text = note.findtext(f"{{{_COM}}}AnnotationText", default="") or ""
            if "série" in note_text.lower() and (m := _SERIES_COUNT.search(note_text)):
                count = int(re.sub(r"\s", "", m[1]))
        extra[flow.get("id", "")] = {
            "name_en": names.get("en", ""),
            "name_fr": names.get("fr", ""),
            "series": count,
            "url": url,
        }
    frame = base.assign(
        name_en=[extra[f]["name_en"] for f in base["flow"]],
        name_fr=[extra[f]["name_fr"] for f in base["flow"]],
        series=pd.array([extra[f]["series"] for f in base["flow"]], dtype="Int64"),
        url=[extra[f]["url"] for f in base["flow"]],
    )
    other = "fr" if lang == "en" else "en"
    frame["name"] = frame[f"name_{lang}"].where(
        frame[f"name_{lang}"].str.len() > 0, frame[f"name_{other}"]
    )
    columns = ["flow", "name", "name_en", "name_fr", "series", "url", "agency", "version", "structure"]  # fmt: skip
    return frame[columns].sort_values("flow").reset_index(drop=True)


def _parse_codelist(text: str, lang: str) -> pd.DataFrame:
    """
    This function reads a code list message (``codelist/FR1/{id}``).

    Args:
        text: The structure message.
        lang: The language of ``name``.

    Returns:
        Columns ``code``, ``name``, ``name_en`` and ``name_fr``.

    Raises:
        InseeError: If the message holds no code list.
    """
    root = sdmx.parse_xml(text, source="INSEE", error=InseeError)
    lists = list(root.iter(f"{{{_STR}}}Codelist"))
    if not lists:
        msg = f"INSEE sent no code list: {text[:200]!r}"
        raise InseeError(msg)
    other = "fr" if lang == "en" else "en"
    rows = []
    for code in lists[0].findall(f"{{{_STR}}}Code"):
        names = _names(code)
        rows.append(
            {
                "code": code.get("id", ""),
                "name": names.get(lang) or names.get(other, ""),
                "name_en": names.get("en", ""),
                "name_fr": names.get("fr", ""),
            }
        )
    return pd.DataFrame(rows, columns=["code", "name", "name_en", "name_fr"])
