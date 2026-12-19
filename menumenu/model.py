"""Immutable panel documents, independent of adapters and presentation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any
from uuid import uuid4

SCHEMA_VERSION = 1
MAX_GROUPS = 40
MAX_CONTROLS = 200
MAX_COLUMNS = 8


class DocumentError(ValueError):
    """A panel document is invalid or unsupported."""


def new_id() -> str:
    return uuid4().hex


def _text(value: Any, field: str, limit: int = 120) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise DocumentError(f"{field} must be a non-empty string (max {limit} characters).")
    return value.strip()


def _object(value: Any, fields: set[str], context: str) -> dict:
    if not isinstance(value, dict) or set(value) != fields:
        raise DocumentError(f"Invalid fields in {context}.")
    return value


def _array(value: Any, limit: int, field: str) -> list:
    if not isinstance(value, list) or len(value) > limit:
        raise DocumentError(f"{field} must be a list with at most {limit} entries.")
    return value


@dataclass(frozen=True)
class Control:
    id: str
    label: str
    kind: str  # action or indicator
    binding: str  # stable adapter action or state identifier

    @classmethod
    def from_dict(cls, raw: Any) -> Control:
        raw = _object(raw, {"id", "label", "kind", "binding"}, "control")
        kind = raw["kind"]
        if kind not in ("action", "indicator"):
            raise DocumentError("Unknown control kind.")
        return cls(_text(raw["id"], "Control id"), _text(raw["label"], "Control label"),
                   kind, _text(raw["binding"], "Binding", 240))

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "kind": self.kind, "binding": self.binding}


@dataclass(frozen=True)
class Group:
    id: str
    label: str
    controls: tuple[Control, ...] = ()

    @classmethod
    def from_dict(cls, raw: Any) -> Group:
        raw = _object(raw, {"id", "label", "controls"}, "group")
        return cls(_text(raw["id"], "Group id"), _text(raw["label"], "Group label"),
                   tuple(Control.from_dict(c) for c in _array(raw["controls"], MAX_CONTROLS, "Controls")))

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "controls": [c.to_dict() for c in self.controls]}


@dataclass(frozen=True)
class Panel:
    title: str
    adapter_id: str
    columns: int
    groups: tuple[Group, ...]

    @classmethod
    def from_dict(cls, raw: Any) -> Panel:
        raw = _object(raw, {"schema_version", "title", "adapter_id", "columns", "groups"}, "panel")
        if type(raw["schema_version"]) is not int or raw["schema_version"] != SCHEMA_VERSION:
            raise DocumentError("Unsupported panel schema version.")
        columns = raw["columns"]
        if type(columns) is not int or not 1 <= columns <= MAX_COLUMNS:
            raise DocumentError(f"Columns must be between 1 and {MAX_COLUMNS}.")
        groups = tuple(Group.from_dict(g) for g in _array(raw["groups"], MAX_GROUPS, "Groups"))
        ids = [g.id for g in groups] + [c.id for g in groups for c in g.controls]
        if len(set(ids)) != len(ids):
            raise DocumentError("All group and control IDs must be unique.")
        if sum(len(g.controls) for g in groups) > MAX_CONTROLS:
            raise DocumentError("Too many controls.")
        return cls(_text(raw["title"], "Panel title"), _text(raw["adapter_id"], "Adapter id"), columns, groups)

    def to_dict(self) -> dict:
        return {"schema_version": SCHEMA_VERSION, "title": self.title, "adapter_id": self.adapter_id,
                "columns": self.columns, "groups": [g.to_dict() for g in self.groups]}

    def validated(self) -> Panel:
        return Panel.from_dict(self.to_dict())

    def group(self, group_id: str) -> Group:
        for group in self.groups:
            if group.id == group_id:
                return group
        raise DocumentError("Unknown group.")

    def replace_group(self, group: Group) -> Panel:
        self.group(group.id)
        return replace(self, groups=tuple(group if g.id == group.id else g for g in self.groups)).validated()

    def add_group(self, label: str) -> Panel:
        return replace(self, groups=self.groups + (Group(new_id(), label),)).validated()

    def remove_group(self, group_id: str) -> Panel:
        self.group(group_id)
        return replace(self, groups=tuple(g for g in self.groups if g.id != group_id)).validated()

    def move_group(self, group_id: str, offset: int) -> Panel:
        return replace(self, groups=_move(self.groups, group_id, offset)).validated()

    def add_control(self, group_id: str, label: str, kind: str, binding: str) -> Panel:
        group = self.group(group_id)
        return self.replace_group(replace(group, controls=group.controls + (Control(new_id(), label, kind, binding),)))

    def edit_control(self, group_id: str, control: Control) -> Panel:
        group = self.group(group_id)
        if not any(c.id == control.id for c in group.controls):
            raise DocumentError("Unknown control.")
        return self.replace_group(replace(group, controls=tuple(control if c.id == control.id else c for c in group.controls)))

    def remove_control(self, group_id: str, control_id: str) -> Panel:
        group = self.group(group_id)
        if not any(c.id == control_id for c in group.controls):
            raise DocumentError("Unknown control.")
        return self.replace_group(replace(group, controls=tuple(c for c in group.controls if c.id != control_id)))

    def move_control(self, group_id: str, control_id: str, offset: int) -> Panel:
        group = self.group(group_id)
        return self.replace_group(replace(group, controls=_move(group.controls, control_id, offset)))

    def transfer_control(self, source_id: str, control_id: str, target_id: str) -> Panel:
        source, target = self.group(source_id), self.group(target_id)
        control = next((c for c in source.controls if c.id == control_id), None)
        if control is None:
            raise DocumentError("Unknown control.")
        if source_id == target_id:
            return self
        return self.remove_control(source_id, control_id).replace_group(
            replace(target, controls=target.controls + (control,)))


def _move(items: tuple, item_id: str, offset: int) -> tuple:
    if offset not in (-1, 1):
        raise DocumentError("Offset must be -1 or 1.")
    index = next((i for i, item in enumerate(items) if item.id == item_id), None)
    if index is None:
        raise DocumentError("Unknown item.")
    target = index + offset
    if not 0 <= target < len(items):
        return items
    result = list(items)
    result[index], result[target] = result[target], result[index]
    return tuple(result)
