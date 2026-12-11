"""Tests for the StructureSpecificData parser and INSEE's period labels."""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd
import pytest

from insee.exceptions import InseeError
from insee.sdmx_data import (
    error_message,
    parse_structure_specific,
    period_bound,
    period_start,
)
from tests.conftest import CPI, UNEMPLOYMENT, load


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
    """Every INSEE frequency, bimonthly included, has a first day."""
    assert period_start(label) == pd.Timestamp(expected)


@pytest.mark.parametrize("label", ["2024-B7", "2024-B0", "nope", "2024-13"])
def test_period_start_unknown(label):
    """Anything else is not a period."""
    assert period_start(label) is None


def test_period_bound():
    """Bounds become INSEE's query values."""
    assert period_bound(None, "start", end=False) is None
    assert period_bound("2024-B2", "start", end=False) == "2024-03"
    assert period_bound("2024-B2", "end", end=True) == "2024-04"
    assert period_bound("2024-M06", "start", end=False) == "2024-06"
    assert period_bound("2024-q2", "start", end=False) == "2024-Q2"
    assert period_bound(" 2024 ", "start", end=False) == "2024"
    assert period_bound(dt.date(2024, 6, 3), "end", end=True) == "2024-06-03"


def test_period_bound_rejects_text():
    """A bound that is not a period is an error naming the argument."""
    with pytest.raises(ValueError, match=r"start='soon' is not a period"):
        period_bound("soon", "start", end=False)


def test_error_message():
    """INSEE's error messages give their code and text."""
    assert error_message(load("error_no_results.xml")) == (
        "100",
        "Aucun résultat ne correspond à cette requête.",
    )
    code, text = error_message(load("error_key_parts.xml")) or ("", "")
    assert code == "150"
    assert "expecting 9 got 2" in text


@pytest.mark.parametrize(
    "body",
    [
        "<html>ErrorMessage</html>",
        "plain text",
        "<broken ErrorMessage",
    ],
)
def test_error_message_other_bodies(body):
    """A body that is not an SDMX error message gives None."""
    assert error_message(body) is None


def test_parse_idbank_series():
    """The idbank answer becomes the typed long frame, oldest first."""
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
    """Several series come sorted by key; missing attributes are NaN."""
    frame, _ = parse_structure_specific(load("series_two_and_unknown.xml"), ["IDBANK"])
    assert frame["idbank"].tolist() == [CPI, UNEMPLOYMENT]
    assert frame["time_period"].tolist() == ["2025-12", "2026-Q3"]
    assert frame["date"].tolist() == [
        pd.Timestamp("2025-12-01"),
        pd.Timestamp("2026-07-01"),
    ]
    assert pd.isna(frame.loc[1, "date_jo"])


def test_parse_made_up_frequencies():
    """Bimonthly and semi-annual labels, NaN values and rare attributes."""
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
    """A dataflow answer gets the key from the dimensions, in key order."""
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
    """A dimension a series does not carry is an empty key part."""
    frame, _ = parse_structure_specific(
        load("series_cpi_last3.xml"), ["IDBANK", "NOPE"]
    )
    assert frame["key"].iloc[0] == f"{CPI}."


def test_parse_empty_dataset():
    """A message without observations gives an empty frame."""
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
    """Anything but a StructureSpecificData message is an InseeError."""
    with pytest.raises(InseeError, match=match):
        parse_structure_specific(body, ["IDBANK"])
