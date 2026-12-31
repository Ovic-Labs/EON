"""Bounded production telemetry and admission for the loopback host."""

import io
import socket
from collections import Counter
from contextlib import suppress
from threading import Lock
from time import perf_counter

from .contract import Data


class Admission:
    """Limit the entire input phase, including TLS and HTTP headers."""

    def __init__(self, timeout: int):
        self.timeout = timeout
        self.started = perf_counter()
        self.lock = Lock()
        self.pending: dict[socket.socket, float] = {}
        self.counts: Counter[str] = Counter()
        self.last_maintenance: float | None = None
        self.healthy = True
        self.draining = False

    def track(self, conn: socket.socket) -> bool:
        with self.lock:
            if self.draining:
                return False
            self.pending[conn] = perf_counter() + self.timeout
            self.counts["accepted"] += 1
            return True

    def remaining(self, conn: socket.socket) -> float:
        with self.lock:
            remaining = self.pending.get(conn, 0.0) - perf_counter()
            if remaining <= 0:
                if self.pending.pop(conn, None):
                    self.counts["admission_timeout"] += 1
                raise TimeoutError
            return min(0.25, remaining)

    def finish(self, conn: socket.socket) -> bool:
        with self.lock:
            until = self.pending.pop(conn, None)
            return bool(until and not self.draining and perf_counter() < until)

    def sweep(self, drain: bool = False) -> None:
        with self.lock:
            self.draining |= drain
            now = perf_counter()
            for sock, deadline in list(self.pending.items()):
                if self.draining or now >= deadline:
                    del self.pending[sock]
                    self.counts[
                        "drained" if self.draining else "admission_timeout"
                    ] += 1
                    with suppress(OSError):
                        sock.shutdown(socket.SHUT_RDWR)

    def maintenance(self, ok: bool) -> None:
        with self.lock:
            self.healthy = ok
            self.counts["maintenance_ok" if ok else "maintenance_failed"] += 1
            if ok:
                self.last_maintenance = perf_counter()

    def count(self, key: str) -> None:
        with self.lock:
            self.counts[key] += 1

    def response(self, status: int, ms: float) -> None:
        with self.lock:
            self.counts[f"http_{status}"] += 1
            self.counts["handler_us"] += round(ms * 1000)
            self.counts["responses"] += 1

    def metrics(self) -> Data:
        with self.lock:
            now = perf_counter()
            return dict(
                counters=dict(self.counts),
                pending=len(self.pending),
                draining=self.draining,
                maintenance_ok=self.healthy,
                maintenance_age_s=None
                if self.last_maintenance is None
                else round(now - self.last_maintenance, 3),
                uptime_s=round(now - self.started, 3),
            )


class Input(io.RawIOBase):
    """Use interruptible reads even on hosts where shutdown cannot wake select."""

    def __init__(self, conn: socket.socket, admission: Admission):
        self.conn = conn
        self.admission = admission

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: object) -> int:
        while True:
            self.conn.settimeout(self.admission.remaining(self.conn))
            try:
                return self.conn.recv_into(buffer)  # type: ignore[arg-type]
            except TimeoutError:
                continue
