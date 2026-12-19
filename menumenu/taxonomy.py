"""Adapter-neutral presentation taxonomy with canonical, multi-placed actions.

The taxonomy is a declarative navigation document. Canonical action definitions live in the
adapter's Catalog; placements reference canonical action IDs and never copy definitions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import hashlib
import json
import os
import tempfile
from typing import Any
from urllib.parse import quote

SCHEMA = "menumenu_taxonomy_v1"
MAX_CATEGORIES = 200
MAX_PLACEMENTS = 500
MAX_LABEL = 120
MAX_ID = 240


class TaxonomyError(ValueError):
    """A taxonomy document or edit is invalid."""


def _text(value: Any, field: str, limit: int = MAX_LABEL) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise TaxonomyError(f"{field} must be a non-empty string (max {limit} characters).")
    return value.strip()


def _new_id(prefix: str = "cat") -> str:
    import uuid
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    parent_id: str | None = None

    @classmethod
    def from_dict(cls, raw: Any) -> Category:
        if not isinstance(raw, dict) or set(raw) != {"id", "label", "parent_id"}:
            raise TaxonomyError("Invalid fields in taxonomy category.")
        parent = raw["parent_id"]
        if parent is not None:
            parent = _text(parent, "Category parent id", MAX_ID)
        return cls(_text(raw["id"], "Category id", MAX_ID), _text(raw["label"], "Category label"),
                   parent)

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "parent_id": self.parent_id}


@dataclass(frozen=True)
class Placement:
    id: str
    category_id: str
    action_id: str

    @classmethod
    def from_dict(cls, raw: Any) -> Placement:
        if not isinstance(raw, dict) or set(raw) != {"id", "category_id", "action_id"}:
            raise TaxonomyError("Invalid fields in taxonomy placement.")
        return cls(_text(raw["id"], "Placement id", MAX_ID),
                   _text(raw["category_id"], "Placement category id", MAX_ID),
                   _text(raw["action_id"], "Placement action id", MAX_ID))

    def to_dict(self) -> dict:
        return {"id": self.id, "category_id": self.category_id, "action_id": self.action_id}


@dataclass(frozen=True)
class Taxonomy:
    adapter_id: str
    categories: tuple[Category, ...]
    placements: tuple[Placement, ...]

    @classmethod
    def from_dict(cls, raw: Any) -> Taxonomy:
        if not isinstance(raw, dict) or set(raw) != {"schema", "adapter_id", "categories", "placements"}:
            raise TaxonomyError("Invalid fields in taxonomy document.")
        if raw["schema"] != SCHEMA:
            raise TaxonomyError("Unsupported taxonomy schema version.")
        adapter_id = _text(raw["adapter_id"], "Adapter id")
        if not isinstance(raw["categories"], list) or len(raw["categories"]) > MAX_CATEGORIES:
            raise TaxonomyError("Categories must be a bounded list.")
        if not isinstance(raw["placements"], list) or len(raw["placements"]) > MAX_PLACEMENTS:
            raise TaxonomyError("Placements must be a bounded list.")
        categories = tuple(Category.from_dict(item) for item in raw["categories"])
        placements = tuple(Placement.from_dict(item) for item in raw["placements"])
        return cls(adapter_id, categories, placements).validated()

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "adapter_id": self.adapter_id,
                "categories": [c.to_dict() for c in self.categories],
                "placements": [p.to_dict() for p in self.placements]}

    def validated(self) -> Taxonomy:
        # Enforce the same constraints on in-memory edits and persisted JSON.
        _text(self.adapter_id, "Adapter id")
        if len(self.categories) > MAX_CATEGORIES:
            raise TaxonomyError(f"Taxonomy may contain at most {MAX_CATEGORIES} categories.")
        if len(self.placements) > MAX_PLACEMENTS:
            raise TaxonomyError(f"Taxonomy may contain at most {MAX_PLACEMENTS} placements.")
        by_id = {}
        for category in self.categories:
            Category.from_dict(category.to_dict())
            if category.id in by_id:
                raise TaxonomyError("Duplicate category id.")
            if any(ord(ch) < 32 for ch in category.label):
                raise TaxonomyError("Category label contains control characters.")
            by_id[category.id] = category
        # Validate every direct parent first, regardless of record order.
        for category in self.categories:
            if category.parent_id is not None and category.parent_id not in by_id:
                raise TaxonomyError("Unknown category parent.")
        for category in self.categories:
            seen = {category.id}
            current = category
            while current.parent_id is not None:
                if current.parent_id in seen:
                    raise TaxonomyError("Cyclic category parent.")
                seen.add(current.parent_id)
                current = by_id[current.parent_id]
        seen_pairs = set()
        placements = set()
        for placement in self.placements:
            Placement.from_dict(placement.to_dict())
            if placement.id in placements:
                raise TaxonomyError("Duplicate placement id.")
            placements.add(placement.id)
            if placement.category_id not in by_id:
                raise TaxonomyError("Unknown placement category.")
            pair = (placement.category_id, placement.action_id)
            if pair in seen_pairs:
                raise TaxonomyError("Duplicate action placement in the same category.")
            seen_pairs.add(pair)
        return self

    def category(self, category_id: str) -> Category:
        for category in self.categories:
            if category.id == category_id:
                return category
        raise TaxonomyError("Unknown category.")

    def children(self, parent_id: str | None) -> tuple[Category, ...]:
        return tuple(c for c in self.categories if c.parent_id == parent_id)

    def descendants(self, category_id: str) -> set[str]:
        self.category(category_id)
        result = {category_id}
        changed = True
        while changed:
            changed = False
            for category in self.categories:
                if category.parent_id in result and category.id not in result:
                    result.add(category.id)
                    changed = True
        return result

    def path(self, category_id: str) -> tuple[str, ...]:
        labels = []
        seen = set()
        current_id = category_id
        while current_id is not None:
            if current_id in seen:
                raise TaxonomyError("Cyclic category parent.")
            seen.add(current_id)
            current = self.category(current_id)
            labels.append(current.label)
            current_id = current.parent_id
        return tuple(reversed(labels))

    def placements_in(self, category_id: str, include_children: bool = False) -> tuple[Placement, ...]:
        if include_children:
            ids = self.descendants(category_id)
            return tuple(p for p in self.placements if p.category_id in ids)
        return tuple(p for p in self.placements if p.category_id == category_id)

    def placements_for(self, action_id: str) -> tuple[Placement, ...]:
        return tuple(p for p in self.placements if p.action_id == action_id)

    def add_category(self, label: str, parent_id: str | None = None, category_id: str | None = None) -> Taxonomy:
        if parent_id is not None:
            self.category(parent_id)
        new = Category(category_id or _new_id("cat"), _text(label, "Category label"), parent_id)
        return replace(self, categories=self.categories + (new,)).validated()

    def rename_category(self, category_id: str, label: str) -> Taxonomy:
        self.category(category_id)
        label = _text(label, "Category label")
        return replace(self, categories=tuple(replace(c, label=label) if c.id == category_id else c
                                              for c in self.categories)).validated()

    def move_category(self, category_id: str, new_parent_id: str | None) -> Taxonomy:
        self.category(category_id)
        if new_parent_id is not None:
            self.category(new_parent_id)
            if new_parent_id in self.descendants(category_id):
                raise TaxonomyError("Moving a category into its own subtree is not allowed.")
        return replace(self, categories=tuple(replace(c, parent_id=new_parent_id)
                                              if c.id == category_id else c
                                              for c in self.categories)).validated()

    def remove_category(self, category_id: str) -> Taxonomy:
        removed = self.descendants(category_id)
        return replace(self,
                       categories=tuple(c for c in self.categories if c.id not in removed),
                       placements=tuple(p for p in self.placements if p.category_id not in removed)).validated()

    def add_reference(self, category_id: str, action_id: str, placement_id: str | None = None) -> Taxonomy:
        self.category(category_id)
        action_id = _text(action_id, "Action id", MAX_ID)
        if any(p.category_id == category_id and p.action_id == action_id for p in self.placements):
            raise TaxonomyError("This action reference already exists in that category.")
        new = Placement(placement_id or _new_id("place"), category_id, action_id)
        return replace(self, placements=self.placements + (new,)).validated()

    def remove_reference(self, placement_id: str) -> Taxonomy:
        if not any(p.id == placement_id for p in self.placements):
            raise TaxonomyError("Unknown placement.")
        return replace(self, placements=tuple(p for p in self.placements if p.id != placement_id)).validated()

    def move_reference(self, placement_id: str, category_id: str) -> Taxonomy:
        self.category(category_id)
        placement = next((p for p in self.placements if p.id == placement_id), None)
        if placement is None:
            raise TaxonomyError("Unknown placement.")
        if placement.category_id == category_id:
            return self
        if any(p.category_id == category_id and p.action_id == placement.action_id for p in self.placements):
            raise TaxonomyError("This action reference already exists in that category.")
        return replace(self, placements=tuple(replace(p, category_id=category_id)
                                              if p.id == placement_id else p
                                              for p in self.placements)).validated()


def _legacy_category_id(path: tuple[str, ...]) -> str:
    return "group:" + "/".join(quote(part, safe="") for part in path)


def default_taxonomy(catalog) -> Taxonomy:
    """Use an adapter-provided preset, or migrate legacy Action.category paths."""
    preset = getattr(catalog, "taxonomy", None)
    if preset is not None:
        if isinstance(preset, Taxonomy):
            if preset.adapter_id != catalog.adapter_id:
                raise TaxonomyError("Taxonomy adapter does not match catalog.")
            return preset.validated()
        raw = json.loads(json.dumps(preset))
        raw.setdefault("schema", SCHEMA)
        raw.setdefault("adapter_id", catalog.adapter_id)
        taxonomy = Taxonomy.from_dict(raw)
        if taxonomy.adapter_id != catalog.adapter_id:
            raise TaxonomyError("Taxonomy adapter does not match catalog.")
        return taxonomy
    categories: list[Category] = [Category("actions", "Actions", None)]
    placements: list[Placement] = []
    for action in catalog.actions:
        path = tuple(action.category or ())
        if not path:
            placements.append(Placement(f"action:{action.id}", "actions", action.id))
            continue
        parent_id = None
        accumulated: tuple[str, ...] = ()
        for part in path:
            accumulated += (part,)
            category_id = _legacy_category_id(accumulated)
            if not any(c.id == category_id for c in categories):
                categories.append(Category(category_id, part, parent_id))
            parent_id = category_id
        placements.append(Placement(f"action:{action.id}", parent_id or "actions", action.id))
    if not any(p.category_id == "actions" for p in placements) and len(categories) == 1 and not placements:
        categories = [Category("actions", "Actions", None)]
    return Taxonomy(catalog.adapter_id, tuple(categories), tuple(placements)).validated()


def load_taxonomy_file(path: Path, adapter_id: str) -> Taxonomy:
    try:
        with path.open("rb") as stream:
            raw = stream.read(512 * 1024 + 1)
    except OSError as exc:
        raise TaxonomyError("Taxonomy file could not be read.") from exc
    if len(raw) > 512 * 1024:
        raise TaxonomyError("Taxonomy file is too large.")
    try:
        taxonomy = Taxonomy.from_dict(json.loads(raw))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise TaxonomyError("Invalid taxonomy JSON.") from exc
    if taxonomy.adapter_id != adapter_id:
        raise TaxonomyError("Taxonomy adapter id mismatch.")
    return taxonomy


def save_taxonomy_file(path: Path, taxonomy: Taxonomy) -> None:
    data = json.dumps(taxonomy.validated().to_dict(), indent=2, ensure_ascii=False) + "\n"
    if len(data.encode("utf-8")) > 512 * 1024:
        raise TaxonomyError("Taxonomy file is too large.")
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as handle:
            name = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if name is not None and name.exists():
            name.unlink()
