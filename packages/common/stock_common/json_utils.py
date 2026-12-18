"""JSON helpers that never raise on malformed persisted payloads."""

from __future__ import annotations

import json
from typing import Any


def dumps_json(value: Any) -> str:
    """Serialise a value deterministically for storage."""
    return json.dumps(value, ensure_ascii=True, default=str, sort_keys=False)


def loads_json(raw: str | None, default: Any = None) -> Any:
    """Parse the raw value and fall back to the default on malformed input."""
    if not raw:
        return {} if default is None else default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {} if default is None else default


def loads_json_list(raw: str | None) -> list[str]:
    """Parse the raw value into a list of strings, tolerating malformed input."""
    value = loads_json(raw, default=[])
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]
