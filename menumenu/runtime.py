"""Resolve panel bindings and authorize execution against a live adapter snapshot."""

from dataclasses import dataclass
from menumenu.adapter import Adapter, Result
from menumenu.model import Panel


@dataclass(frozen=True)
class DisplayState:
    enabled: bool = False
    value: str = ""
    reason: str = ""


class Runtime:
    def __init__(self, adapter: Adapter):
        self.adapter = adapter

    def display(self, panel: Panel) -> dict[str, DisplayState]:
        catalog = self.adapter.catalog()
        snapshot = self.adapter.snapshot()
        matches = panel.adapter_id == catalog.adapter_id
        action_ids = {a.id for a in catalog.actions}
        field_ids = {s.id for s in catalog.state_fields}
        output: dict[str, DisplayState] = {}
        for group in panel.groups:
            for control in group.controls:
                if not matches:
                    output[control.id] = DisplayState(value="Unavailable", reason="Adapter mismatch")
                elif control.kind == "action":
                    enabled = snapshot.connected and control.binding in action_ids and control.binding in snapshot.enabled
                    reason = ("Ready" if enabled else "Disconnected" if not snapshot.connected else
                              "Unknown action" if control.binding not in action_ids else "Unavailable in current state")
                    output[control.id] = DisplayState(enabled=enabled, reason=reason)
                else:
                    value = (snapshot.values.get(control.binding, "Unavailable")
                             if snapshot.connected and control.binding in field_ids else "Unavailable")
                    output[control.id] = DisplayState(value=str(value))
        return output

    def invoke(self, panel: Panel, control_id: str) -> Result:
        control = next((c for g in panel.groups for c in g.controls if c.id == control_id), None)
        if control is None or control.kind != "action":
            return Result(False, "Unknown action control.")
        state = self.display(panel)[control_id]
        if not state.enabled:
            return Result(False, state.reason)
        return self.adapter.invoke(control.binding)
