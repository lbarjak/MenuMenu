"""Bounded background execution for adapter commands.

Each adapter has at most one serial command worker, a bounded FIFO queue and a
single bounded result buffer. Commands execute off the Tk main thread and the
UI drains results on the main thread. A command is executed at most once:
duplicates, full queues and failures are never retried automatically.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Callable

from menumenu.adapter import Result


@dataclass(frozen=True)
class CommandJob:
    adapter_id: str
    scope_key: str
    control_id: str
    run: Callable[[], Result]
    failure_message: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.scope_key, self.control_id)


@dataclass(frozen=True)
class CommandOutcome:
    adapter_id: str
    scope_key: str
    control_id: str
    result: Result
    key: tuple[str, str]


class AdapterCommandWorker:
    """Serial bounded command worker for one adapter."""

    def __init__(self, adapter_id: str, max_outstanding: int = 8):
        self.adapter_id = adapter_id
        self.max_outstanding = max(1, int(max_outstanding))
        self._condition = threading.Condition()
        self._queue: deque[CommandJob] = deque()
        self._results: list[CommandOutcome] = []
        self._active: CommandJob | None = None
        self._keys: set[tuple[str, str]] = set()
        self._thread: threading.Thread | None = None
        self._stopping = False

    def outstanding(self) -> int:
        with self._condition:
            return (1 if self._active is not None else 0) + len(self._queue) + len(self._results)

    def is_full(self) -> bool:
        with self._condition:
            return (1 if self._active is not None else 0) + len(self._queue) + len(self._results) >= self.max_outstanding

    def submit(self, job: CommandJob) -> str:
        with self._condition:
            if self._stopping:
                return "stopped"
            if job.key in self._keys:
                return "duplicate"
            outstanding = ((1 if self._active is not None else 0)
                           + len(self._queue) + len(self._results))
            if outstanding >= self.max_outstanding:
                return "full"
            self._queue.append(job)
            self._keys.add(job.key)
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run,
                    name=f"menumenu-command-{self.adapter_id}",
                    daemon=True)
                self._thread.start()
            self._condition.notify_all()
            return "ok"

    def _run(self):
        while True:
            with self._condition:
                while not self._queue and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    return
                job = self._queue.popleft()
                self._active = job
            result: Result
            try:
                value = job.run()
                result = value if isinstance(value, Result) else Result(False, job.failure_message)
            except Exception:
                # Never retry: the outcome may be uncertain after an exception.
                result = Result(False, job.failure_message)
            with self._condition:
                self._active = None
                self._results.append(CommandOutcome(
                    job.adapter_id, job.scope_key, job.control_id, result, job.key))

    def drain(self) -> list[CommandOutcome]:
        with self._condition:
            results = self._results
            self._results = []
            for outcome in results:
                self._keys.discard(outcome.key)
            return results

    def has_results(self) -> bool:
        with self._condition:
            return bool(self._results)

    def busy(self) -> bool:
        with self._condition:
            return self._active is not None or bool(self._queue) or bool(self._results)

    def stop(self, timeout: float = 2.5) -> bool:
        with self._condition:
            self._stopping = True
            queued = list(self._queue)
            self._queue.clear()
            for job in queued:
                self._keys.discard(job.key)
            thread = self._thread
            self._condition.notify_all()
        if thread is not None:
            thread.join(max(0.0, timeout))
            return not thread.is_alive()
        return True


class CommandExecutor:
    """Owns one lazy bounded command worker per registered adapter."""

    def __init__(self, max_outstanding: int = 8):
        self.max_outstanding = max_outstanding
        self._workers: dict[str, AdapterCommandWorker] = {}

    def register(self, adapter_id: str):
        if adapter_id not in self._workers:
            self._workers[adapter_id] = AdapterCommandWorker(adapter_id, self.max_outstanding)

    @property
    def adapter_ids(self) -> tuple[str, ...]:
        return tuple(self._workers)

    def is_full(self, adapter_id: str) -> bool:
        worker = self._workers.get(adapter_id)
        return worker.is_full() if worker is not None else True

    def submit(self, adapter_id: str, scope_key: str, control_id: str,
               run: Callable[[], Result], failure_message: str = "Command failed.") -> str:
        worker = self._workers.get(adapter_id)
        if worker is None:
            return "stopped"
        return worker.submit(CommandJob(adapter_id, scope_key, control_id, run, failure_message))

    def drain(self) -> list[CommandOutcome]:
        outcomes: list[CommandOutcome] = []
        for worker in self._workers.values():
            outcomes.extend(worker.drain())
        return outcomes

    def has_results(self) -> bool:
        return any(worker.has_results() for worker in self._workers.values())

    def busy(self) -> bool:
        return any(worker.busy() for worker in self._workers.values())

    def stop(self, timeout: float = 2.5) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        stopped = True
        for worker in self._workers.values():
            remaining = max(0.0, deadline - time.monotonic())
            stopped = worker.stop(remaining) and stopped
        return stopped
