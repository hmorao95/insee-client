"""
This module is the entry point, so that ``python -m insee`` works.

Delegates to :func:`insee.cli.cli`, the Fire command line, as the ``insee``
command installed by the package does.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from insee.cli import cli  # For the console script that python -m runs

if __name__ == "__main__":
    cli()
