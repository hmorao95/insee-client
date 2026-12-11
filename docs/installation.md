# Installation

Requires Python 3.12 or newer.

```bash
uv add insee-client
# or
pip install insee-client
```

To work on the package itself, clone it and let uv create the environment:

```bash
git clone https://github.com/hmorao95/insee-client.git
cd insee-client
uv sync
uv run insee series 011818543 --last-n 4
```

## Optional extras

`as_polars=True` needs [polars](https://pola.rs/), an optional extra:

```bash
uv add "insee-client[polars]"
# or
pip install "insee-client[polars]"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

INSEE's BDM service has a keyless plan: no key or other secret is needed, for
live use or for the test suite.

## Building these docs

```bash
uv run --group docs sphinx-build docs docs/_build/html
```

Then open `docs/_build/html/index.html`.
