"""Module entry point, so that ``python -m insee`` works.

Delegates to :func:`insee.cli.cli`, the Fire command line, as the ``insee``
command installed by the package does.
"""

from __future__ import annotations

from insee.cli import cli

if __name__ == "__main__":
    cli()
