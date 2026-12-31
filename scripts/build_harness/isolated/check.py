"""Host-side contract for read-only feature checks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Check:
    """Declare every input, derive a JSON expectation, then compare observed state."""

    label: str
    flags: tuple[str, ...]
    expect: Callable[[dict], dict]
    verify: Callable[[Context, dict], dict]
    records: Callable[[dict], list[dict]] | None = None


@dataclass(frozen=True)
class Context:
    host: list[str]
    alias: str
    identity: dict
    schema: set[str]
