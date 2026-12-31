"""One SQLite connection per bounded transaction on a private local volume."""

import os
import sqlite3 as sql
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from threading import Condition, Event
from time import perf_counter, sleep
from typing import Self, TypeVar

from cryptography.exceptions import InvalidTag

from ..core import now
from ..validation import EMSException, instant, utc
from .migrations import APP_ID, VERSION, migrate
from .ports import Access, StorageError, require
from .vault import Vault

T = TypeVar("T")
DB = sql.Connection


def plus(at: str, seconds: int) -> str:
    return utc(instant(at) + timedelta(seconds=seconds))


def provision(path: Path, data: bytes) -> None:
    try:
        fd = os.open(
            path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_BINARY
            if os.name == "nt"
            else os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError:
        raise StorageError("ALREADY_EXISTS") from None
    except OSError:
        raise StorageError("STORAGE_UNAVAILABLE") from None
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise StorageError("STORAGE_UNAVAILABLE") from None


class Database:
    def __init__(
        self,
        path: Path,
        key: bytes,
        *,
        ttl: int,
        create: bool = False,
        timeout_ms: int = 500,
        clock: Callable[[], datetime] = now,
    ):
        require(
            isinstance(path, Path)
            and path.is_absolute()
            and not path.is_symlink()
            and not str(path).startswith("//")
            and not str(path).startswith(chr(92) * 2)
        )
        require(
            type(create) is bool
            and type(ttl) is int
            and 1 <= ttl <= 31536000
            and type(timeout_ms) is int
            and 1 <= timeout_ms <= 5000
        )
        require(type(key) is bytes and len(key) == 32, "INVALID_KEY")
        self._path = path
        self._v = Vault(key)
        self._clock = clock
        self._ttl = ttl
        self._timeout = timeout_ms / 1000
        self._lock = Condition()
        self._closed = False
        # Every operation takes a SQLite writer lock, including audited reads.
        # Queue local writers fairly instead of racing independent busy handlers.
        self._queue: deque[object] = deque()
        self._queue_timeouts = self._wait_us = 0
        self._active = self._peak = self._transactions = self._retries = 0
        if create:
            provision(path, b"")
        self._run(lambda c, t: migrate(c, self._v.id, fresh=create), startup=True)
        self.maintain()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._lock.wait_for(lambda: self._active == 0)

    def usage(self) -> dict[str, int]:
        with self._lock:
            return {
                "active": self._active,
                "peak": self._peak,
                "transactions": self._transactions,
                "retries": self._retries,
                "queue_timeouts": self._queue_timeouts,
                "wait_us": self._wait_us,
            }

    def _run(self, fn: Callable[[DB, str], T], *, startup: bool = False) -> T:
        with self._lock:
            require(not self._closed, "STORAGE_UNAVAILABLE")
            require(self._active < 16, "STORAGE_BUSY")
            self._active += 1
            self._peak = max(self._peak, self._active)
            ticket = object()
            self._queue.append(ticket)
        try:
            with self._lock:
                started = perf_counter()
                admitted = self._lock.wait_for(
                    lambda: self._queue[0] is ticket, 3 * self._timeout + 0.03
                )
                self._wait_us += round((perf_counter() - started) * 1e6)
                if not admitted:
                    self._queue_timeouts += 1
                    raise StorageError("STORAGE_BUSY")
            for attempt in range(3):
                try:
                    require(
                        self._path.is_file() and not self._path.is_symlink(),
                        "STORAGE_UNAVAILABLE",
                    )
                    c = sql.connect(
                        self._path.as_uri() + "?mode=rw",
                        uri=True,
                        isolation_level=None,
                        timeout=self._timeout,
                    )
                    try:
                        c.row_factory = sql.Row
                        for pragma in (
                            "foreign_keys=ON",
                            "secure_delete=ON",
                            "trusted_schema=OFF",
                            "temp_store=MEMORY",
                            "synchronous=FULL",
                        ):
                            c.execute("PRAGMA " + pragma)
                        c.execute("BEGIN IMMEDIATE")
                        at = utc(self._clock())
                        if not startup:
                            require(
                                c.execute("PRAGMA application_id").fetchone()[0]
                                == APP_ID
                                and c.execute("PRAGMA user_version").fetchone()[0]
                                == VERSION
                                and c.execute(
                                    "SELECT 1 FROM migrations WHERE version=? AND key_id=?",
                                    (VERSION, self._v.id),
                                ).fetchone()
                                is not None,
                                "INTEGRITY_ERROR",
                            )
                            self._sweep(c, at)
                            if c.total_changes:
                                c.commit()
                                c.execute("BEGIN IMMEDIATE")
                        result = fn(c, at)
                        c.commit()
                        with self._lock:
                            self._transactions += 1
                        return result
                    finally:
                        c.close()
                except sql.OperationalError as ex:
                    if getattr(ex, "sqlite_errorcode", 0) in (
                        sql.SQLITE_BUSY,
                        sql.SQLITE_LOCKED,
                    ):
                        if attempt < 2:
                            with self._lock:
                                self._retries += 1
                            sleep(0.01 * (attempt + 1))
                            continue
                        raise StorageError("STORAGE_BUSY") from None
                    raise StorageError("STORAGE_UNAVAILABLE") from None
                except (
                    sql.DatabaseError,
                    InvalidTag,
                    ValueError,
                    TypeError,
                    KeyError,
                    EMSException,
                    OverflowError,
                ):
                    raise StorageError("INTEGRITY_ERROR") from None
                except OSError:
                    raise StorageError("STORAGE_UNAVAILABLE") from None
            raise StorageError("STORAGE_BUSY")
        finally:
            with self._lock:
                self._queue.remove(ticket)
                self._active -= 1
                self._lock.notify_all()

    def _scope(self, a: Access, permission: str) -> str:
        require(type(a) is Access, "EMS_PERMISSION_DENIED")
        a.check(permission)
        return self._v.token("scope", a.grant.session_id, a.grant.interaction_id)

    def _log(self, c: DB, at: str, scope: str, action: str) -> None:
        c.execute(
            "INSERT INTO audit(scope,action,at,purge) VALUES(?,?,?,?)",
            (scope, action, at, plus(at, min(self._ttl, 86400))),
        )

    def _sweep(self, c: DB, at: str) -> int:
        raise NotImplementedError

    def maintain(self) -> int:
        return self._run(lambda c, t: c.total_changes)

    def run_retention(self, stop: Event, interval_seconds: int = 1) -> None:
        """Host worker loop. Propagate maintenance errors to the supervisor."""
        require(
            type(interval_seconds) is int
            and 1 <= interval_seconds <= min(3600, self._ttl)
        )
        while not stop.is_set():
            self.maintain()
            stop.wait(interval_seconds)

    def health(self) -> str:
        def check(c: DB, t: str) -> str:
            migrate(c, self._v.id)
            require(
                c.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "INTEGRITY_ERROR",
            )
            return "AVAILABLE"

        try:
            return self._run(check)
        except StorageError as exc:
            return exc.code

    def _verify_snapshot(self, c: DB) -> None:
        migrate(c, self._v.id)
        require(
            c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            and c.execute("PRAGMA foreign_key_check").fetchone() is None,
            "INTEGRITY_ERROR",
        )

    def backup(self, path: Path) -> None:
        require(path.is_absolute() and path != self._path)

        def snapshot(c: DB, t: str) -> bytes:
            require(
                c.execute("PRAGMA page_count").fetchone()[0]
                * c.execute("PRAGMA page_size").fetchone()[0]
                <= 128 * 1024**2,
                "SNAPSHOT_LIMIT",
            )
            self._verify_snapshot(c)
            return self._v.seal("backup:v1", c.serialize())

        provision(path, self._run(snapshot))

    @classmethod
    def restore(
        cls,
        backup: Path,
        path: Path,
        key: bytes,
        *,
        ttl: int,
        erased_event_ids: list[str],
    ) -> Self:
        require(path.is_absolute() and not path.exists() and not backup.is_symlink())
        try:
            with backup.open("rb") as f:
                data = f.read(128 * 1024**2 + 29)
            require(len(data) <= 128 * 1024**2 + 28, "SNAPSHOT_LIMIT")
            plain = Vault(key).open("backup:v1", data)
        except (OSError, ValueError, InvalidTag):
            raise StorageError("INVALID_BACKUP") from None
        require(type(erased_event_ids) is list and len(erased_event_ids) <= 100000)
        # No unreconciled copy is exposed at the target path. Work on the
        # authenticated snapshot in a private staging directory and provision only after reconciliation.
        import tempfile

        with tempfile.TemporaryDirectory(dir=path.parent) as staging:
            private = Path(staging) / "staging.db"
            provision(private, plain)
            db = cls(private, key, ttl=ttl)
            try:
                require(db.health() == "AVAILABLE", "INTEGRITY_ERROR")
                db._reconcile(erased_event_ids)

                def verified(c: DB, t: str) -> bytes:
                    db._verify_snapshot(c)
                    return c.serialize()

                image = db._run(verified)
                provision(path, image)
            finally:
                db.close()
        return cls(path, key, ttl=ttl)

    def _reconcile(self, ids: list[str]) -> None:
        raise NotImplementedError
