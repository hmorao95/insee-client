"""This module tests the ``insee`` command line."""

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For an in-memory byte stream
import logging  # For the INFO level caplog captures
import sys  # For swapping the standard streams

import pandas as pd  # For reading the written CSV
import pytest  # For raises
import responses  # For mocking the INSEE web service

import insee.cli as cli_module  # For the UTF-8 pipes helper
from insee.cli import (
    _number,  # For the number check
    cli,  # For the console entry point
    main,  # For running commands
)
from tests.conftest import (
    CPI,  # For the CPI idbank
    FLOW,  # For the dataflow
    KEY,  # For the key
    UNEMPLOYMENT,  # For the unemployment idbank
    add_route,  # For mocked answers
    add_structure,  # For the structure answer
)


@responses.activate
def test_series_keeps_idbank_text(capsys):
    """This function checks that an idbank with leading zeros reaches INSEE unchanged."""
    add_route(
        f"data/SERIES_BDM/{CPI}+{UNEMPLOYMENT}",
        "series_two_and_unknown.xml",
        params={"startPeriod": "2020", "lastNObservations": "1"},
    )
    result = main(
        ["series", f"{CPI},{UNEMPLOYMENT}", "--start", "2020", "--last-n", "1"]
    )
    assert result.splitlines()[0].startswith("key,idbank,time_period,date,obs_value")
    assert CPI in capsys.readouterr().out


@responses.activate
def test_tables_have_no_blank_lines(capsys):
    """This function checks that a printed table has plain line ends and none after its last row, which Fire adds."""
    add_route("codelist/FR1/CL_PERIODICITE", "codelist_periodicite.xml")
    out = main(["codelist", "CL_PERIODICITE"])
    assert out.split("\n")[-1].startswith("T,Quarterly,")
    assert "\r" not in out
    assert len(out.splitlines()) == 6
    assert capsys.readouterr().out == f"{out}\n"


@responses.activate
def test_series_tidy_to_file(tmp_path):
    """This function checks that --tidy and --out write a file."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    out = tmp_path / "cpi.csv"
    result = main(["series", CPI, "--tidy", "--out", str(out)])
    assert result == f"Wrote 3 rows to {out}"
    assert list(pd.read_csv(out).columns) == [
        "date",
        "idbank",
        "title",
        "value",
        "unit",
    ]


@responses.activate
def test_bare_out_goes_to_outputs(tmp_path, monkeypatch):
    """This function checks that a bare file name is written under outputs/."""
    monkeypatch.chdir(tmp_path)
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    main(["series", CPI, "--wide", "--out", "cpi.json"])
    assert (tmp_path / "outputs" / "cpi.json").is_file()


@responses.activate
def test_data_and_structure_commands():
    """This function checks that the data, dimensions, codes and codelist commands print CSV."""
    add_structure()
    add_structure(codes=True)
    add_route(f"data/{FLOW}/{KEY}", "data_chomage.xml")
    add_route("codelist/FR1/CL_PERIODICITE", "codelist_periodicite.xml")
    assert "2026-07-01,T,CTTXC,TAUX,FE" in main(["data", FLOW, KEY, "--tidy"])
    assert main(["dimensions", FLOW]).splitlines()[1].startswith("1,FREQ,Frequency")
    assert "1,Men" in main(["codes", FLOW, "SEXE"])
    assert "B,Two-monthly" in main(["codelist", "CL_PERIODICITE"])


@responses.activate
def test_dataflows_command():
    """This function checks that the dataflows command searches the list."""
    add_route("dataflow/FR1/all", "dataflows.xml")
    text = main(["--lang", "fr", "dataflows", "--search", "paiements"])
    assert text.splitlines()[1].startswith("BALANCE-PAIEMENTS,Balance des paiements")


@responses.activate
def test_update_csv_command(tmp_path):
    """This function checks that the update-csv command reports the rows added."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    path = tmp_path / "cpi.csv"
    assert (
        main(["update-csv", str(path), CPI])
        == f"Added or revised 3 observations in {path}"
    )


@responses.activate
def test_cache_flags(tmp_path):
    """This function checks that --cache-dir caches; --no-cache turns it off."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    cache = str(tmp_path / "cache")
    main(["--cache-dir", cache, "series", CPI])
    main(["--cache-dir", cache, "series", CPI])
    assert len(responses.calls) == 1
    main(["--cache-dir", cache, "--no-cache", "series", CPI])
    assert len(responses.calls) == 2


@responses.activate
def test_errors_exit_1(capsys):
    """This function checks that an expected error prints one line and exits 1."""
    add_route(f"data/SERIES_BDM/{CPI}", "error_no_results.xml", status=404)
    with pytest.raises(SystemExit) as info:
        main(["series", CPI])
    assert info.value.code == 1
    assert "Error: Unknown INSEE idbank(s): 001763852" in capsys.readouterr().err


def test_bad_number_flag(capsys):
    """This function checks that a count that is not a whole number is refused."""
    with pytest.raises(SystemExit):
        main(["series", CPI, "--last-n", "many"])
    assert "--last-n must be a whole number" in capsys.readouterr().err
    assert _number(None, "x") is None


@responses.activate
def test_log_level(caplog):
    """This function checks that --log-level info shows the fetch summary."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    with caplog.at_level(logging.INFO, logger="insee"):
        main(["--log-level", "info", "series", CPI])
    assert "Fetched 3 observations for 1 series" in caplog.text


@responses.activate
def test_cli_entry_returns_none(monkeypatch):
    """This function checks that the console-script entry returns None, so a success exits 0."""
    add_route(f"data/SERIES_BDM/{CPI}", "series_cpi_last3.xml")
    monkeypatch.setattr(sys, "argv", ["insee", "series", CPI])
    assert cli() is None


def test_utf8_pipes(monkeypatch):
    """This function checks that redirected output is switched to UTF-8."""
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "__stdout__", stream)
    monkeypatch.setattr(sys, "__stderr__", stream)
    cli_module._utf8_pipes()
    assert stream.encoding == "utf-8"
