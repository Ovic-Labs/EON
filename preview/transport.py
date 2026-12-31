"""Per-process admission. No media, identifiers of people or results in stream state."""

import io
from collections import deque
from secrets import token_hex
from time import perf_counter

from .engine import Problem


class RequestInput(io.RawIOBase):
    """Bound the whole header and upload phase even if reads keep making progress."""

    def __init__(self, sock, stopping):
        self.sock = sock
        self.stopping = stopping
        self.deadline = perf_counter() + 6

    def readable(self):
        return True

    def readinto(self, buf):
        while True:
            remaining = self.deadline - perf_counter()
            if remaining <= 0 or self.stopping.is_set():
                raise TimeoutError
            self.sock.settimeout(min(0.25, remaining))
            try:
                return self.sock.recv_into(buf)
            except TimeoutError:
                continue


class Streams:
    """Access only under Server.rate_lock. Capabilities are never sent to health/logs."""

    def __init__(self):
        self.sessions = {}
        self.opens = deque()
        self.owner = None
        self.request = None

    def prune(self):
        now = perf_counter()
        for token, (expiry, _) in list(self.sessions.items()):
            if expiry <= now and self.owner != token:
                del self.sessions[token]
        while self.opens and self.opens[0] <= now - 60:
            self.opens.popleft()

    def start(self):
        self.prune()
        if len(self.sessions) >= 12 or len(self.opens) >= 30:
            raise Problem(429, "BUSY")
        self.opens.append(perf_counter())
        token = token_hex(32)
        self.sessions[token] = (perf_counter() + 30, -1)
        return {"stream": token}

    def check(self, token):
        self.prune()
        if token not in self.sessions:
            raise Problem(403, "STREAM_EXPIRED")

    def claim(self, token, stamp):
        self.check(token)
        if stamp <= self.sessions[token][1]:
            raise Problem(409, "STALE_WINDOW")
        self.sessions[token] = (perf_counter() + 30, stamp)

    def release(self):
        if self.owner in self.sessions:
            self.sessions[self.owner] = (
                perf_counter() + 30,
                self.sessions[self.owner][1],
            )
        self.owner = self.request = None
