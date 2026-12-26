"""This module tests :class:`insee.InseeClient` against recorded answers."""

from __future__ import annotations  # For postponed evaluation of annotations

import logging  # For the log levels caplog captures

import pandas as pd  # For reading the written files
import polars as pl  # For the polars DataFrame check
import pytest  # For approx, parametrize and raises
import requests  # For a caller's own session
import responses  # For mocking the INSEE web service
from wrapkit.http import RateLimitError  # For the rate-limit error
from wrapkit.incremental import SchemaChangeError  # For the column-change error
from wrapkit.testing import (
    FakeResponse,  # For wrapkit's canned response
    FakeSession,  # For wrapkit's fake session
)

from insee import (
    RATE_LIMIT,  # For the request limit
    BotChallengeError,  # For the challenge-page error
    InseeClient,  # For the client under test
    InseeError,  # For the base error
    InseeHTTPError,  # For the HTTP error
    RequestTooLargeError,  # For the too-large error
    SeriesNotFoundError,  # For the unknown-series error
)
from insee.client import (
    MAX_IDBANKS,  # For the idbanks per request
    _normalise_idbanks,  # For the idbank normaliser
)
from tests.conftest import (
    BASE,  # For the base URL
    CPI,  # For the CPI idbank
    FLOW,  # For the unemployment dataflow
    KEY,  # For the dataflow key
    UNEMPLOYMENT,  # For the unemployment idbank
    UNKNOWN,  # For an unknown idbank
    add_route,  # For registering mocked answers
    add_structure,  # For registering the structure answer
    load,  # For loading fixtures
    serve_series,  # For made-up answers
)

# --------------------------------------------------------------------------- #
# Construction
# --------------------------------------------------------------------------- #


def test_rate_limit_is_insee_terms():
    """This function checks that the throttle follows INSEE's 30 requests a minute."""
    assert RATE_LIMIT.per_minute == 30
    assert RATE_LIMIT.interval == pytest.approx(2.0)
    assert "portail-api.insee.fr" in RATE_LIMIT.source


def test_lang_is_checked():
    """This function checks that only English and French are known."""
    assert InseeClient(lang=" FR ").lang == "fr"
    with pytest.raises(ValueError, match="lang must be one of en, fr"):
        InseeClient(lang="de")


def test_faster_than_limit_is_refused():
    """This function checks that asking for more than INSEE allows is an error."""
    with pytest.raises(RateLimitError):
        InseeClient(requests_per_second=1)


def test_session_ownership():
    """This function checks that a caller's session is left open; the client's own is closed."""
    session = requests.Session()
    with InseeClient(session=session) as client:
        assert client._session is session
    assert not client._owns_session


def test_repr():
    """This function checks that the repr names the language and the timeout."""
    assert (
        repr(InseeClient(lang="fr", timeout=5)) == "InseeClient(lang='fr', timeout=5)"
    )


def test_user_agent_replaces_a_session_one():
    """This function checks that every request sends the client's User-Agent, even through a caller's session."""
    session = FakeSession(FakeResponse(text=load("series_cpi_last3.xml")))
    session.headers["User-Agent"] = "someone-else/1.0"
    client = InseeClient(session=session, base_url=f"{BASE}/")
    client.series(CPI)
    ((method, url, kwargs),) = session.calls
    assert (method, url) == ("GET", f"{BASE}/data/SERIES_BDM/{CPI}")
    assert kwargs["headers"]["User-Agent"] == client.user_agent
    assert "insee-client/" in client.user_agent
    assert kwargs["timeout"] == pytest.approx(60.0)
    assert client.base_url == BASE


def test_throttle_is_shared_by_host_and_port():
    """This function checks that the throttle key is the base URL's host, with its port if any."""
    assert InseeClient()._throttle_key() == "api.insee.fr"
    assert (
        InseeClient(base_url="http://localhost:8080/bdm")._throttle_key()
        == "localhost:8080"
    )


@responses.activate
def test_request_is_logged(client, caplog):
    """This function checks that the DEBUG request line names the path and the URL-encoded query."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    with caplog.at_level(logging.DEBUG, logger="insee"):
        client.series(CPI, start="2025-M01")
    assert f"GET data/SERIES_BDM/{CPI} startPeriod=2025-01" in caplog.text


@responses.activate
def test_no_results_is_not_cached(tmp_path):
    """This function checks that INSEE's "no results" answer is asked again, even with a cache."""
    add_structure()
    add_route(f"data/{FLOW}/{KEY}", "error_no_results.xml", status=404)
    with InseeClient(cache_dir=tmp_path / "cache") as client:
        assert client.data(FLOW, KEY).empty
        assert client.data(FLOW, KEY).empty
    data_calls = [c for c in responses.calls if f"/data/{FLOW}/" in str(c.request.url)]
    assert len(data_calls) == 2


@responses.activate
def test_no_results_is_an_error_for_metadata(client):
    """This function checks that INSEE's "no results" is an error where an answer is required."""
    add_route(
        f"dataflow/FR1/{FLOW}",
        "error_no_results.xml",
        status=404,
        params={"references": "datastructure"},
    )
    with pytest.raises(InseeHTTPError) as info:
        client.structure(FLOW)
    assert info.value.status_code == 404
    assert info.value.code == "100"


def test_idbanks_are_normalised():
    """This function checks that idbanks may be joined by + or commas, given as ints, and are padded."""
    assert _normalise_idbanks(f"{CPI}+{UNEMPLOYMENT}, {CPI}") == [CPI, UNEMPLOYMENT]
    assert _normalise_idbanks([1763852, UNEMPLOYMENT]) == [CPI, UNEMPLOYMENT]
    with pytest.raises(ValueError, match="nine digits"):
        _normalise_idbanks("ABC")
    with pytest.raises(ValueError, match="at least one"):
        _normalise_idbanks(" , ")


# --------------------------------------------------------------------------- #
# Series by idbank
# --------------------------------------------------------------------------- #


@responses.activate
def test_series_long(client):
    """This function checks that one idbank is fetched with the query parameters INSEE takes."""
    add_route(
        f"data/SERIES_BDM/{CPI}",
        "series_cpi_last3.xml",
        params={"startPeriod": "2025-01", "lastNObservations": "3"},
    )
    frame = client.series(CPI, start="2025-M01", last_n=3)
    assert len(frame) == 3
    assert frame["idbank"].unique().tolist() == [CPI]
    request = responses.calls[0].request
    assert request.headers["Accept"].startswith(
        "application/vnd.sdmx.structurespecificdata+xml"
    )
    assert "insee-client/" in request.headers["User-Agent"]


@responses.activate
def test_series_tidy_uses_language(client):
    """This function checks that the tidy title follows the client's language; the unit is folded."""
    add_route(f"data/SERIES_BDM/{CPI}+{UNEMPLOYMENT}", "series_two_and_unknown.xml")
    tidy = client.series([CPI, UNEMPLOYMENT], tidy=True)
    assert list(tidy.columns) == ["date", "idbank", "title", "value", "unit"]
    assert tidy["unit"].tolist() == ["SO", "POURCENT"]
    assert tidy["title"].iloc[1] == "ILO unemployment rate - Total - France - SA data"

    with InseeClient(lang="fr") as french:
        tidy_fr = french.series([CPI, UNEMPLOYMENT], tidy=True)
    assert tidy_fr["title"].iloc[1].startswith("Taux de chômage")


@responses.activate
def test_series_unit_multiplier(client):
    """This function checks that a unit multiplier is folded into the tidy unit."""
    add_route("data/SERIES_BDM/999000001", "series_made_up_frequencies.xml")
    tidy = client.series("999000001", tidy=True)
    assert tidy.loc[tidy["idbank"] == "999000001", "unit"].iloc[0] == "EUROS millions"


@responses.activate
def test_series_wide_and_polars(client):
    """This function checks that the wide shape pivots by idbank; as_polars converts."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    wide = client.series(CPI, wide=True)
    assert list(wide.columns) == ["date", CPI]
    frame = client.series(CPI, as_polars=True)
    assert isinstance(frame, pl.DataFrame)
    assert frame.height == 3


def test_series_shape_conflict(client):
    """This function checks that asking for both wide and tidy is an error."""
    with pytest.raises(ValueError, match="Pick one"):
        client.series(CPI, wide=True, tidy=True)


@pytest.mark.parametrize("bad", [0, -1, True, 2.5])
def test_series_counts_are_checked(client, bad):
    """This function checks that the counts first_n and last_n are positive whole numbers."""
    with pytest.raises(ValueError, match="positive whole number"):
        client.series(CPI, last_n=bad)


@responses.activate
def test_series_unknown_idbank_is_logged(client, caplog):
    """This function checks that INSEE drops unknown idbanks silently; the client warns."""
    add_route(
        f"data/SERIES_BDM/{CPI}+{UNKNOWN}+{UNEMPLOYMENT}", "series_two_and_unknown.xml"
    )
    with caplog.at_level(logging.WARNING, logger="insee"):
        frame = client.series([CPI, UNKNOWN, UNEMPLOYMENT])
    assert len(frame) == 2
    assert f"no observations for 1 idbank(s): {UNKNOWN}" in caplog.text


@responses.activate
def test_series_all_unknown_raises(client):
    """This function checks that no known idbank at all is SeriesNotFoundError."""
    add_route(f"data/SERIES_BDM/{UNKNOWN}", "error_no_results.xml", status=404)
    with pytest.raises(SeriesNotFoundError) as info:
        client.series(UNKNOWN)
    assert info.value.idbanks == (UNKNOWN,)


@responses.activate
def test_series_nothing_in_range_is_empty(client):
    """This function checks that with bounds, no data is an empty frame rather than an error."""
    add_route(f"data/SERIES_BDM/{CPI}", "error_no_results.xml", status=404)
    assert client.series(CPI, start="2030").empty
    tidy = client.series(CPI, start="2030", tidy=True)
    assert list(tidy.columns) == ["date", "idbank", "title", "value", "unit"]


@responses.activate
def test_series_long_lists_are_split(client):
    """This function checks that more than 400 idbanks take one request per 400."""
    many = [CPI, *(f"{n:09d}" for n in range(1, MAX_IDBANKS + 1))]
    first = "+".join(many[:MAX_IDBANKS])
    add_route(f"data/SERIES_BDM/{first}", "series_cpi_last3.xml")
    add_route(f"data/SERIES_BDM/{many[-1]}", "error_no_results.xml", status=404)
    frame = client.series(many)
    assert len(responses.calls) == 2
    assert len(frame) == 3


@responses.activate
def test_series_of_several_requests_are_sorted(client):
    """This function checks that rows are sorted by idbank, then date, whatever the order asked for."""
    wanted = [f"{n:09d}" for n in range(MAX_IDBANKS + 1, 0, -1)]
    serve_series({b: {"2025-12": "2", "2025-11": "1"} for b in wanted})
    frame = client.series(wanted)
    assert len(responses.calls) == 2
    assert frame["idbank"].tolist() == [b for b in sorted(wanted) for _ in range(2)]
    assert frame["obs_value"].tolist() == [1, 2] * len(wanted)
    assert frame.index.tolist() == list(range(len(frame)))


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


@responses.activate
def test_error_answer_keeps_code_and_text(client):
    """This function checks that a refused request names INSEE's code and text."""
    add_structure()
    add_route(f"data/{FLOW}/{KEY}", "error_key_parts.xml", status=400)
    with pytest.raises(InseeHTTPError) as info:
        client.data(FLOW, KEY)
    assert info.value.status_code == 400
    assert info.value.code == "150"
    assert "expecting 9 got 2" in str(info.value)


@responses.activate
def test_unknown_flow_hint(client):
    """This function checks that INSEE's 500 on a data query gets a hint, and is not retried."""
    add_route(
        "dataflow/FR1/NOPE",
        load("structure_chomage.xml").replace(FLOW, "NOPE"),
        params={"references": "datastructure"},
    )
    add_route("data/NOPE/all", "error_unknown_flow.xml", status=500)
    with pytest.raises(InseeHTTPError, match="unknown dataflow"):
        client.data("NOPE")
    assert len(responses.calls) == 2


@responses.activate
def test_too_large(client):
    """This function checks that HTTP 413 is RequestTooLargeError."""
    add_route(
        f"data/SERIES_BDM/{CPI}", "too big", status=413, content_type="text/plain"
    )
    with pytest.raises(RequestTooLargeError, match=r"\[413\]: too big"):
        client.series(CPI)


@responses.activate
def test_too_many_requests(client, sleeps):
    """This function checks that a 429 is retried, then reported with INSEE's limit."""
    add_route(
        f"data/SERIES_BDM/{CPI}", "slow down", status=429, content_type="text/plain"
    )
    with pytest.raises(InseeHTTPError, match="30 requests a minute"):
        client.series(CPI)
    assert len(responses.calls) == 5
    assert sleeps


@responses.activate
def test_challenge_page(client):
    """This function checks that a challenge page is BotChallengeError, never passed."""
    page = "<!DOCTYPE html><html><body>Please complete the CAPTCHA</body></html>"
    add_route(f"data/SERIES_BDM/{CPI}", page, status=403, content_type="text/html")
    with pytest.raises(BotChallengeError, match="does not try"):
        client.series(CPI)


@responses.activate
def test_success_that_is_not_xml(client):
    """This function checks that a 200 answer that is not XML is an InseeError."""
    add_route(f"data/SERIES_BDM/{CPI}", "hello", content_type="text/plain")
    with pytest.raises(InseeError, match="not XML"):
        client.series(CPI)


# --------------------------------------------------------------------------- #
# Dataflows and structure
# --------------------------------------------------------------------------- #


@responses.activate
def test_dataflows(client):
    """This function checks that the list has INSEE's names, series counts and pages; fetched once."""
    add_route("dataflow/FR1/all", "dataflows.xml")
    flows = client.dataflows()
    assert flows["flow"].tolist() == [
        "BALANCE-PAIEMENTS",
        "CHOMAGE-TRIM-NATIONAL",
        "CLIMAT-AFFAIRES",
        "IPC-2015",
        "SERIES_BDM",
    ]
    row = flows.set_index("flow").loc[FLOW]
    assert row["name"].startswith("Unemployment")
    assert row["name_fr"].startswith("Chômage")
    assert row["series"] == 261
    assert row["url"].startswith("https://www.insee.fr/")
    assert row["agency"] == "FR1"
    found = client.dataflows("CHÔMAGE")
    assert found["flow"].tolist() == [FLOW]
    assert len(responses.calls) == 1


@responses.activate
def test_dataflows_in_french():
    """This function checks that with lang="fr" the name is French."""
    add_route("dataflow/FR1/all", "dataflows.xml")
    with InseeClient(lang="fr") as client:
        flows = client.dataflows()
    assert str(flows.set_index("flow").loc[FLOW, "name"]).startswith("Chômage")


@responses.activate
def test_structure_is_memoised(client):
    """This function checks that the light structure gives the dimensions; it is fetched once."""
    add_structure()
    structure = client.structure(FLOW)
    assert [d.id for d in structure.dimensions][:3] == ["FREQ", "INDICATEUR", "NATURE"]
    assert structure.flow.agency == "FR1"
    assert client.structure(f"FR1,{FLOW},1.0") is not None
    assert len(responses.calls) == 1


@responses.activate
def test_full_structure_serves_light_requests(client):
    """This function checks that once the full structure is known, no light one is fetched."""
    add_structure(codes=True)
    full = client.structure(FLOW, codes=True)
    assert client.structure(FLOW) is full
    assert len(responses.calls) == 1


def test_flow_of_another_agency(client):
    """This function checks that INSEE's dataflows all belong to FR1."""
    with pytest.raises(ValueError, match="belong to FR1"):
        client.structure("ECB,EXR")


@responses.activate
def test_dimensions(client):
    """This function checks that dimensions come in key order with their concept names and code lists."""
    add_structure(codes=True)
    dims = client.dimensions(FLOW)
    assert dims["dimension"].tolist()[:2] == ["FREQ", "INDICATEUR"]
    assert dims["position"].tolist()[0] == 1
    first = dims.iloc[0]
    assert first["name"] == "Frequency"
    assert first["codelist"] == "CL_PERIODICITE"


@responses.activate
def test_codes_from_structure_and_from_codelist(client):
    """This function checks that codes come from the structure, or from codelist/ when INSEE leaves the list out."""
    add_structure(codes=True)
    add_route("codelist/FR1/CL_PERIODICITE", "codelist_periodicite.xml")
    sexe = client.codes(FLOW, "sexe")
    assert sexe.set_index("code").loc["1", "name"] == "Men"
    freq = client.codes(FLOW, "FREQ")
    assert freq["code"].tolist() == ["A", "B", "M", "S", "T"]
    assert freq.set_index("code").loc["B", "name"] == "Two-monthly"
    with pytest.raises(ValueError, match="no dimension 'NOPE'"):
        client.codes(FLOW, "NOPE")


@responses.activate
def test_names_in_french():
    """This function checks that a French client gets French names for every dimension and its codes."""
    add_structure(codes=True)
    add_route("codelist/FR1/CL_PERIODICITE", "codelist_periodicite.xml")
    with InseeClient(lang="fr") as client:
        dims = client.dimensions(FLOW).set_index("dimension")
        sexe = client.codes(FLOW, "SEXE").set_index("code")
        freq = client.codes(FLOW, "FREQ").set_index("code")
        structure = client.structure(FLOW, codes=True)
    assert dims.loc["FREQ", "name"] == "Périodicité"
    assert sexe.loc["1", "name"] == "Hommes"
    assert freq.loc["T", "name"] == "Trimestrielle"
    assert structure.name.startswith("Chômage")


@responses.activate
def test_english_name_where_the_french_one_is_empty():
    """This function checks that a code or dimension without a French name shows its English one."""
    text = load("structure_chomage_full.xml")
    for french in ("Hommes", "Périodicité"):
        assert f'<com:Name xml:lang="fr">{french}</com:Name>' in text
        text = text.replace(
            f'<com:Name xml:lang="fr">{french}</com:Name>', '<com:Name xml:lang="fr"/>'
        )
    add_route(f"dataflow/FR1/{FLOW}", text)
    with InseeClient(lang="fr") as client:
        dims = client.dimensions(FLOW).set_index("dimension")
        sexe = client.codes(FLOW, "SEXE").set_index("code")
    assert dims.loc["FREQ", "name"] == "Frequency"
    assert sexe["name"].tolist()[:3] == ["Ensemble", "Men", "Femmes"]


@responses.activate
def test_codelist_in_french():
    """This function checks that a code list has both names; name follows the language."""
    add_route("codelist/FR1/CL_PERIODICITE", "codelist_periodicite.xml")
    with InseeClient(lang="fr") as client:
        frame = client.codelist("CL_PERIODICITE")
    assert list(frame.columns) == ["code", "name", "name_en", "name_fr"]
    row = frame.set_index("code").loc["T"]
    assert row["name_en"] == "Quarterly"
    assert row["name"] == row["name_fr"]


@responses.activate
def test_codelist_message_without_list(client):
    """This function checks that a structure message without a code list is an InseeError."""
    add_route("codelist/FR1/CL_X", "dataflows.xml")
    with pytest.raises(InseeError, match="no code list"):
        client.codelist("CL_X")


# --------------------------------------------------------------------------- #
# Data by dataflow and key
# --------------------------------------------------------------------------- #


@responses.activate
def test_data_by_key(client):
    """This function checks that a key string goes into the path; the long frame keys by dimensions."""
    add_structure()
    add_route(
        f"data/{FLOW}/{KEY}", "data_chomage.xml", params={"lastNObservations": "2"}
    )
    frame = client.data(FLOW, KEY, last_n=2)
    assert frame["key"].unique().tolist() == [
        "T.CTTXC.TAUX.FE.0.00-.POURCENT.CVS.FALSE"
    ]
    assert frame["sexe"].iloc[0] == "0"


@responses.activate
def test_data_by_mapping_tidy(client):
    """This function checks that a mapping builds the key in the structure's order; tidy keeps the dimensions."""
    add_structure()
    add_route(f"data/{FLOW}/T.CTTXC..FE+FM.0.00-...", "data_chomage.xml")
    tidy = client.data(
        FLOW,
        {
            "freq": "T",
            "INDICATEUR": "CTTXC",
            "ref_area": ["FE", "FM"],
            "sexe": 0,
            "age": "00-",
        },
        tidy=True,
    )
    assert list(tidy.columns)[:3] == ["date", "freq", "indicateur"]
    assert tidy["value"].tolist() == [8.3, 8.2]
    assert tidy["unit"].unique().tolist() == ["POURCENT"]


@responses.activate
def test_data_wide_and_all(client):
    """This function checks that no key asks for every series; wide pivots by key."""
    add_structure()
    add_route(f"data/{FLOW}/all", "data_chomage.xml")
    wide = client.data(FLOW, wide=True)
    assert list(wide.columns) == ["date", "T.CTTXC.TAUX.FE.0.00-.POURCENT.CVS.FALSE"]


@responses.activate
def test_data_no_results_is_empty(client):
    """This function checks that a key that matches nothing gives an empty frame."""
    add_structure()
    add_route(f"data/{FLOW}/{KEY}", "error_no_results.xml", status=404)
    assert client.data(FLOW, KEY).empty
    tidy = client.data(FLOW, KEY, tidy=True)
    assert "serie_arretee" in tidy.columns
    assert tidy.empty


@responses.activate
def test_data_key_checks(client):
    """This function checks that wrong key lengths and unknown dimensions are refused before asking INSEE."""
    add_structure()
    with pytest.raises(ValueError, match="has 2 part"):
        client.data(FLOW, "T.CTTXC")
    with pytest.raises(ValueError, match="Unknown dimension"):
        client.data(FLOW, {"nope": "X"})
    with pytest.raises(ValueError, match="not a series key"):
        client.data(FLOW, "T/CTTXC")
    assert len(responses.calls) == 1


@responses.activate
def test_data_polars(client):
    """This function checks that the as_polars option works for dataflow data too."""
    add_structure()
    add_route(f"data/{FLOW}/{KEY}", "data_chomage.xml")
    assert isinstance(client.data(FLOW, KEY, as_polars=True), pl.DataFrame)


# --------------------------------------------------------------------------- #
# Files, cache and incremental updates
# --------------------------------------------------------------------------- #


@responses.activate
def test_write(client, tmp_path):
    """This function checks that frames are written by extension."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    frame = client.series(CPI, tidy=True)
    written = InseeClient.write(frame, tmp_path / "cpi.parquet")
    assert pd.read_parquet(written)["value"].tolist() == frame["value"].tolist()


@responses.activate
def test_cache_is_opt_in(tmp_path):
    """This function checks that with a cache folder, a second call reads the disk."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    with InseeClient(cache_dir=tmp_path / "cache") as client:
        client.series(CPI)
        again = client.series(CPI)
    assert len(responses.calls) == 1
    assert len(again) == 3


@responses.activate
def test_update_csv(client, tmp_path):
    """This function checks that the first run writes; a revision and a new period are picked up later."""
    path = tmp_path / "cpi.csv"
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    first = client.update_csv(path, CPI)
    assert len(first) == 3
    assert len(pd.read_csv(path)) == 3

    unchanged = client.update_csv(path)
    assert unchanged.empty

    revised = (
        load("series_cpi_last3.xml")
        .replace('OBS_VALUE="119.76"', 'OBS_VALUE="119.80"')
        .replace(
            '<Obs TIME_PERIOD="2025-12"',
            '<Obs TIME_PERIOD="2026-01" OBS_VALUE="120.01" OBS_STATUS="P" OBS_QUAL="P" OBS_TYPE="A"/><Obs TIME_PERIOD="2025-12"',
        )
    )
    responses.replace(
        responses.GET,
        f"{BASE}/data/SERIES_BDM/{CPI}",
        body=revised.encode("utf-8"),
        content_type="application/xml;charset=UTF-8",
    )
    changed = client.update_csv(path)
    assert changed["value"].tolist() == [119.80, 120.01]
    stored = pd.read_csv(path, dtype={"idbank": str})
    assert len(stored) == 4
    assert stored["idbank"].unique().tolist() == [CPI]


@responses.activate
def test_update_csv_refuses_other_columns(client, tmp_path):
    """This function checks that a stored file with other columns raises and is left as it is."""
    path = tmp_path / "cpi.csv"
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    client.update_csv(path, CPI)
    stored = pd.read_csv(path, dtype=str)
    stored["note"] = "x"
    stored.to_csv(path, index=False)
    before = path.read_bytes()
    with pytest.raises(SchemaChangeError, match="note"):
        client.update_csv(path)
    assert path.read_bytes() == before


def test_update_csv_needs_idbanks(client, tmp_path):
    """This function checks that a first run without idbanks is an error."""
    with pytest.raises(ValueError, match="Give the idbanks"):
        client.update_csv(tmp_path / "new.csv")
