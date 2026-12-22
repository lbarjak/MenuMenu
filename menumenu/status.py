"""Bounded, adapter-neutral background status acquisition.

Each registered adapter has one daemon worker and at most one in-flight probe.
Requests are coalesced to the latest requested state version, and completed
snapshots occupy a single result slot until the Tk main thread drains them.
No adapter code is called from the worker while Tk widgets are touched.
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time

from menumenu.adapter import Adapter, Snapshot


@dataclass(frozen=True)
class StatusProbe:
    adapter_id: str
    sequence: int
    version: int
    snapshot: Snapshot | None = None
    error: str | None = None


class AdapterStatusWorker:
    """One coalescing worker per adapter; never builds an unbounded queue."""

    def __init__(self, adapter_id: str, adapter: Adapter):
        self.adapter_id = adapter_id
        self.adapter = adapter
        self._condition = threading.Condition()
        self._pending = False
        self._pending_version = 0
        self._active = False
        self._active_version = 0
        self._stopping = False
        self._sequence = 0
        self._result: StatusProbe | None = None
        self._thread = threading.Thread(target=self._run,
                                        name=f"menumenu-status-{adapter_id}",
                                        daemon=True)
        self._thread.start()

    def request(self, version: int) -> bool:
        with self._condition:
            if self._stopping:
                return False
            if self._active:
                # A probe already represents this state version: do not queue a
                # duplicate query. A newer version supersedes the pending slot.
                if version != self._active_version:
                    if not self._pending or self._pending_version != version:
                        self._pending = True
                        self._pending_version = version
                return True
            if self._pending:
                if version != self._pending_version:
                    self._pending_version = version
                return True
            self._pending = True
            self._pending_version = version
            self._condition.notify()
            return True

    def _run(self):
        while True:
            with self._condition:
                while not self._pending and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    return
                version = self._pending_version
                self._pending = False
                self._active = True
                self._active_version = version
                self._sequence += 1
                sequence = self._sequence
            snapshot = None
            error = None
            try:
                snapshot = self.adapter.snapshot()
                if not isinstance(snapshot, Snapshot):
                    error = "Invalid adapter snapshot."
                    snapshot = None
            except Exception as exc:  # Adapter failures must not kill the worker.
                error = f"{type(exc).__name__}: {exc}"
            with self._condition:
                self._active = False
                self._result = StatusProbe(self.adapter_id, sequence, version,
                                           snapshot, error)
                self._condition.notify_all()

    def take_result(self) -> StatusProbe | None:
        with self._condition:
            result = self._result
            self._result = None
            return result

    def has_result(self) -> bool:
        with self._condition:
            return self._result is not None

    def busy(self) -> bool:
        with self._condition:
            return self._active or self._pending or self._result is not None

    def stop(self, timeout: float = 2.5) -> bool:
        with self._condition:
            self._stopping = True
            self._pending = False
            self._condition.notify_all()
        self._thread.join(max(0.0, timeout))
        return not self._thread.is_alive()


class StatusMonitor:
    """Owns one bounded status worker for each registered adapter."""

    def __init__(self):
        self._workers: dict[str, AdapterStatusWorker] = {}
        self._versions: dict[str, int] = {}

    def register(self, adapter_id: str, adapter: Adapter):
        if adapter_id in self._workers:
            return
        self._versions[adapter_id] = 0
        self._workers[adapter_id] = AdapterStatusWorker(adapter_id, adapter)

    @property
    def adapter_ids(self) -> tuple[str, ...]:
        return tuple(self._workers)

    def version(self, adapter_id: str) -> int:
        return self._versions.get(adapter_id, 0)

    def request(self, adapter_id: str | None = None) -> None:
        ids = (adapter_id,) if adapter_id is not None else self.adapter_ids
        for key in ids:
            worker = self._workers.get(key)
            if worker is not None:
                worker.request(self._versions.get(key, 0))

    def invalidate(self, adapter_id: str) -> int:
        if adapter_id not in self._workers:
            return 0
        self._versions[adapter_id] = self._versions.get(adapter_id, 0) + 1
        self._workers[adapter_id].request(self._versions[adapter_id])
        return self._versions[adapter_id]

    def drain(self) -> list[StatusProbe]:
        results = []
        for worker in self._workers.values():
            result = worker.take_result()
            if result is not None:
                results.append(result)
        return results

    def has_results(self) -> bool:
        return any(worker.has_result() for worker in self._workers.values())

    def busy(self) -> bool:
        return any(worker.busy() for worker in self._workers.values())

    def stop(self, timeout: float = 2.5) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        stopped = True
        for worker in self._workers.values():
            remaining = max(0.0, deadline - time.monotonic())
            stopped = worker.stop(remaining) and stopped
        return stopped
