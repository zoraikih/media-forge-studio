"""Engine adapter contract shared by every adapter.

- EngineAdapter: the interface the job runner talks to (validate -> run -> probe).
- AdapterResult / OutputFile: what an adapter produced; outputs are validated
  with ffprobe by the runner before they are registered as assets.
- run_process: the ONLY way adapters execute external tools. It never uses a
  shell, supports cooperative cancellation and hard timeouts.
"""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


class JobCancelled(Exception):
    """Raised inside run_process when the cancellation event is set."""


class AdapterError(Exception):
    """A predictable, operator-facing adapter failure."""

    def __init__(self, message: str, code: str = "engine_error", stderr_tail: str = ""):
        super().__init__(message)
        self.message = message
        self.code = code
        self.stderr_tail = stderr_tail


@dataclass
class OutputFile:
    path: Path
    suffix: str
    kind: str  # video | audio | image | subtitle | document
    content_type: str
    label: str
    name: str | None = None


@dataclass
class AdapterResult:
    outputs: list[OutputFile] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class EngineAdapter:
    """Base class for engine adapters. Subclasses set name/capabilities."""

    name: str = "engine"
    capabilities: dict = {}

    def validate(self, operation: str, params: dict) -> list[str]:
        """Return a list of human-readable parameter errors (empty = valid)."""
        return []

    def run(
        self,
        operation: str,
        params: dict,
        input_path: Path | None,
        workdir: Path,
        cancel_event: threading.Event,
        log: Callable[[str], None],
        extra_inputs: dict[str, Path] | None = None,
    ) -> AdapterResult:
        raise NotImplementedError

    def probe(self, path: Path) -> dict:
        raise NotImplementedError

    def health(self) -> tuple[str, str]:
        return "unknown", "no health check defined"


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise JobCancelled("operation cancelled")


def run_process(
    args: list[str],
    cwd: Path | str | None,
    cancel_event: threading.Event | None,
    timeout: int,
    log: Callable[[str], None] | None = None,
    env: dict | None = None,
) -> tuple[int, bytes, bytes]:
    """Run a subprocess without a shell. Raises JobCancelled / AdapterError."""
    _check_cancel(cancel_event)
    if log is not None:
        log(f"$ {' '.join(str(a) for a in args[:3])}{' ...' if len(args) > 3 else ''}")
    try:
        proc = subprocess.Popen(
            [str(a) for a in args],
            cwd=str(cwd) if cwd is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except FileNotFoundError as exc:
        raise AdapterError(f"tool not found: {args[0]}", code="tool_missing") from exc

    timed_out = False

    def _wait() -> None:
        nonlocal timed_out
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True

    watcher = threading.Thread(target=_wait, daemon=True)
    watcher.start()
    while watcher.is_alive():
        if cancel_event is not None and cancel_event.is_set():
            proc.kill()
            proc.wait()
            raise JobCancelled("operation cancelled")
        watcher.join(timeout=0.2)
    if timed_out:
        proc.kill()
        proc.wait()
        raise AdapterError(
            f"command timed out after {timeout}s: {Path(str(args[0])).name}",
            code="timeout",
        )
    stdout = proc.stdout.read() if proc.stdout else b""
    stderr = proc.stderr.read() if proc.stderr else b""
    return proc.returncode, stdout, stderr


__all__ = [
    "AdapterError", "AdapterResult", "EngineAdapter", "JobCancelled",
    "OutputFile", "run_process",
]
