"""Load and validate catalogue/metrics.yaml.

One function, `load_catalogue`, so every caller (tools, planner prompt, API, MCP
server) reads the same validated object. Results are cached per path.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from app.catalogue.models import Catalogue

DEFAULT_CATALOGUE_PATH = Path(__file__).resolve().parents[2] / "catalogue" / "metrics.yaml"


@lru_cache(maxsize=4)
def load_catalogue(path: Path = DEFAULT_CATALOGUE_PATH) -> Catalogue:
    """Parse and validate the catalogue. Raises pydantic.ValidationError if invalid."""
    with open(path) as f:
        return Catalogue.model_validate(yaml.safe_load(f))
