"""A deterministic, deliberately harmless example of an external application."""

from menumenu.adapter import Action, Catalog, Result, Snapshot, StateField
from menumenu.model import Control, Group, Panel
import threading


class Simulator:
    def __init__(self):
        self._lock = threading.RLock()
        self.connected = True
        self.phase = "Idle"
        self.completed_runs = 0

    def catalog(self) -> Catalog:
        return Catalog("simulator", (
            Action("start", "Start", "Start a simulated operation."),
            Action("complete", "Complete", "Complete the current operation."),
            Action("reset", "Reset", "Return to idle."),
        ), (
            StateField("phase", "Operation state"),
            StateField("runs", "Completed runs"),
        ))

    def snapshot(self) -> Snapshot:
        with self._lock:
            enabled = {"Idle": {"start"}, "Running": {"complete"}, "Completed": {"reset"}}[self.phase]
            return Snapshot(self.connected, frozenset(enabled if self.connected else ()),
                            {"phase": self.phase, "runs": str(self.completed_runs)}
                            if self.connected else {})

    def invoke(self, action_id: str) -> Result:
        with self._lock:
            if action_id not in self.snapshot().enabled:
                return Result(False, "Action unavailable.")
            if action_id == "start":
                self.phase = "Running"
            elif action_id == "complete":
                self.phase = "Completed"
                self.completed_runs += 1
            elif action_id == "reset":
                self.phase = "Idle"
            return Result(True, f"Operation: {self.phase}")


def demo_panel() -> Panel:
    return Panel("Simulator", "simulator", 2, (
        Group("operation", "Operation", (
            Control("start-button", "Start", "action", "start"),
            Control("complete-button", "Complete", "action", "complete"),
            Control("reset-button", "Reset", "action", "reset"),
        )),
        Group("status", "Status", (
            Control("phase-field", "Operation state", "indicator", "phase"),
            Control("runs-field", "Completed runs", "indicator", "runs"),
        )),
    )).validated()
