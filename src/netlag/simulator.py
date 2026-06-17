from __future__ import annotations

import abc
import platform
import threading
import time
from dataclasses import dataclass, field

from .models import SimulatorConfig
from .rules_engine import RulesEngine


@dataclass
class SimulatorStats:
    packets_seen: int = 0
    packets_matched: int = 0
    packets_dropped: int = 0
    packets_delayed: int = 0
    packets_passed: int = 0
    started_at: float | None = None

    def snapshot(self) -> dict[str, int | float | None]:
        return {
            "packets_seen": self.packets_seen,
            "packets_matched": self.packets_matched,
            "packets_dropped": self.packets_dropped,
            "packets_delayed": self.packets_delayed,
            "packets_passed": self.packets_passed,
            "uptime_seconds": None if self.started_at is None else round(time.time() - self.started_at, 2),
        }


class LatencySimulator(abc.ABC):
    def __init__(self, config: SimulatorConfig) -> None:
        self.config = config
        self.engine = RulesEngine(config)
        self.stats = SimulatorStats()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def reload(self, config: SimulatorConfig) -> None:
        self.config = config
        self.engine.reload(config)

    def start(self) -> None:
        if self.running:
            raise RuntimeError("simulator is already running")
        self._stop_event.clear()
        self.stats = SimulatorStats(started_at=time.time())
        self._thread = threading.Thread(target=self._run, name="netlag-simulator", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        self.cleanup()

    @abc.abstractmethod
    def _run(self) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def cleanup(self) -> None:
        raise NotImplementedError


def detect_backend() -> str:
    system = platform.system().lower()
    if system == "windows":
        return "windows"
    if system == "linux":
        return "linux"
    raise RuntimeError(f"unsupported platform: {system}")


def create_simulator(config: SimulatorConfig, backend: str = "auto") -> LatencySimulator:
    selected = detect_backend() if backend == "auto" else backend
    if selected == "windows":
        from .windows_backend import WindowsLatencySimulator

        return WindowsLatencySimulator(config)
    if selected == "linux":
        from .linux_backend import LinuxLatencySimulator

        return LinuxLatencySimulator(config)
    raise RuntimeError(f"unknown backend: {selected}")
