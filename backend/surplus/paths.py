"""Where the web app and the data files live: inside the package on Lambda, at the repo root on a laptop."""
from __future__ import annotations

from pathlib import Path

PACKAGE = Path(__file__).resolve().parent


def asset_dir(name: str) -> Path:
    """`web` or `data`. scripts/deploy.py copies both into the package when it builds the Lambda bundle."""
    bundled = PACKAGE / name
    return bundled if bundled.is_dir() else PACKAGE.parents[1] / name
