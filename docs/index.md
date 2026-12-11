# insee-client

A typed Python wrapper around INSEE's
[BDM time series web service](https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552)
(SDMX 2.1).

It fetches series by idbank or by dataflow and key, lists the dataflows and
reads their structure, and returns [pandas](https://pandas.pydata.org/)
DataFrames: a long frame with every SDMX attribute, the tidy shape (`date`,
dimensions, `value`, `unit`) or a wide pivot, with CSV/Excel/Parquet/JSON
export, incremental updates and a
[python-fire](https://github.com/google/python-fire) command line. Titles come
in English or French. No API key is required.

```python
from insee import InseeClient

with InseeClient(lang="en") as client:
    client.series("011818543", last_n=8, tidy=True)  # ILO unemployment rate
    client.data("CHOMAGE-TRIM-NATIONAL", "T.CTTXC..FE.0.00-...", start="2015")
```

The import name is `insee`; the distribution is `insee-client`.

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
glossary
changelog
```
