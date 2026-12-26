# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-26

### Fixed

These faults are in every release so far. "Stored files" says how to recognise
a file made with one of them and what to do with it.

- `update_csv()` stored every observation a second time in a CSV that another
  program had saved without the leading zeros of its idbanks (`1763852` for
  `001763852`): pandas without `dtype=str` and spreadsheets do that. From then
  on only the nine-digit copy was updated. Such a file now raises a
  `ValueError` before any request and stays as it is; the same holds for any
  other text in the column `idbank` (`1763852.0`, `1.2E+07`, a blank), for an
  idbank that occurs twice at one date and for dates that are not written year
  first. *Stored files:* a file is affected if it holds idbanks shorter
  than nine digits, or if an idbank and a date occur twice. The rows under the
  short number have old values. The README, under "A CSV saved by another
  program", has the lines that remove them and put the zeros back.
- `update_csv()` on a file without an `idbank` column, such as a wide export,
  stopped with `KeyError: 'idbank'`, and the command line printed a traceback.
  It raises `wrapkit.incremental.SchemaChangeError`, with or without idbanks
  and before any request, and the command prints one line. *Stored files:* none
  was changed by this fault.
- `update_csv()` with a client in the other language than the file's reported
  every fetched observation as added or revised, although INSEE had changed no
  value, and left French and English titles in one file when only some of its
  series were updated. Now every stored row takes the title in the client's
  language, once, with one warning in the log, and only new and changed values
  are returned and counted. The titles of series not asked for take one more
  request per 400 of them. A series that INSEE renames is treated the same way.
  *Stored files:* a file is affected if some of its titles are in French and
  others in English. No value is wrong; run `update_csv(path)` once without
  idbanks to give it one language.
- The long frame of `series()` was not sorted by idbank, then date, as
  documented, when more than 400 idbanks were asked for in another than rising
  order. Each series was whole and in date order. *Stored files:* only the
  order of the series differs in a long file written with `write()` or `--out`.
  Tidy and wide files, and those of `update_csv()`, were always sorted.
- `RequestTooLargeError` left out the smaller queries that INSEE suggests in
  its answer. They now follow its first sentence in the message (up to 500
  characters), ready to pass to `data()`. *Stored files:* none concerned.
- With `lang="fr"`, `codes()` gave French names for the dimensions `FREQ`,
  `REF_AREA` and `UNIT_MEASURE` and English ones for the others. All names of
  `codes()`, `dimensions()` and `structure()` now follow the client's
  language, with the English name where INSEE gives no French one. With
  `lang="en"`, the default, nothing changes. *Stored files:* a list of codes
  or dimensions saved with `--lang fr` has English names in part; save it
  again if you use them.
- The documentation listed six of INSEE's ten observation statuses and called
  `A` "final" where INSEE says "normal value". Missing were `F` (forecast), `N`
  (not significant), `Q` (missing; suppressed) and `U` (low reliability), which
  most observations of the wholesale trade survey carry in the pandemic months
  of 2020. The column `obs_status` itself was always complete.
- On Windows, a table printed by the command line and redirected to a file or a
  pipe (`insee series 001763852 > cpi.csv`) had an empty line after every row.
  Files written with `--out` and `update-csv` are not concerned. *Stored
  files:* delete the empty lines or run the command again. pandas skips them,
  so its results are right.

### Changed

- `start` and `end` take a day in every spelling with one reading, not only
  `2026-11-13`: `20261113`, `2026/11/13`, `2026-11-13T00:00:00` and
  `13/11/2026` too. A day with two readings, such as `01/11/2026`, is refused
  as before, and the message names both.
- `update_csv()` runs on wrapkit's shared update, `update_frame`, instead of
  chaining `select_new`, `upsert` and `write_frame` itself. Apart from the
  corrections above, what it adds, keeps and returns is unchanged, and so is
  the file, sorted by idbank and date. Only its line endings change on Windows,
  from `\r\n` to `\n`, at the first update that finds something new. A stored
  file with other columns now raises `wrapkit.incremental.SchemaChangeError`
  and is left as it is, instead of being rewritten in the tidy columns.
- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`). Nothing changes for users of this package: 0.11 adds a
  shared update engine (`wrapkit.incremental.update_frame`) that a later release may use.
- Require wrapkit 0.10 (`wrapkit>=0.10,<0.11`). Every answer the client
  receives is now recorded with its time and hashes, and the client can record
  and replay snapshots of the raw answers. Files written through
  `wrapkit.io.write_frame` are now the same bytes on every run and operating
  system (CSV with `\n` line endings).

## [0.2.0] - 2026-12-18

### Changed

- Require wrapkit 0.9 (`wrapkit>=0.9,<0.10`).
- Require wrapkit 0.8 (`wrapkit>=0.8,<0.9`).
- `InseeClient` is built on wrapkit's `BaseClient` (`wrapkit.client`), which
  now provides the session handling (`close`, `with`), the User-Agent, the
  timeout, the throttle, the retries and the opt-in cache; this needs
  wrapkit 0.7 (`wrapkit>=0.7,<0.8`). The constructor, methods, return
  values, exceptions and their messages, the request log line, the rate
  limit and the CLI are unchanged. Small differences:
  - `repr(client)` reads `InseeClient(lang='en', timeout=60.0)`, and the
    client gains a `session` property and `user_agent` and `retries`
    attributes;
  - `base_url=""` now means the default URL;
  - a connection error is re-raised as the same `requests` exception type,
    without the original chained to it;
  - the cache stores answers in wrapkit's format under new file names, so
    entries written by earlier versions are not read (the answer is fetched
    again); a cache hit is logged with the URL
    (`Cache hit: https://api.insee.fr/series/BDM/...`) after the request's
    `GET` line.
- Require wrapkit 0.7 (`wrapkit>=0.7,<0.8`).
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- The documentation is published to GitHub Pages, at
  <https://hmorao95.github.io/insee-client/>: the Docs workflow deploys the
  site on pushes to `main` instead of keeping it as a run artifact.
- Code moved to the standard wrapper layout (`cli.py`, `client.py`,
  `exceptions.py`, ...): the Fire CLI (`InseeCLI`, `main`, `cli`) moved from
  `insee/__main__.py` to `insee/cli.py`, and `__version__` from the removed
  `insee/_version.py` to `insee/__init__.py`; `python -m insee` still works.
  The console script now targets `insee.cli:cli`. Public imports from `insee`
  are unchanged.
- Pre-commit hooks are pinned to commit SHAs (ruff and codespell at the
  versions in `uv.lock`) and now also run validate-pyproject, uv-lock, zizmor,
  actionlint and check-github-workflows.
- `.gitattributes` stores text files with LF endings; an `.editorconfig` and a
  pull request template were added.
- Every import carries a comment on what the module uses it for, and every
  docstring summary starts with "This module", "This class", "This method" or
  "This function".

### Security

- The workflows no longer keep the GitHub token in the checkout
  (`persist-credentials: false`), and Dependabot waits seven days after a
  release before proposing it (`cooldown`).

## [0.1.0] - 2026-12-11

### Added

- `InseeClient`, a typed wrapper over INSEE's BDM SDMX 2.1 web service
  (`https://api.insee.fr/series/BDM`, keyless), in English or French
  (`lang="en"` or `"fr"`), usable as a context manager.
- `series()`: series by idbank (`data/SERIES_BDM/...`), split into requests of
  400 idbanks, with `start` / `end`, `first_n` / `last_n`, and long (default),
  `tidy=True` or `wide=True` output, or `as_polars=True`. Unknown idbanks are
  logged; `SeriesNotFoundError` when none is known.
- `data()`: the series of a dataflow that match a key string or a mapping of
  dimension codes (`data/{dataflow}/{key}`), the key checked against the
  dataflow's structure first.
- `dataflows()` (with search, INSEE's English and French names, series counts
  and insee.fr pages), `structure()`, `dimensions()`, `codes()` and
  `codelist()`.
- A parser of SDMX-ML `StructureSpecificData` messages into wrapkit's typed
  long frame (`insee.sdmx_data`), keeping `OBS_STATUS`, `OBS_QUAL`, `OBS_TYPE`,
  `OBS_REV`, `OBS_CONF` and `DATE_JO`, and reading bimonthly periods
  (`2024-B1`); `wrapkit.sdmx` reads SDMX-CSV only, which INSEE does not offer.
- `write()` (CSV, Excel, Parquet or JSON) and `update_csv()` for idbank
  series.
- A 30-requests-a-minute throttle (`RATE_LIMIT`, INSEE's terms of use),
  retries for 429 and gateway errors, a challenge-page check
  (`BotChallengeError`), an optional on-disk cache (off by default), and
  `InseeError`, `InseeHTTPError` and `RequestTooLargeError`.
- The `insee` command line (python-fire): `series`, `data`, `dataflows`,
  `dimensions`, `codes`, `codelist` and `update-csv`, with `--out`, `--lang`,
  `--log-level`, `--log-file`, `--requests-per-second`, `--cache-dir` and
  `--no-cache`.
- Network-free test suite on recorded answers, one opt-in live test, Sphinx
  docs, CI, docs and release-triggered publish workflows.

[Unreleased]: https://github.com/hmorao95/insee-client/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/hmorao95/insee-client/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/hmorao95/insee-client/compare/ac63c9b98998...v0.2.0
[0.1.0]: https://github.com/hmorao95/insee-client/tree/ac63c9b98998
