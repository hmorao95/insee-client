"""One smoke test against the real INSEE web service (opt in with ``-m live``)."""

from __future__ import annotations

import pytest

from insee import InseeClient


@pytest.mark.live
def test_live_unemployment_rate():
    """Two requests: the ILO unemployment rate by idbank, then by dataflow key."""
    with InseeClient() as client:
        by_idbank = client.series("011818543", last_n=4, tidy=True)
        by_key = client.data("CHOMAGE-TRIM-NATIONAL", "T.CTTXC..FE.0.00-...", last_n=4)
    assert len(by_idbank) == 4
    assert by_idbank["unit"].unique().tolist() == ["POURCENT"]
    assert by_key["idbank"].unique().tolist() == ["011818543"]
    assert by_key["obs_value"].tolist() == by_idbank["value"].tolist()
