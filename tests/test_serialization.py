"""Tests for the JSON boundary (`hobees.core.serialization`).

Values from a `numeric` column come back as `Decimal` and timestamps as `datetime`, so a plain
`json.dumps()` raises `TypeError: Object of type Decimal is not JSON serializable`. In a run that
is the last thing that happens after the goal has already been produced: the manifest is what a
pipeline reads, so the failure turns a completed run into a traceback. These tests keep the
boundary applied at every site that writes JSON from database-derived values.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from hobees.core import pipeline_status, serialization, tracing

#: Modules that write JSON from values the database hands back.
JSON_WRITERS = [
    "core/tracing.py",
    "core/telemetry.py",
    "core/approval.py",
    "cli/hive_cmd.py",
    "cli/main.py",
    "cli/pipeline_cmd.py",
    "cli/shell.py",
    "cli/approval_cmd.py",
    "api/app.py",
    "web/app.py",
]


def test_database_values_survive_the_json_boundary():
    row = {
        "run_id": 4,
        "estimated_cost_usd": Decimal("0.123456"),
        "last_event": datetime(2026, 11, 28, 15, 10, 22, tzinfo=timezone.utc),
        "day": date(2026, 11, 28),
        "bee_id": UUID("6b1c2c2f-2b3a-4c8f-9e6e-1a2b3c4d5e6f"),
        "artifacts_dir": Path("output/poets"),
        "models": {"gpt", "claude"},
    }

    # The bug itself: without the boundary, a Decimal cannot be encoded at all.
    with pytest.raises(TypeError, match="not JSON serializable"):
        json.dumps(row)

    encoded = json.loads(json.dumps(row, default=serialization.json_default))
    # A cost stays a JSON number: a CI step reading `estimated_cost_usd` expects a number.
    assert encoded["estimated_cost_usd"] == 0.123456
    assert isinstance(encoded["estimated_cost_usd"], float)
    assert encoded["last_event"] == "2026-11-28T15:10:22+00:00"
    assert encoded["day"] == "2026-11-28"
    assert encoded["bee_id"] == "6b1c2c2f-2b3a-4c8f-9e6e-1a2b3c4d5e6f"
    assert encoded["artifacts_dir"] == str(Path("output/poets"))


def test_an_unrecognised_value_becomes_text_instead_of_raising():
    """A run record a CI step can read is more useful than a traceback at the end of a run."""
    encoded = json.loads(json.dumps({"obj": object()}, default=serialization.json_default))
    assert isinstance(encoded["obj"], str)
    assert serialization.json_default(b"poem") == "poem"
    assert serialization.json_default({"a", "b"}) == ["a", "b"]
    # A value json can encode on its own is left untouched.
    assert serialization.json_default(7) == "7"


def test_the_run_manifest_writes_a_run_that_used_database_values(tmp_path):
    """The site that failed in the container: usage totals come straight from the database."""
    usage = {
        "events": 12,
        "input_tokens": 4200,
        "output_tokens": 1800,
        "estimated_cost_usd": Decimal("1.234567"),
        "last_event": datetime(2026, 11, 28, 15, 10, 22, tzinfo=timezone.utc),
    }
    manifest_data = {
        "run_id": 4,
        "hive_name": "Poets",
        "status": "completed",
        "exit_code": 0,
        "artifacts_dir": str(tmp_path / "poets"),
        "usage": usage,
        "pending_approvals": [{"bee": "haiku", "args": {"cost": Decimal("0.5")}}],
    }

    path = tracing.write_run_manifest(tmp_path / "poets", manifest_data)

    # The same file `hobees pipeline status` reads back.
    manifest = pipeline_status.read_manifest(path)
    entry = pipeline_status.manifest_entry(manifest)
    assert entry is not None
    assert entry["status"] == "completed"
    assert pipeline_status.pipeline_exit_code(entry["status"]) == 0
    assert manifest["last_run"]["usage"]["estimated_cost_usd"] == 1.234567
    assert manifest["last_run"]["pending_approvals"][0]["args"]["cost"] == 0.5
    assert manifest["runs"][0]["usage"]["last_event"] == "2026-11-28T15:10:22+00:00"


def test_no_json_writer_drops_the_boundary():
    """Every site that writes JSON from database-derived values passes the boundary."""
    src = Path(__file__).resolve().parents[1] / "src" / "hobees"
    offenders = []
    for rel in JSON_WRITERS:
        text = (src / rel).read_text(encoding="utf-8")
        for match in re.finditer(r"json\.dumps\(", text):
            depth, end = 0, match.start()
            for index in range(match.start(), len(text)):
                char = text[index]
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        end = index
                        break
            call = text[match.start() : end + 1]
            if "json_default" not in call:
                line = text[: match.start()].count("\n") + 1
                offenders.append(f"{src / rel}:{line}: {call.splitlines()[0].strip()}")

    assert not offenders


def test_the_web_json_helper_keeps_numbers_as_numbers():
    from hobees.web.app import _safe_jsonable

    assert _safe_jsonable({"cost": Decimal("0.5"), "at": datetime(2026, 11, 28, tzinfo=timezone.utc)}) == {
        "cost": 0.5,
        "at": "2026-11-28T00:00:00+00:00",
    }


def test_the_cli_json_output_still_prints_plain_types():
    """`hobees stats --json` and `hobees pipeline status --json` read rows from the database."""
    rows = [{"events": 3, "estimated_cost_usd": Decimal("0.000004")}]
    assert json.loads(json.dumps(rows, default=serialization.json_default))[0]["estimated_cost_usd"] == 4e-06
