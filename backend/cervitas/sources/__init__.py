"""All data sources. Importing this package registers every source."""

from __future__ import annotations

from . import community, consultations, councils_web, funding, meetings, planning, roads  # noqa: F401  # noqa: F401
from .base import REGISTRY, Source, run_source

SOURCE_NAMES: dict[str, str] = {s.id: s.name for s in REGISTRY.values()} | {"community": "Community submission"}

__all__ = ["REGISTRY", "SOURCE_NAMES", "Source", "run_source"]
