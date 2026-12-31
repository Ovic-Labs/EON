"""Explicit result persistence in a caller-controlled private directory."""

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator
from uuid import uuid4

from .batch import Outcome
from .errors import InvalidInputError
from .media.validation import canonical


class ResultStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve(strict=True)
        self._owned: dict[str, tuple[os.stat_result, bytes]] = {}

    def persist(self, rows: Iterable[Outcome]) -> str:
        key = uuid4().hex
        path = self._root / (key + ".jsonl")
        digest = hashlib.sha256()
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as stream:
            identity = os.fstat(stream.fileno())
            try:
                for row in rows:
                    data = (canonical(row.as_dict()) + "\n").encode()
                    stream.write(data)
                    digest.update(data)
                stream.close()
            except BaseException:
                stream.close()
                if os.path.samestat(identity, path.lstat()):
                    path.unlink()
                raise
        self._owned[key] = (identity, digest.digest())
        return key

    def delete(self, key: str) -> None:
        if key not in self._owned:
            raise InvalidInputError("Unknown receipt")
        path = self._root / (key + ".jsonl")
        identity, digest = self._owned[key]
        if not os.path.samestat(identity, path.lstat()):
            raise InvalidInputError("Replaced file")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").digest() != digest:
                raise InvalidInputError("Modified result")
        path.unlink()
        del self._owned[key]

    @contextmanager
    def temporary(self, rows: Iterable[Outcome]) -> Iterator[Path]:
        key = self.persist(rows)
        try:
            yield self._root / (key + ".jsonl")
        finally:
            self.delete(key)
