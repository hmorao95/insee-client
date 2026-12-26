# insee-client
*This project is independent and not affiliated with or endorsed by INSEE.*
*It was built to make research data extraction from INSEE less burdensome and more reproducible: every request is rate-limited, logged and recorded with its provenance.*

[![Tests](https://github.com/hmorao95/insee-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/insee-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/insee-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/insee-client/actions/workflows/docs.yml)
[![PyPI](https://img.shields.io/pypi/v/insee-client.svg)](https://pypi.org/project/insee-client/)
[![Downloads](https://static.pepy.tech/badge/insee-client/month)](https://pepy.tech/projects/insee-client)
[![GitHub release](https://img.shields.io/github/v/release/hmorao95/insee-client)](https://github.com/hmorao95/insee-client/releases)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)

A typed Python wrapper around INSEE's
[BDM time series web service](https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552)
("Séries chronologiques").

INSEE, the French statistics office, publishes about 190,000 macro-economic
series in its BDM (Banque de données macro-économiques): consumer prices,
industrial production, national accounts, unemployment, business surveys,
sustainable development goals and more, grouped in some 230 dataflows. The
service speaks SDMX 2.1 and answers in SDMX-ML. This wrapper:

- Fetches series **by idbank** (`series`), INSEE's nine-digit series
  identifier and the usual way to use the BDM, from any dataflow at once; long
  lists are split into requests of 400.
- Fetches the series of a **dataflow by key** (`data`), from a key string or a
  mapping of dimension codes checked against the dataflow's structure.
- Lists the dataflows (`dataflows`) and reads their dimensions and code lists
  (`structure`, `dimensions`, `codes`, `codelist`).
- Returns a long frame that keeps every attribute (`OBS_STATUS`, `OBS_QUAL`,
  `LAST_UPDATE`, ...), the tidy shape shared with the author's other
  wrappers, or a wide pivot, in pandas or polars. Every INSEE frequency is
  dated, bimonthly (`2024-B3`) included.
- Writes CSV, Excel, Parquet or JSON and keeps a CSV up to date.
- Keeps to INSEE's 30 requests a minute, retries transient failures and can
  cache answers on disk (off by default).
- Is fully typed (strict `mypy` and `ty`, PEP 561 `py.typed`).

No API key required: the service has a keyless plan.

## Installation

Python 3.12 or newer is required.

```bash
uv add insee-client
# or
pip install insee-client
```

Try it: the latest ILO unemployment rate for France, then the consumer price
index since 2020 as a CSV.

```bash
insee series 011818543 --last-n 4 --tidy
insee series 001763852 --start 2020 --out cpi.csv
```

## Usage

```python
from insee import InseeClient

# Use as a context manager so the HTTP session is closed for you.
with InseeClient(lang="en") as client:
    # Series by idbank: one, several joined by "+" or ",", or a list.
    client.series("011818543", last_n=8)
    client.series(["001763852", "011818543"], start="2020", tidy=True)

    # The dataflows, then one dataflow's dimensions and codes.
    client.dataflows("unemployment")
    client.dimensions("CHOMAGE-TRIM-NATIONAL")
    client.codes("CHOMAGE-TRIM-NATIONAL", "SEXE")

    # A dataflow by key (one part per dimension, empty for any) ...
    client.data("CHOMAGE-TRIM-NATIONAL", "T.CTTXC..FE.0.00-...", start="2015")
    # ... or by a mapping of dimension codes, in any order.
    client.data(
        "CHOMAGE-TRIM-NATIONAL",
        {"freq": "T", "indicateur": "CTTXC", "ref_area": "FE", "sexe": ["1", "2"]},
        tidy=True,
    )

    # Files, by extension.
    frame = client.series("001763852", start="2020", tidy=True)
    client.write(frame, "cpi.xlsx")
```

What the options mean:

- `idbanks`: one idbank (`"001763852"`), several joined by `+` or `,`, or a
  list. An idbank is nine digits; a shorter number (a spreadsheet that dropped
  the leading zeros, or an `int`) is padded. Idbanks appear on every series
  page of insee.fr.
- `flow`: a dataflow id such as `CHOMAGE-TRIM-NATIONAL` (see `dataflows()`);
  `FR1,ID` and `FR1,ID,1.0` work too.
- `key`: one part per dimension in the order of `dimensions(flow)`, joined by
  dots; an empty part matches any code, `+` joins several
  (`T.CTTXC..FE+FM.0.00-...`). A mapping names the dimensions instead, in any
  case and order; those left out match any code. `None` asks for every series
  of the dataflow.
- `start`, `end`: the first and last period, both inclusive: `2020`,
  `2020-S1`, `2020-Q2`, `2020-B3` (sent as its months), `2020-06`, or a date
  (a date object or text such as `2020-06-03`). A day with two readings, such
  as `03/06/2020`, is refused.
- `first_n`, `last_n`: the oldest or latest N observations of each series.
- `lang`: the language of series titles and of the names of dataflows,
  dimensions and codes, `"en"` (default) or `"fr"`. Where INSEE gives no name
  in that language you get the other one. `dataflows()` and `codelist()` give
  both.

## Output shapes

The default, long frame has one row per series and observation:

| Column | Content |
|---|---|
| `key` | The idbank for `series`; the dimension codes joined by dots for `data` |
| dimensions | `idbank` for `series`; each dimension of the dataflow for `data` (`freq`, `indicateur`, `ref_area`, ...) |
| `time_period` | INSEE's period label: `2024`, `2024-S1`, `2024-Q1`, `2024-B1`, `2024-01` |
| `date` | `datetime64[ns]`, the period's first day (`2024-B2` is 2024-03-01) |
| `obs_value` | `float64`; `NaN` where INSEE has no value (it writes `NaN`) |
| series attributes | `idbank`, `freq`, `title_fr`, `title_en`, `last_update`, `unit_measure`, `unit_mult`, `ref_area`, `decimals`, and `base_per` when INSEE sends it (text) |
| observation attributes | `obs_status`, `obs_qual`, `obs_type`, and `obs_rev`, `obs_conf`, `date_jo` when sent (text) |

`OBS_STATUS` has ten values, here in INSEE's words
(`client.codelist("CL_OBS_STATUS")` gives them in both languages):

| Status | Meaning |
|---|---|
| `A` | Normal value |
| `E` | Estimated value |
| `F` | Forecast value |
| `N` | Not significant value |
| `O` | Missing value |
| `P` | Provisional value |
| `Q` | Missing value; suppressed (in French: covered by statistical secrecy) |
| `R` | Revised value |
| `SD` | Semi-final value |
| `U` | Low reliability value (in French: "valeur atypique", an unusual value) |

Look at the status before you use the values: most observations of the
wholesale trade survey (`ENQ-CONJ-COM-GROS`) from March to December 2020, for
example, are `U`. Only the long frame has it; the tidy and wide shapes and the
files of `update_csv()` do not.

`OBS_QUAL` is `DEF` (final), `P`, `SD`, `E` or `F` (forecast). `DATE_JO` is the
date of publication in the Journal officiel. Rows are sorted by key, then date.

`tidy=True` gives the shape shared with the author's other wrappers: `date`,
the dimensions (`idbank` and `title` for `series`, the dataflow's dimensions
for `data`), `value` and `unit` (`UNIT_MEASURE`, with `UNIT_MULT` folded in:
`EUROS millions`). `wide=True` gives `date` plus one column per series key.
`as_polars=True` returns a `polars.DataFrame` (install the `polars` extra:
`pip install "insee-client[polars]"`).

## Unknown idbanks

INSEE leaves unknown idbanks out of its answer without an error. The client
logs a warning naming those it got nothing for, and raises
`SeriesNotFoundError` when none of them is known.

## Incremental updates

`update_csv()` keeps a tidy CSV of idbank series current. The first run
writes the series; later runs fetch them again (one request per 400 idbanks),
add new periods and overwrite values INSEE has revised. If nothing changed,
the file is not touched. The update is wrapkit's `update_frame`: the file is
sorted by idbank and date and has the same bytes on every run. A stored file
with other columns, such as a wide one, raises
`wrapkit.incremental.SchemaChangeError` (a `ValueError`) before any request and
is left as it is.

```python
client = InseeClient()
client.update_csv("france.csv", ["001763852", "011818543"])  # first run
changed = client.update_csv("france.csv")  # later: the rows added or revised
```

The titles in the file are those INSEE has now, in the client's language. After
a run with another `lang`, or when INSEE has renamed a series, every row takes
its current title, once, and a warning in the log says so. The titles of series
you did not ask for come with one more request per 400 of them. A new title is
not a revision: `update_csv()` returns, and the command line counts, only new
and changed values.

### A CSV saved by another program

Idbanks are text: `001763852`, not 1763852. A spreadsheet, or pandas without
`dtype=str`, reads them as numbers and drops the leading zeros when it saves
the file. `update_csv()` refuses such a file with a `ValueError`, before any
request, because it would store those series a second time. These lines put the
zeros back:

```python
import pandas as pd

path = "france.csv"
df = pd.read_csv(path, dtype=str)
nine = df["idbank"].str.replace(r"\.0*$", "", regex=True).str.zfill(9)
# Where a date is there under both spellings, the row with nine digits comes first.
df = df.assign(short=df["idbank"] != nine, idbank=nine)
# Where both copies are short, the first one in the file stays first: it is the
# current one, since update_csv() sorts 001763852 before 1763852.
df = df.sort_values(["idbank", "date", "short"], kind="stable")
df = df.drop_duplicates(["idbank", "date"]).drop(columns="short")
df.to_csv(path, index=False)
```

A file holds both spellings if version 0.2.0 or earlier updated it after the
zeros were lost. The rows under the short number are then old copies: their
values were never updated again. If such a file was saved by a spreadsheet once
more, both copies have the short number.

A number such as `1.2E+07` has lost digits and cannot be completed: delete its
rows and name the idbank in the next update, which fetches the series whole.

Dates that a spreadsheet rewrote, such as `01/11/2025`, are refused too: write
them year first (`2025-11-01`). This line does it for dates with the day first
(`"%m/%d/%Y"` is for the month first); put it before the one with `sort_values`:

```python
df["date"] = pd.to_datetime(df["date"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d")
```

Any such file can also be deleted and created again, since INSEE sends every
series from its first observation.

## Cache

There is no cache by default: every call asks INSEE, so you always get its
current data. To keep answers on disk for six hours, pass a folder with
`cache_dir="..."` (CLI `--cache-dir`), or
`cache_dir=wrapkit.cache.DEFAULT_CACHE_DIR` for `~/.cache/insee`. Only
successful answers are stored, unaltered.

## Request limits

INSEE's terms of use for the BDM API (section 4, on the
[API portal](https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552),
read 11 December 2026) allow **30 requests a minute**, whatever their size.
The keyless gateway plan itself counts 100 a minute (`X-Rate-Limit-Limit`),
but the terms are stricter and are the rule followed: the client sends at
most one request every 2 seconds (`insee.RATE_LIMIT`). Every request waits
its turn, retries included; cache hits do not. All clients in one Python
process share the budget; separate processes are not coordinated.

INSEE also limits the size of one answer: at most 400 idbanks (the client
splits longer lists) and a few thousand series per dataflow query (INSEE's
guide says 2,000, its portal 5,000); beyond that INSEE answers HTTP 413
(`RequestTooLargeError`): narrow the key, or use the smaller queries that INSEE
suggests and the error message shows. For `/data/COM-EXT/.........TRUE`, that
is `client.data("COM-EXT", ".........TRUE")`.

HTTP 429 and gateway errors (502, 503, 504) and dropped connections are
retried up to four times with a growing pause. To go slower, pass a lower
rate; asking for more than 0.5 requests a second raises
`wrapkit.http.RateLimitError` (a `ValueError`):

```python
InseeClient(requests_per_second=0.2)  # one request every 5 s
```

## Command line

The CLI is generated from the library with
[python-fire](https://github.com/google/python-fire). Run `insee --help` to see
every subcommand (`python -m insee` works too; inside a uv project, prefix
with `uv run`). Tables print as CSV, or go to a file with `--out` (a bare file
name is written under `outputs/`).

```bash
# Series by idbank (join several with "," or "+")
insee series 001763852,011818543 --start 2020
insee series 011818543 --last-n 8 --tidy --out unemployment.xlsx

# Dataflows, dimensions and codes
insee dataflows --search chomage
insee dimensions CHOMAGE-TRIM-NATIONAL
insee codes CHOMAGE-TRIM-NATIONAL SEXE
insee codelist CL_PERIODICITE

# A dataflow by key
insee data CHOMAGE-TRIM-NATIONAL T.CTTXC..FE.0.00-... --start 2015 --wide

# Keep a CSV up to date
insee update-csv france.csv 001763852,011818543

# French titles, progress on stderr and a full debug log
insee --lang fr series 001763852 --last-n 3 --log-level info --log-file insee.log
```

An unknown idbank, a service error or an invalid argument prints a one-line
`Error: ...` message and exits with status 1; the traceback goes to the log.

## Logging

The library logs to the `insee` logger and stays silent until you attach a
handler: each request (its path and query, HTTP status and time) and cache
hits at `DEBUG`, unknown idbanks at `WARNING`, one summary per fetch at
`INFO`.

```python
import logging

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("insee").setLevel(logging.INFO)
```

## Errors

Every package error derives from `insee.InseeError`. A refused request raises
`insee.InseeHTTPError` (with `status_code`, `url`, INSEE's SDMX error `code`
and its message in `detail`), a too-large query `insee.RequestTooLargeError`,
idbanks INSEE knows none of `insee.SeriesNotFoundError` (with `.idbanks`), and
a challenge page instead of data `insee.BotChallengeError`: the client never
tries to get past one. A query that matches nothing in a dataflow returns an
empty frame. INSEE answers HTTP 500 to a data query on an unknown dataflow;
the message says so.

## Documentation

A Sphinx site (installation, usage guide, API reference, glossary and
changelog) lives in `docs/`. Build it with
`uv run --group docs sphinx-build docs docs/_build/html`, then open
`docs/_build/html/index.html`. CI builds it on every push and pull request,
with warnings as errors and publishes it to
<https://hmorao95.github.io/insee-client/> from `main`.

## Development

See AGENTS.md for the conventions and the full quality gate, which CI runs on
every push and pull request:

```bash
uv sync                                                 # .venv with the dev + typing groups
uv run ruff check .                                     # lint
uv run ruff format --check .                            # formatting
uv run codespell src tests docs README.md CHANGELOG.md  # spelling
uv run deptry src                                       # dependency hygiene
uv run interrogate -c pyproject.toml src tests          # docstring coverage >= 95%
uv run mypy                                             # strict type checking
uv run ty check                                         # second type checker
uv run pytest                                           # tests + coverage >= 95%
uv run --group docs sphinx-build -W -b html docs docs/_build/html  # docs site
uv lock --check                                         # lock file current
```

The tests never touch the network: they stub HTTP with
[`responses`](https://github.com/getsentry/responses) and serve small answers
recorded from the service (`tests/fixtures`). `uv run pytest -m live` runs one
smoke test against INSEE (two requests).

In a clone, `uv sync` uses Python 3.12, set in `.python-version`.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *insee-client* (version 0.3.0). https://github.com/hmorao95/insee-client

Please also credit the data source, INSEE (see below).

## Data and terms

The MIT License covers this code only, not the data. The data come from
INSEE's BDM. The API's terms of use (on the
[API portal](https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552),
last changed 14 May 2020, read 11 December 2026) allow reuse of the data,
commercial reuse included, without a licence, provided the data are kept
intact and the source is cited precisely as "Insee, BDM/{dataflow},
extraction date", for example "Insee, BDM/IPI-2010, extraction au 14/5/2020";
a link to the documentation of the sources and concepts is strongly
recommended. INSEE's [legal notice](https://www.insee.fr/fr/information/2008466)
puts its published data under the
[Licence Ouverte / Open Licence 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/)
(Etalab), with the credit "Source : Insee" and the date of last update. Where
the data on the API and on insee.fr differ, insee.fr is the reference. The
terms also cap use at 30 requests a minute (see [Request limits](#request-limits)).

For example: "Source: Insee, BDM/SERIES_BDM (idbank 001763852), extracted on
11 December 2026". The package ships no data; the test fixtures are a few
answers of the service, some trimmed, and one made-up file, kept for the
tests and left out of the published package (see `tests/fixtures/NOTICE.md`).
Not affiliated with or endorsed by INSEE.
