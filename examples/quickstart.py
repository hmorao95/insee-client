"""
This module is a runnable tour of insee-client (calls the live INSEE web service).

Run with ``uv run python examples/quickstart.py``. It sends six requests,
spaced two seconds apart (INSEE allows 30 a minute).
"""

from __future__ import annotations  # For postponed evaluation of annotations

from insee import InseeClient  # For the client the tour drives

CPI = "001763852"  # consumer price index, base 2015, excluding tobacco (stopped)
UNEMPLOYMENT = "011818543"  # ILO unemployment rate, France, quarterly, SA
FLOW = "CHOMAGE-TRIM-NATIONAL"

with InseeClient(lang="en") as client:
    # Two series by idbank, in the tidy shape.
    print(client.series([CPI, UNEMPLOYMENT], last_n=4, tidy=True))

    # The dataflows about unemployment.
    print(client.dataflows("unemployment")[["flow", "name", "series"]])

    # A dataflow's dimensions, then the codes of one of them.
    print(client.dimensions(FLOW))
    print(client.codes(FLOW, "SEXE"))

    # The unemployment rate of men and women, one column per series.
    print(
        client.data(
            FLOW,
            {"freq": "T", "indicateur": "CTTXC", "ref_area": "FE", "sexe": ["1", "2"]},
            start="2024",
            wide=True,
        )
    )
