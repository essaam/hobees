"""The JSON boundary for values that arrive from the database.

A PostgreSQL `numeric` column comes back as `Decimal` and a timestamp as `datetime`, so a run
manifest built from usage totals cannot be written with a plain `json.dumps()`: the run itself
succeeds, then the write raises `TypeError: Object of type Decimal is not JSON serializable` -
the same happens for `datetime`, `UUID` and `Path`. The manifest is what a pipeline reads, so
the failure lands on a completed run, after the goal has already been produced.

Numbers stay numbers here. `Decimal` is the right type for cost arithmetic in Python, so the
conversion happens only where a value is written as JSON: `json_default()` is the `default=`
argument for `json.dumps()`. Anything unrecognisable becomes text rather than raising - a run
record a CI step can read is more useful than a traceback at the point where the outcome is
being recorded.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from pathlib import PurePath
from typing import Any
from uuid import UUID


def json_default(value: Any) -> Any:
    """Render one value `json.dumps()` cannot encode on its own."""
    if isinstance(value, Decimal):
        # A JSON number, not a string: a pipeline reading `estimated_cost_usd` expects a number.
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (UUID, PurePath)):
        return str(value)
    if isinstance(value, (set, frozenset)):
        return sorted(str(item) for item in value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


__all__ = ["json_default"]
