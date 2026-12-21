"""The application-facing contract. No UI, transport or VS Code dependency."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    description: str = ""
    category: tuple[str, ...] = ()
    note: str = ""  # Optional action-page guidance; never executable.
    related_actions: tuple[str, ...] = ()  # Other catalog IDs shown below this action.
    # State field IDs to show alongside this action on catalog category and
    # action pages. Presentation metadata only; all IDs still come from the
    # adapter's declared Catalog.state_fields.
    related_state_fields: tuple[str, ...] = ()
    # Optional generic capability marker. "action" invokes Adapter.invoke(id);
    # "choice" opens a searchable selection dialog backed by Adapter.choices()
    # and Adapter.invoke_choice(id, choice_id).
    kind: str = "action"
    favorites_only: bool = False  # Choice pages may be restricted to user favorites.


@dataclass(frozen=True)
class Choice:
    """One selectable target for a generic choice action."""

    id: str
    label: str
    detail: str = ""
    group: str = ""


@dataclass(frozen=True)
class StateField:
    id: str
    label: str
    # Optional value -> semantic tone patterns (fnmatch style) used by the UI to
    # color status values generically: success, info, warning, danger, muted.
    tone_map: tuple[tuple[str, str], ...] = ()
    # When true (for values like "42%" or "Unavailable"), the UI renders a
    # compact reusable progress meter beside the value; non-percent text keeps
    # the value visible and leaves the meter empty.
    progress: bool = False


@dataclass(frozen=True)
class Catalog:
    adapter_id: str
    actions: tuple[Action, ...]
    state_fields: tuple[StateField, ...]
    taxonomy: object | None = None  # Optional adapter-neutral default taxonomy document.


@dataclass(frozen=True)
class Snapshot:
    connected: bool
    enabled: frozenset[str]
    values: Mapping[str, str]
    connection_label: str | None = None
    # Optional transient adapter feedback. The UI surfaces a changed notice in
    # the status bar when the previous notice is still displayed, so background
    # work can report completion without an application-specific callback.
    notice: str | None = None
    # Optional monotonic revision for the notice. Increment it whenever a new
    # notice is published (even when the text repeats) so the UI can detect
    # consecutive identical completions and fast workers reliably. Adapters that
    # leave it at 0 keep the legacy text-change detection.
    notice_revision: int = 0


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str


class Adapter(Protocol):
    def catalog(self) -> Catalog: ...
    def snapshot(self) -> Snapshot: ...
    def invoke(self, action_id: str) -> Result: ...
    # Optional choice-action capability (checked dynamically by the UI):
    #   def choices(self, action_id: str) -> tuple[Choice, ...]: ...
    #   def invoke_choice(self, action_id: str, choice_id: str) -> Result: ...


@dataclass(frozen=True)
class Application:
    """An explicitly registered adapter and its presentation metadata."""

    name: str
    adapter: Adapter
    help_text: str = ""
