"""Search canonical actions and their presentation placements without invoking them."""

from dataclasses import dataclass

from menumenu.adapter import Catalog
from menumenu.taxonomy import Taxonomy


@dataclass(frozen=True)
class SearchEntry:
    placement_id: str | None
    action_id: str
    label: str
    path: tuple[str, ...]

    @property
    def path_label(self) -> str:
        return " > ".join(self.path) if self.path else "Unplaced"


def catalog_entries(catalog: Catalog, taxonomy: Taxonomy) -> tuple[SearchEntry, ...]:
    """One result per placement, plus canonical actions not placed by the user."""
    actions = {action.id: action for action in catalog.actions}
    entries = []
    placed = set()
    for placement in taxonomy.placements:
        action = actions.get(placement.action_id)
        label = action.label if action is not None else f"Unavailable: {placement.action_id}"
        entries.append(SearchEntry(placement.id, placement.action_id, label,
                                   taxonomy.path(placement.category_id)))
        placed.add(placement.action_id)
    for action in catalog.actions:
        if action.id not in placed:
            entries.append(SearchEntry(None, action.id, action.label, ()))
    return tuple(entries)


def matches(entry: SearchEntry, query: str) -> bool:
    """Case-insensitive, order-independent words across the label, ID and path."""
    words = query.casefold().split()
    if not words:
        return False
    haystack = " ".join((entry.label, entry.action_id, entry.path_label)).casefold()
    return all(word in haystack for word in words)
