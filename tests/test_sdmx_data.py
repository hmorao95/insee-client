"""This module tests the StructureSpecificData parser and INSEE's period labels."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For date bounds
import math  # For checking NaN values

import pandas as pd  # For expected timestamps and missing values
import pytest  # For parametrize and raises

from insee.exceptions import InseeError  # For the error other messages raise
from insee.sdmx_data import (
    error_message,  # For the error message reader
    parse_structure_specific,  # For the data message parser
    period_bound,  # For the period bound helper
    period_start,  # For the period start helper
)
from tests.conftest import (
    CPI,  # For the CPI idbank
    UNEMPLOYMENT,  # For the unemployment idbank
    load,  # For loading fixtures
)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("2024", "2024-01-01"),
        ("2024-S2", "2024-07-01"),
        ("2024-Q3", "2024-07-01"),
        ("2024-B1", "2024-01-01"),
        ("2024-B4", "2024-07-01"),
        ("2024-b6", "2024-11-01"),
        ("2024-07", "2024-07-01"),
        ("2024-07-15", "2024-07-15"),
    ],
)
def test_period_start(label, expected):
    """This function checks that every INSEE frequency, bimonthly included, has a first day."""
    assert period_start(label) == pd.Timestamp(expected)


@pytest.mark.parametrize("label", ["2024-B7", "2024-B0", "nope", "2024-13"])
def test_period_start_unknown(label):
    """This function checks that anything else is not a period."""
    assert period_start(label) is None


def test_period_bound():
    """This function checks that bounds become INSEE's query values."""
    assert period_bound(None, "start", end=False) is None
    assert period_bound("2024-B2", "start", end=False) == "2024-03"
    assert period_bound("2024-B2", "end", end=True) == "2024-04"
    assert period_bound("2024-M06", "start", end=False) == "2024-06"
    assert period_bound("2024-q2", "start", end=False) == "2024-Q2"
    assert period_bound(" 2024 ", "start", end=False) == "2024"
    assert period_bound(dt.date(2024, 6, 3), "end", end=True) == "2024-06-03"


@pytest.mark.parametrize(
    "text",
    [
        "20260113",
        "2026/01/13",
        "2026.01.13",
        "2026-01-13T05:30:00",
        "2026-01-13 00:00",
        "13/01/2026",
        "13.1.2026",
        "01/13/2026",
    ],
)
def test_period_bound_reads_a_day_with_one_reading(text):
    """This function checks that a day is accepted in every spelling that can mean only one."""
    assert period_bound(text, "end", end=True) == "2026-01-13"


def test_period_bound_same_day_and_month():
    """This function checks that 05/05/2026 has one reading."""
    assert period_bound("05/05/2026", "start", end=False) == "2026-05-05"


@pytest.mark.parametrize("text", ["01/11/2026", "1.11.2026", "01-11-2026"])
def test_period_bound_refuses_two_readings(text):
    """This function checks that a day that can be 1 November or 11 January is refused."""
    with pytest.raises(ValueError, match="2026-01-11 or 2026-11-01") as info:
        period_bound(text, "start", end=False)
    assert f"start={text!r}" in str(info.value)


@pytest.mark.parametrize("text", ["20260230", "2026/1/13", "31/02/2026", "1/2/26"])
def test_period_bound_refuses_other_days(text):
    """This function checks that a day that does not exist or has a short year is not a period."""
    with pytest.raises(ValueError, match="is not a period"):
        period_bound(text, "start", end=False)


def test_period_bound_rejects_text():
    """This function checks that a bound that is not a period is an error naming the argument."""
    with pytest.raises(ValueError, match=r"start='soon' is not a period"):
        period_bound("soon", "start", end=False)


def test_error_message():
    """This function checks that INSEE's error messages give their code and text."""
    assert error_message(load("error_no_results.xml")) == (
        "100",
        "Aucun résultat ne correspond à cette requête.",
    )
    code, text = error_message(load("error_key_parts.xml")) or ("", "")
    assert code == "150"
    assert "expecting 9 got 2" in text


def _error(*texts):
    """
    This function returns a made-up error message in the layout of INSEE's.

    Returns:
        The message, with one ``Text`` element per text.
    """
    namespace = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1"
    parts = "".join(
        f'<com:Text xmlns:com="{namespace}/common">{text}</com:Text>' for text in texts
    )
    return (
        f'<mes:Error xmlns:mes="{namespace}/message"><mes:ErrorMessage code="510">'
        f"{parts}</mes:ErrorMessage></mes:Error>"
    )


def test_error_message_joins_every_text():
    """This function checks that the smaller queries INSEE suggests follow its first sentence."""
    body = _error(
        "Trop volumineux.", " Requêtes :\n", "/data/X/.TRUE", "", "/data/X/.FALSE"
    )
    assert error_message(body) == (
        "510",
        "Trop volumineux. Requêtes : /data/X/.TRUE /data/X/.FALSE",
    )


def test_error_message_stays_readable():
    """This function checks that a long list of queries is cut between two of them, and says so."""
    paths = [f"/data/X/A{n:03d}.{'B' * 40}" for n in range(300)]
    _, text = error_message(_error("Trop volumineux.", *paths)) or ("", "")
    assert text == f"Trop volumineux. {' '.join(paths[:8])} (and 292 more)"
    # A first text longer than that is cut itself.
    _, text = error_message(_error("x" * 5000, "y")) or ("", "")
    assert text == f"{'x' * 500}... (and 1 more)"


@pytest.mark.parametrize(
    "body",
    [
        "<html>ErrorMessage</html>",
        "plain text",
        "<broken ErrorMessage",
    ],
)
def test_error_message_other_bodies(body):
    """This function checks that a body that is not an SDMX error message gives None."""
    assert error_message(body) is None


def test_parse_idbank_series():
    """This function checks that the idbank answer becomes the typed long frame, oldest first."""
    frame, dims = parse_structure_specific(load("series_cpi_last3.xml"), ["IDBANK"])
    assert dims == ["idbank"]
    assert list(frame.columns) == [
        "key",
        "idbank",
        "time_period",
        "date",
        "obs_value",
        "freq",
        "title_fr",
        "title_en",
        "last_update",
        "unit_measure",
        "unit_mult",
        "ref_area",
        "decimals",
        "obs_status",
        "obs_qual",
        "obs_type",
        "date_jo",
    ]
    assert frame["time_period"].tolist() == ["2025-10", "2025-11", "2025-12"]
    assert frame["obs_value"].tolist() == [119.89, 119.67, 119.76]
    assert frame["date"].dtype == "datetime64[ns]"
    assert set(frame["key"]) == {CPI}
    assert frame["title_fr"].iloc[0].startswith("Indice des prix à la consommation")


def test_parse_two_series_sorted_by_key():
    """This function checks that several series come sorted by key; missing attributes are NaN."""
    frame, _ = parse_structure_specific(load("series_two_and_unknown.xml"), ["IDBANK"])
    assert frame["idbank"].tolist() == [CPI, UNEMPLOYMENT]
    assert frame["time_period"].tolist() == ["2025-12", "2026-Q3"]
    assert frame["date"].tolist() == [
        pd.Timestamp("2025-12-01"),
        pd.Timestamp("2026-07-01"),
    ]
    assert pd.isna(frame.loc[1, "date_jo"])


def test_parse_made_up_frequencies():
    """This function checks that bimonthly and semi-annual labels, NaN values and rare attributes parse."""
    frame, _ = parse_structure_specific(
        load("series_made_up_frequencies.xml"), ["IDBANK"]
    )
    # The series without observations has no rows.
    assert sorted(set(frame["idbank"])) == ["999000001", "999000002", "999000003"]
    bimonthly = frame[frame["idbank"] == "999000001"]
    assert bimonthly["date"].dt.strftime("%Y-%m").tolist() == [
        "2026-01",
        "2026-03",
        "2026-05",
    ]
    assert math.isnan(bimonthly["obs_value"].iloc[-1])
    assert bimonthly["obs_status"].tolist() == ["A", "P", "O"]
    assert bimonthly["obs_rev"].tolist()[1] == "1"
    assert bimonthly["obs_conf"].tolist()[0] == "C"
    assert bimonthly["base_per"].iloc[0] == "2020"
    tail = list(frame.columns[-6:])
    assert tail == [
        "obs_status",
        "obs_qual",
        "obs_type",
        "obs_rev",
        "obs_conf",
        "date_jo",
    ]
    half = frame[frame["idbank"] == "999000002"]
    assert half["date"].dt.strftime("%Y-%m").tolist() == ["2025-07", "2026-01"]


def test_parse_flow_data_with_dimensions():
    """This function checks that a dataflow answer gets the key from the dimensions, in key order."""
    dims = ["FREQ", "INDICATEUR", "NATURE", "REF_AREA", "SEXE", "AGE", "UNIT_MEASURE", "CORRECTION", "SERIE_ARRETEE"]  # fmt: skip
    frame, columns = parse_structure_specific(load("data_chomage.xml"), dims)
    assert columns == [d.lower() for d in dims]
    assert list(frame.columns[: len(dims) + 3]) == [
        "key",
        *columns,
        "time_period",
        "date",
    ]
    assert frame["key"].iloc[0] == "T.CTTXC.TAUX.FE.0.00-.POURCENT.CVS.FALSE"
    assert frame["idbank"].iloc[0] == UNEMPLOYMENT
    assert frame["obs_value"].tolist() == [8.3, 8.2]


def test_parse_missing_dimension_is_blank():
    """This function checks that a dimension a series does not carry is an empty key part."""
    frame, _ = parse_structure_specific(
        load("series_cpi_last3.xml"), ["IDBANK", "NOPE"]
    )
    assert frame["key"].iloc[0] == f"{CPI}."


def test_parse_empty_dataset():
    """This function checks that a message without observations gives an empty frame."""
    text = load("series_made_up_frequencies.xml")
    start = text.index("<Series")
    end = text.index("</message:DataSet>")
    frame, dims = parse_structure_specific(text[:start] + text[end:], ["IDBANK"])
    assert frame.empty
    assert dims == ["idbank"]


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ("not xml", "not XML"),
        (load("error_no_results.xml"), "not a StructureSpecificData message"),
    ],
)
def test_parse_rejects_other_messages(body, match):
    """This function checks that anything but a StructureSpecificData message is an InseeError."""
    with pytest.raises(InseeError, match=match):
        parse_structure_specific(body, ["IDBANK"])
