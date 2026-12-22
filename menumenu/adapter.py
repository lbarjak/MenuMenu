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
    # and Adapter.invoke_choice(id, choice_id); "form" opens the reusable
    # adapter-neutral FormDialog backed by Adapter.form_spec()/invoke_form().
    kind: str = "action"
    favorites_only: bool = False  # Choice pages may be restricted to user favorites.
    # Adapter-neutral favorite namespace for choice actions. Related choice
    # actions that should share favorites declare the same domain; unrelated
    # domains (models, scheduled jobs, sessions, ...) stay isolated. Empty
    # falls back to the action ID in the UI.
    favorite_domain: str = ""
    # Optional extra confirmation text for a choice/form action. Empty keeps
    # the generic confirmation wording.
    confirm_text: str = ""


@dataclass(frozen=True)
class Choice:
    """One selectable target for a generic choice action."""

    id: str
    label: str
    detail: str = ""
    group: str = ""


@dataclass(frozen=True)
class ChoiceInventory:
    """Availability-aware result for an optional choice inventory query.

    Plain ``choices()`` preserves the normal dialog contract (a tuple of
    choices, empty when nothing is currently offered). Adapters that can
    distinguish an unavailable or incomplete inventory from a valid empty one
    may also implement ``choice_inventory(action_id) -> ChoiceInventory``.
    Migration treats an inventory as complete only when ``available`` and
    ``complete`` are both true; an empty choices tuple with both flags true is
    valid evidence of absence, while false flags make migration preserve
    legacy data without guessing.
    """

    choices: tuple[Choice, ...] = ()
    available: bool = True
    complete: bool = True


@dataclass(frozen=True)
class FormField:
    """One field in an adapter-neutral form action."""

    id: str
    label: str
    # "text", "directory" (text entry plus reusable directory browser) or
    # "select" (bounded options from Choice.id/label).
    kind: str = "text"
    required: bool = False
    default: str = ""
    options: tuple[Choice, ...] = ()
    placeholder: str = ""
    help: str = ""
    max_length: int = 200
    # Label for the blank option of an optional select field.
    empty_label: str = "None"


@dataclass(frozen=True)
class FormSpec:
    """Declarative form definition for Action.kind == "form"."""

    title: str
    fields: tuple[FormField, ...]
    description: str = ""
    submit_label: str = "Save"
    # Non-empty enables generic saved-definition management in MenuMenu
    # preferences (for example "project" or "job") using this noun.
    saved_label: str = ""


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
    # Optional identity of the concrete target (for example a VS Code bridge
    # socket). It participates in Snapshot equality so a same-looking target
    # change is still observable, and target-bound invocations can reject stale
    # UI authorizations instead of redirecting to another window.
    target_identity: str | None = None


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
    #   def choice_inventory(self, action_id: str) -> ChoiceInventory: ...
    #   def invoke_choice(self, action_id: str, choice_id: str) -> Result: ...
    # Optional form-action capability (checked dynamically by the UI):
    #   def form_spec(self, action_id: str) -> FormSpec: ...
    #   def invoke_form(self, action_id: str, values: Mapping[str, str]) -> Result: ...


@dataclass(frozen=True)
class Application:
    """An explicitly registered adapter and its presentation metadata."""

    name: str
    adapter: Adapter
    help_text: str = ""
