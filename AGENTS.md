# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`insee-client` (import name `insee`, command `insee`) is a small, typed Python
wrapper around INSEE's BDM time series web service, an SDMX 2.1 REST service
at `https://api.insee.fr/series/BDM` (documented on INSEE's API portal,
<https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552>,
and in INSEE's user guide, June 2020). It fetches series by idbank and by
dataflow and key, lists dataflows and reads their structure, and returns a
long frame, the tidy frame shared with the author's other wrappers or a wide
pivot, with file export, incremental CSV updates and a python-fire CLI.

Layout:

- `src/insee/`: the package.
  - `client.py`: `InseeClient` (a subclass of wrapkit's `BaseClient`), the
    whole HTTP and data layer (requests, error mapping, idbank and key handling, the dataflow list and code list
    readers, incremental updates).
  - `sdmx_data.py`: the `StructureSpecificData` parser and INSEE's period
    labels (bimonthly `2024-B1`): the pieces `wrapkit.sdmx` lacks.
  - `exceptions.py`: `InseeError` and its subclasses.
  - `cli.py`: the Fire CLI (`InseeCLI`; `main`, which returns the
    command's value for callers and tests; `cli`, the console-script entry
    point, which returns `None` so a successful command exits 0 and switches
    redirected output to UTF-8).
  - `__main__.py`: only calls `insee.cli.cli`, so `python -m insee` works.
  - `__init__.py`: re-exports the public API and defines `__version__`;
    `py.typed` marks the package typed. The User-Agent reads the installed
    distribution's version (wrapkit's `BaseClient`).
- `tests/`: network-mocked pytest suite plus one `live` test (deselected by
  default); `tests/fixtures/` holds answers recorded on 2026-12-11, some
  trimmed, and one made-up file (see its `NOTICE.md`).
- `docs/`: the Sphinx site (built in CI, published to GitHub Pages).
- `examples/`: runnable examples (they call the live service).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12`): the client base class
(`wrapkit.client.BaseClient`: the session, `close` and `with`, the
User-Agent, the base URL, the timeout, the throttle, the retries and the
optional disk cache), the package logger and CLI logging, the CLI runner and
`set_parse_fns`/`resolve_out`, the tidy shape and polars conversion, the
incremental helpers, every file write (`wrapkit.io.write_frame`), and from
`wrapkit.sdmx`: XML parsing, dataflow references and keys (`parse_flow`,
`build_key`, `key_text`), the dataflow list, the structure message
(`parse_structure_xml`, `concept_name`), period bounds and the reshapes
(`to_tidy`, `to_wide`). Fix shared bugs there, release it, then raise the
bound here.

`InseeClient` declares its settings as `BaseClient` class attributes
(`RATE_LIMIT`, the retry policy without 500, `force_user_agent` so its
User-Agent is sent even through a caller's session, the six-hour cache TTL)
and overrides documented hooks: `_check` (the challenge check, the error
mapping and the XML check, letting INSEE's "no results" 404 through to
`_get`), `_cacheable` (successes only), `_announce` (the DEBUG line with the
URL-encoded query), `_throttle_key` (the base URL's `host[:port]`) and
`_repr_fields` (`repr` shows the language and the timeout).

What stays here, and is a candidate for wrapkit:

- `insee.sdmx_data.parse_structure_specific`: SDMX-ML `StructureSpecificData`
  to the typed long frame. `wrapkit.sdmx` reads only SDMX-CSV, which INSEE
  does not offer.
- Bimonthly periods (`YYYY-Bn`) in `period_start`/`period_bound`;
  `wrapkit.sdmx.period_start` returns `None` for them.
- `_parse_codelist`: a code-list-only structure message (`codelist/...`);
  `wrapkit.sdmx.parse_structure_xml` needs a dataflow in the message. Also
  the French names (wrapkit keeps only the English name of an item;
  `_in_french` puts the French ones into a structure) and the dataflows'
  annotations (series count, page URL).

## Setup

Managed with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run insee series 011818543 --last-n 4
```

`.python-version` pins the local environment to Python 3.12, the supported
floor. CI sets `UV_PYTHON` for each job. Keep that variable.

On Windows, deep checkout paths break mypy and deptry ("filename too long"):
run `git config core.longpaths true`, and point uv at a short environment path
with `UV_PROJECT_ENVIRONMENT`.

No API key is needed, for live use or for the tests.

## Quality gate (must pass before every commit)

CI runs exactly these; run them locally first:

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # also checks pyproject == CITATION == README
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
uv lock --check
```

`uv run pytest` also enforces test coverage >= 95% (`fail_under` in
`[tool.coverage.report]`). `docs/usage.md` mirrors the README from "Usage" to
"Errors": keep them in step.

`uv run pytest` deselects the one `live` test. `uv run pytest -m live` runs
that smoke test against INSEE (two requests plus one structure request, spaced
by the throttle); CI does not.

The pre-commit hooks run most of these checks too. Run them with
`uvx pre-commit run --all-files`, or `uvx pre-commit install` once to run them
on every commit. Every hook is pinned to a commit SHA; ruff and codespell match
the versions in `uv.lock`. Besides ruff, codespell, mypy, ty and the file
checks, they run validate-pyproject, uv-lock (the lockfile is current), zizmor
and actionlint (workflow security and correctness) and check-github-workflows
(the workflow schema).

Do not weaken the gate to make it pass. Fix the code, or if a rule is genuinely
wrong for a case, add a narrowly-scoped ignore with a comment explaining why.
French words that codespell mistakes for typos go in
`[tool.codespell] ignore-words-list`.

## The API, as found

Checked live on 11 December 2026 with seventeen small, sequential requests
(plus the API portal's own metadata).

### Limits and terms

- **30 requests a minute**, "indépendamment du volume réceptionné": the BDM
  API's terms of use (CGU, section 4, last changed 14 May 2020), on the API
  portal (the "CGU" page of the API). data.gouv.fr's page for the API says
  "30 appels / minute / IP".
- The portal's keyless plan ("Api BDM", `security: KEY_LESS`) has a gateway
  rate limit of **100 a minute**; answers carry `X-Rate-Limit-Limit: 100`,
  `X-Rate-Limit-Remaining` and `X-Rate-Limit-Reset` (epoch ms). The client
  follows the stricter terms: `RATE_LIMIT = RateLimit(per_minute=30)`, throttle
  key `api.insee.fr`, one request every 2 s. Keep every request behind the
  throttle.
- Terms of reuse (CGU section 2): free reuse, commercial too, without a
  licence, if the data are kept intact and cited as "Insee, BDM/{dataflow},
  date de l'extraction". INSEE's legal notice puts its data under the
  Licence Ouverte 2.0 (Etalab). Where API and insee.fr differ, insee.fr wins.
- No key, no sign-in (INSEE's 2020 guide still says the portal needs one; it
  no longer does). The old host `bdm.insee.fr/series/sdmx` is not used.
- No bot challenge was seen. `_check_challenge` raises `BotChallengeError` on
  an HTML page with challenge words; never add code that tries to pass one.

### Endpoints

- **Series by idbank:** `data/SERIES_BDM/{idbank}+{idbank}...`; at most 400
  idbanks a request (user guide). Unknown idbanks are dropped silently (HTTP
  200 with the others); all unknown gives 404, SDMX code 100. The answer is
  neither in the order asked for nor sorted (26 December 2026:
  `011818543+001763852+010565710` came back as 010565710, 001763852,
  011818543); `parse_structure_specific` sorts it.
- **Data by dataflow:** `data/{dataflow}/{key}`, `all` (or no key) for every
  series; `FR1,ID,1.0` also works as the dataflow. Keys need exactly one part
  per dimension (else 400, code 150). At most 2,000 series a query (user
  guide; the portal says 5,000); beyond that HTTP 413, code 510.
- Query parameters: `startPeriod`, `endPeriod` (years, `2013-S2`, `2010-Q3`,
  `1990-09`, and dates: `startPeriod=2025-05-15` kept 2025-Q3 onward for a
  quarterly series), `firstNObservations`, `lastNObservations`, `detail`
  (`full`, `dataonly`, `serieskeysonly`, `nodata`), `includeHistory` and
  `updatedAfter` (previous releases of a few series; not wrapped).
  `endPeriod=2025-B5` was refused (HTTP 400 with the text "404"), so the
  client sends a bimonthly bound as its months.
- **Formats:** SDMX-ML only: `StructureSpecificData` (default, and with
  `Accept: application/vnd.sdmx.structurespecificdata+xml;version=2.1`) or
  `GenericData`. **No SDMX-CSV**: `Accept: application/vnd.sdmx.data+csv` is
  ignored and XML comes back. Answers are `application/xml;charset=UTF-8`,
  gzip-compressed on request, `Cache-Control: no-cache`.
- **StructureSpecificData:** each `Series` element (no namespace) carries the
  dimensions and series attributes as XML attributes (`IDBANK`, `FREQ`,
  `TITLE_FR`, `TITLE_EN`, `LAST_UPDATE`, `UNIT_MEASURE`, `UNIT_MULT`,
  `REF_AREA`, `DECIMALS`, `BASE_PER` when set); for `SERIES_BDM` only `IDBANK`
  is a dimension. `Obs` children carry `TIME_PERIOD`, `OBS_VALUE`
  (`NaN` when missing), `OBS_STATUS`, `OBS_QUAL`, `OBS_TYPE` and optionally
  `OBS_REV`, `OBS_CONF`, `DATE_JO`. Observations are **newest first**.
- **Periods:** `2024`, `2024-S1`, `2024-Q1`, `2024-B1` (bimonthly, B1 =
  January-February) and `2024-01`. The frequency code for quarterly is `T`
  (trimestriel), not `Q`; the period label still says `Q`.
- **Dataflow list:** `dataflow/FR1/all` (229 dataflows, 205 kB, 14 kB
  gzipped), with French and English names and two annotations each: the
  insee.fr page (`AnnotationURL`) and "Nombre de séries : N". `SERIES_BDM`
  holds 187,177 series.
- **Structure:** `dataflow/FR1/{id}?references=datastructure` (30 kB) gives
  the dataflow and its data structure; `references=all` (575 kB for
  `CHOMAGE-TRIM-NATIONAL`) adds the concept scheme (all INSEE concepts),
  the category scheme and the code lists, **whole** (CL_INDICATEUR has 1,358
  codes) and **without** the lists shared by all dataflows: `CL_PERIODICITE`
  (`FREQ`), `CL_ZONE_GEO` (`REF_AREA`), `CL_UNITE` (`UNIT_MEASURE`). Those
  come from `codelist/FR1/{id}`. `datastructure/FR1/{id}?references=children`
  has no dataflow element, so wrapkit cannot read it. There is no content
  constraint (no availability). `TIME_PERIOD` is position 1 and the
  dimensions start at 2.
- `codelist/FR1/CL_FREQ` does not exist (404): the frequency list is
  `CL_PERIODICITE` (A, B, M, S, T).

### Errors (SDMX-ML `mes:Error` bodies)

- **404, code 100** "Aucun résultat ne correspond à cette requête.": nothing
  matches. `data()` returns an empty frame; `series()` raises
  `SeriesNotFoundError` when no idbank is known (without bounds).
- **400, code 150** "Not enough key values in query, expecting 9 got 2".
- **500, code 500** "Une erreur inattendue est survenue.": what an unknown
  dataflow gets on a data query. Deterministic, so 500 is not retried
  (`RETRY_POLICY` retries 429, 502, 503 and 504); the message adds a hint.
- **413, code 510**: too large (`RequestTooLargeError`). Seen live on
  25 December 2026 for `data/COM-EXT/all?lastNObservations=2` (2,781 series):
  four `Text` elements, the refusal, "Vous pouvez utiliser les requêtes
  suivantes pour découper la réponse :" and one path for each half,
  `/data/COM-EXT/.........TRUE` and `/data/COM-EXT/.........FALSE`.
- **429**: not seen.

## Conventions

- **Docstrings**: Google style; `interrogate` and the ruff `D`/`DOC` rules
  enforce this. Comment non-obvious lines.
- **Typing**: `mypy --strict` and `ty check` must pass; annotate everything.
- **Exceptions**: assign the message to a `msg` variable, then `raise` (ruff
  `EM`). Package errors derive from `InseeError`; a bad argument is a
  `ValueError`.
- **HTTP**: every request goes through `InseeClient._get`, which sends it
  with `BaseClient._send`: cache lookup (only when opted in), the shared
  `Throttle`, the retries, UTF-8, `_check` (the challenge check, error
  mapping, the XML check), cache store (successes only, `_cacheable`). `_get`
  turns "no results" into `None` (`missing_ok`) or an error.
- **XML**: parsed with the standard library through `wrapkit.sdmx.parse_xml`,
  whose docstring explains why that is safe.
- **Cache**: off by default (`cache_dir=None`, the owner's rule). Keep it so.
  The in-memory memos (dataflow list, structures) are per client.
- **Secrets**: the service needs none. If a credential is ever required, read
  it from an environment variable; never commit, log or cache it.
- **CLI**: idbanks, keys, periods and paths are parsed as text
  (`set_parse_fns`), so `001763852` keeps its zeros.

## Writing for human readers

Code comments, docstrings, the docs, changelog entries, commit messages and PR
descriptions are read later by someone who was not in the session that wrote
them. Write for that person.

- Base what you write on the final code and on facts you have checked. Start
  with the behaviour a user sees, or the problem being fixed, then explain the
  implementation. Use the real names of functions, files and parameters.
- Leave out discarded alternatives, intermediate edits, which tools or local
  commands were run, branch or draft status and the history of the session,
  unless the reader needs them.
- A PR description says what changed and why. Don't list the checks CI already
  runs; add what a reviewer cannot see in CI, such as a run against the live
  API or a decision about the data terms.
- Keep existing comments that are still useful; change them only when your
  change makes them wrong.
- Before finishing, reread each text you changed as someone without the
  session's context.

## Code review

- Be thorough. Report bugs, regressions, missing or weak tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings, order them from most to least severe, give the file and
  line of each and mark each one blocking or non-blocking.
- Review the change: don't report unrelated problems that were already there.
  The rules in this guide that only concern an agent's workflow don't apply to
  human authors.

## Tests

- Never hit the network in the default run. Register routes with
  `tests/conftest.py`'s `add_route` (a fixture name or a body) and
  `add_structure`; unregistered URLs fail the test.
- `tests/conftest.py` loads `wrapkit.testing` (`pytest_plugins`). Its autouse
  fixtures record wrapkit's sleeps (`sleeps`, from `wrapkit_sleeps`), reset
  the shared throttle (`wrapkit_fresh_throttles`), point the home directory
  at a temporary folder (`isolated_home`) and undo CLI logging
  (`cli_logger_fixture`). `wrapkit.testing`'s `FakeSession` records what a
  request sends.
- CLI tests drive `insee.cli.main([...])` with an argv list.
- New fixtures: keep them small, list them in `tests/fixtures/NOTICE.md`,
  saying whether they were trimmed or made up.

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release (the
author e-mail is the GitHub no-reply address), and keep the README "Data and
terms" section true: the MIT License covers the code only, INSEE's terms are
stated and the data are credited as "Insee, BDM/{dataflow}, date de
l'extraction", and no data is shipped in the package (the sdist and wheel
leave `tests/` out).

## Git and releases

- Work on a branch (`feature/…`, `fix/…`, `chore/…`), open a PR, and
  squash-merge once CI is green.
- **Commit as the repo owner.** Do not skip hooks or bypass signing.
- **Releasing** (SemVer): move the `[Unreleased]` changelog items under a new
  version; bump the version in `pyproject.toml`, `CITATION.cff`
  (`version`, `date-released`), `src/insee/__init__.py`, the README citation
  and `uv.lock`; commit, push, wait for CI; `git tag -a vX.Y.Z` and
  `gh release create vX.Y.Z`.
- Publishing a GitHub release runs `.github/workflows/publish.yml` (no manual
  trigger): it checks that the tag, `pyproject.toml`, `CITATION.cff` and
  `__version__` agree, then `uv build` and `uv publish` through PyPI Trusted
  Publishing (environment `pypi`). Actions are pinned to commit SHAs;
  Dependabot keeps them current, proposing a release once it is seven days old
  (`cooldown` in `.github/dependabot.yml`).
