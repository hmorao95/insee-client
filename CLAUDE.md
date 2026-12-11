# CLAUDE.md

This project's agent instructions live in [AGENTS.md](AGENTS.md). Read and follow
them.

@AGENTS.md

Key reminders for this repo:

- Run the full quality gate before committing (see AGENTS.md): ruff,
  ruff-format, codespell, deptry, interrogate, mypy, ty, pytest (pytest also
  checks the version agrees across pyproject, CITATION and the README), the
  Sphinx build and `uv lock --check`.
- Branch, open a PR, squash-merge when CI is green.
- Commit as the repository owner.
- Tests never hit INSEE: stub HTTP with `responses`, serving the recorded
  answers in `tests/fixtures`. The one `live` test is deselected by default.
- The service needs no key. Never commit secrets; any future credential comes
  from an environment variable.
- No response cache by default (`cache_dir=None`); keep it opt-in.
- Keep every request behind the throttle: INSEE allows 30 requests a minute.
- Releases bump the version in `pyproject.toml`, `CITATION.cff`,
  `src/insee/_version.py`, the README citation and `uv.lock` together.
- Citation and data terms: keep `CITATION.cff`, the README citation and the
  README "Data and terms" section up to date; cite INSEE as the source
  ("Insee, BDM/{dataflow}, extraction date").
