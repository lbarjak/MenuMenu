"""The application-facing contract. No UI, transport or VS Code dependency."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    description: str = ""


@dataclass(frozen=True)
class StateField:
    id: str
    label: str


@dataclass(frozen=True)
class Catalog:
    adapter_id: str
    actions: tuple[Action, ...]
    state_fields: tuple[StateField, ...]


@dataclass(frozen=True)
class Snapshot:
    connected: bool
    enabled: frozenset[str]
    values: Mapping[str, str]


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str


class Adapter(Protocol):
    def catalog(self) -> Catalog: ...
    def snapshot(self) -> Snapshot: ...
    def invoke(self, action_id: str) -> Result: ...
