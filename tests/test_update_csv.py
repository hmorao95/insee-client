"""This module tests :meth:`insee.InseeClient.update_csv` on files that other programs or clients wrote."""

from __future__ import annotations  # For postponed evaluation of annotations

import re  # For matching file paths in messages
from pathlib import Path  # For the README with the repair lines

import pandas as pd  # For reading and rewriting the stored files
import pytest  # For parametrize and raises
import responses  # For mocking the INSEE web service
from wrapkit.incremental import SchemaChangeError  # For the column-change error

from insee import InseeClient  # For clients in both languages
from insee.cli import main  # For the update-csv command
from tests.conftest import (
    CPI,  # For the CPI idbank
    UNEMPLOYMENT,  # For the unemployment idbank
    serve_series,  # For made-up answers
)

# Two made-up series; December of the first is revised later.
FIRST = {
    CPI: {"2025-12": "119.76", "2025-11": "119.67"},
    UNEMPLOYMENT: {"2025-12": "8.2", "2025-11": "8.3"},
}
REVISED = {**FIRST, CPI: {"2025-12": "119.8", "2025-11": "119.67"}}


def _stored(path):
    """
    This function reads a stored file as text.

    Returns:
        The file's cells, unparsed.
    """
    return pd.read_csv(path, dtype=str)


def _repair_lines(*, day_first=False):
    """
    This function returns the README's lines that put the leading zeros back.

    Args:
        day_first: Add the line for dates with the day first, where the
            README says.

    Returns:
        The Python code under "A CSV saved by another program".
    """
    readme = (Path(__file__).parents[1] / "README.md").read_text("utf-8")
    section = readme.split("### A CSV saved by another program", 1)[1]
    lines, dates = (
        part.split("```", 1)[0] for part in section.split("```python\n")[1:3]
    )
    if not day_first:
        return lines
    before, after = lines.split("df = df.sort_values", 1)
    return f"{before}{dates}df = df.sort_values{after}"


# --------------------------------------------------------------------------- #
# Files saved by another program
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("idbanks", [None, [CPI, UNEMPLOYMENT]])
@responses.activate
def test_lost_zeros_are_refused(client, tmp_path, idbanks):
    """This function checks that idbanks without their zeros stop the update before any request."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    pd.read_csv(path).to_csv(path, index=False)
    before = path.read_bytes()
    responses.calls.reset()

    with pytest.raises(ValueError, match="1763852 is 001763852") as info:
        client.update_csv(path, idbanks)
    assert str(path) in str(info.value)
    assert "nine digits" in str(info.value)
    assert "is in the file as well" not in str(info.value)
    assert path.read_bytes() == before
    assert len(responses.calls) == 0


@responses.activate
def test_readme_lines_put_the_zeros_back(client, tmp_path, monkeypatch):
    """This function checks that the README's lines repair a file, which then updates as before."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = _stored(path)
    pd.read_csv(path).to_csv(path, index=False)

    exec(_repair_lines(), {})  # ruff: ignore[exec] - the README's own code
    pd.testing.assert_frame_equal(_stored(path), good)
    assert client.update_csv(path).empty
    serve_series(REVISED)
    assert client.update_csv(path)["value"].tolist() == [119.8]
    assert len(_stored(path)) == 4


@pytest.mark.parametrize("saved_again", [False, True])
@responses.activate
def test_readme_lines_remove_old_copies(client, tmp_path, monkeypatch, saved_again):
    """This function checks a file that holds each observation twice, as version 0.2.0 left it."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "france.csv"
    serve_series(REVISED)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = _stored(path)
    old = good.assign(idbank=good["idbank"].str.lstrip("0")).replace("119.8", "119.76")
    pd.concat([good, old]).to_csv(path, index=False)

    with pytest.raises(ValueError, match="001763852 is in the file as well"):
        client.update_csv(path)
    if saved_again:  # Both copies now carry the short number.
        pd.read_csv(path).to_csv(path, index=False)
        with pytest.raises(ValueError, match="1763852, 11818543 more than once"):
            client.update_csv(path)
    exec(_repair_lines(), {})  # ruff: ignore[exec] - the README's own code
    pd.testing.assert_frame_equal(_stored(path), good)
    assert client.update_csv(path).empty


@responses.activate
def test_readme_lines_keep_dates_of_the_short_copy(client, tmp_path, monkeypatch):
    """This function checks that a date found only under the short number is not lost."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = _stored(path)
    old = good.assign(idbank=good["idbank"].str.lstrip("0"))
    newer = good[(good["idbank"] != CPI) | (good["date"] != "2025-11-01")]
    pd.concat([newer, old]).to_csv(path, index=False)
    exec(_repair_lines(), {})  # ruff: ignore[exec] - the README's own code
    pd.testing.assert_frame_equal(_stored(path), good)


@responses.activate
def test_readme_line_for_dates(client, tmp_path, monkeypatch):
    """This function checks a file with short numbers and the day first, as a spreadsheet saves it."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = _stored(path)
    good.assign(
        idbank=good["idbank"].str.lstrip("0"),
        date=pd.to_datetime(good["date"]).dt.strftime("%d/%m/%Y"),
    ).to_csv(path, index=False)
    with pytest.raises(ValueError, match=r"1763852 is 001763852.*01/11/2025"):
        client.update_csv(path)
    exec(_repair_lines(day_first=True), {})  # ruff: ignore[exec] - the README's own code
    pd.testing.assert_frame_equal(_stored(path), good)
    assert client.update_csv(path).empty


@pytest.mark.parametrize("decimals", [".", ".0", ".00"])
@responses.activate
def test_decimal_idbank_is_refused_and_repaired(
    client, tmp_path, monkeypatch, decimals
):
    """This function checks an idbank column saved as decimals, as pandas does when a cell is blank."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = _stored(path)
    decimal = good["idbank"].str.lstrip("0") + decimals
    good.assign(idbank=decimal).to_csv(path, index=False)
    with pytest.raises(ValueError, match=rf"1763852{re.escape(decimals)} is {CPI}"):
        client.update_csv(path, CPI)
    exec(_repair_lines(), {})  # ruff: ignore[exec] - the README's own code
    pd.testing.assert_frame_equal(_stored(path), good)


@pytest.mark.parametrize("cell", ["1.2E+07", "", "cpi"])
@responses.activate
def test_idbank_without_its_digits(client, tmp_path, cell):
    """This function checks a number that cannot be completed: its rows are deleted and fetched again."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = path.read_bytes()
    stored = _stored(path)
    stored.loc[stored["idbank"] == UNEMPLOYMENT, "idbank"] = cell
    stored.to_csv(path, index=False)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="delete those rows") as info:
        client.update_csv(path, [CPI, UNEMPLOYMENT])
    assert (cell or "a blank") in str(info.value)
    assert path.read_bytes() == before

    # What the message says: delete the rows, then name the idbank.
    stored[stored["idbank"] == CPI].to_csv(path, index=False)
    assert client.update_csv(path, [CPI, UNEMPLOYMENT])["idbank"].unique() == [
        UNEMPLOYMENT
    ]
    assert path.read_bytes() == good


@responses.activate
def test_two_copies_under_one_idbank(client, tmp_path):
    """This function checks a file with a date twice, as padding both copies by hand leaves it."""
    path = tmp_path / "france.csv"
    serve_series(REVISED)
    client.update_csv(path, [CPI, UNEMPLOYMENT])
    good = path.read_bytes()
    stored = _stored(path)
    old = stored[stored["idbank"] == CPI].replace("119.8", "119.76")
    pd.concat([stored, old]).to_csv(path, index=False)
    with pytest.raises(ValueError, match=f"{CPI} more than once"):
        client.update_csv(path)
    stored[stored["idbank"] != CPI].to_csv(path, index=False)
    assert len(client.update_csv(path, [CPI, UNEMPLOYMENT])) == 2
    assert path.read_bytes() == good


@responses.activate
def test_dates_with_two_readings_in_the_file(client, tmp_path):
    """This function checks that dates a spreadsheet rewrote stop the update before any request."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    client.update_csv(path, CPI)
    text = path.read_text("utf-8").replace("2025-11-01", "01/11/2025")
    path.write_text(text, "utf-8")
    responses.calls.reset()
    with pytest.raises(ValueError, match=r"01/11/2025.*such as 2025-11-01"):
        client.update_csv(path)
    assert path.read_text("utf-8") == text
    assert len(responses.calls) == 0


@pytest.mark.parametrize("idbanks", [None, CPI])
@responses.activate
def test_file_of_another_shape(client, tmp_path, idbanks, capsys):
    """This function checks that a wide file is refused before any request, in one line on the command line."""
    path = tmp_path / "cpi.csv"
    serve_series(FIRST)
    client.write(client.series([CPI, UNEMPLOYMENT], wide=True), path)
    before = path.read_bytes()
    responses.calls.reset()
    with pytest.raises(SchemaChangeError, match=re.escape(str(path))) as info:
        client.update_csv(path, idbanks)
    assert f"date, {CPI}, {UNEMPLOYMENT}" in str(info.value)
    assert "date, idbank, title, value, unit" in str(info.value)

    with pytest.raises(SystemExit) as stopped:
        main(["update-csv", str(path), *([idbanks] if idbanks else [])])
    assert stopped.value.code == 1
    assert capsys.readouterr().err.splitlines() == [f"Error: {info.value}"]
    assert path.read_bytes() == before
    assert len(responses.calls) == 0


# --------------------------------------------------------------------------- #
# Titles
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("idbanks", [None, CPI])
@responses.activate
def test_titles_take_the_language_once(tmp_path, caplog, idbanks):
    """This function checks that another language changes the titles alone, in every row, with one warning."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    InseeClient(lang="fr").update_csv(path, [CPI, UNEMPLOYMENT])
    french = _stored(path)

    assert InseeClient().update_csv(path, idbanks).empty
    english = _stored(path)
    assert english["title"].unique().tolist() == [
        f"Title {CPI}",
        f"Title {UNEMPLOYMENT}",
    ]
    others = ["date", "idbank", "value", "unit"]
    pd.testing.assert_frame_equal(english[others], french[others])
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "2 series" in warnings[0]
    assert "English" in warnings[0]

    caplog.clear()
    written = path.read_bytes()
    responses.calls.reset()
    assert InseeClient().update_csv(path, idbanks).empty
    assert path.read_bytes() == written
    assert len(responses.calls) == 1
    assert not caplog.records


@responses.activate
def test_new_language_and_new_values(tmp_path):
    """This function checks that only new and revised values are reported when the language changes too."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    InseeClient(lang="fr").update_csv(path, [CPI, UNEMPLOYMENT])
    serve_series({**REVISED, UNEMPLOYMENT: {"2026-01": "8.1", "2025-12": "8.2"}})
    changed = InseeClient().update_csv(path)
    assert changed["idbank"].tolist() == [CPI, UNEMPLOYMENT]
    assert changed["value"].tolist() == [119.8, 8.1]
    stored = pd.read_csv(path, dtype={"idbank": str})
    # November of the second series is no longer sent: kept, under the new title.
    assert stored["value"].tolist() == [119.67, 119.8, 8.3, 8.2, 8.1]
    assert stored["title"].str.startswith("Title").all()


@responses.activate
def test_withdrawn_series_keeps_its_title(tmp_path):
    """This function checks that a series INSEE no longer knows does not stop a change of language."""
    path = tmp_path / "france.csv"
    serve_series(FIRST)
    InseeClient(lang="fr").update_csv(path, [CPI, UNEMPLOYMENT])
    serve_series({CPI: FIRST[CPI]})
    assert InseeClient().update_csv(path, CPI).empty
    assert _stored(path)["title"].unique().tolist() == [
        f"Title {CPI}",
        f"Titre {UNEMPLOYMENT}",
    ]
