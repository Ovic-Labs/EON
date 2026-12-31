"""Bounded, sequential batches with per-item contexts and no implicit persistence."""

from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event
from typing import Any, Callable, Iterable, Iterator

from . import ERS
from .errors import ERSError, InvalidInputError
from .media import Context
from .media.common import identifier
from .multimodal import Estimate, Sample


@dataclass(frozen=True)
class Job:
    request_id: str
    image: Sample | None = None
    audio: Sample | None = None
    video: Sample | None = None


@dataclass(frozen=True)
class Outcome:
    index: int
    request_id: str
    status: str
    result: Estimate | None
    error: str | None

    def as_dict(self) -> dict[str, Any]:
        return dict(
            index=self.index,
            request_id=self.request_id,
            status=self.status,
            error=self.error,
            result=self.result.as_dict() if self.result else None,
        )


def process(
    sdk: ERS,
    jobs: Iterable[Job],
    *,
    cancel: Event | None = None,
    progress: Callable[[Outcome], None] | None = None,
    fail_fast: bool = False,
    batch_size: int | None = None,
) -> Iterator[Outcome]:
    """Yield individual results in input order. A chunk never retains raw media."""
    from itertools import islice

    sdk._ready()
    size = sdk.profile.batch_size if batch_size is None else batch_size
    if type(size) is not int or not 1 <= size <= 256 or type(fail_fast) is not bool:
        raise InvalidInputError("Check batch options")
    stop = cancel or Event()
    it = iter(jobs)
    from uuid import uuid4

    correlation = uuid4().hex
    i = 0
    while not stop.is_set():
        count = 0
        for job in islice(it, size):
            if stop.is_set():
                return
            key = f"item_{i}"
            try:
                if not isinstance(job, Job):
                    raise InvalidInputError("Expected Job")
                key = identifier(job.request_id)
                inputs = {
                    k: x
                    for k, x in (
                        ("vision", job.image),
                        ("audio", job.audio),
                        ("video", job.video),
                    )
                    if x is not None
                }
                opts = sdk.profile.options()
                if not inputs or not inputs.keys() <= set(opts.enabled):
                    raise InvalidInputError("Check modalities")
                from .multimodal.pipeline import analyze

                result = analyze(
                    sdk,
                    inputs,
                    replace(opts, enabled=tuple(inputs)),
                    Context(sdk.config, stop),
                )
                code = result.processing["error"] or next(
                    iter(result.processing["errors"].values()), None
                )
                row = Outcome(i, key, result.status, result, code)
            except ERSError as exc:
                row = Outcome(i, key, "FAILED", None, exc.code)
            sdk._event("batch", correlation, i, row.status, row.error)
            if progress:
                progress(row)
            yield row
            if stop.is_set() or (fail_fast and row.error):
                return
            i += 1
            count += 1
        if count < size:
            return


def save(path: Path, rows: Iterable[Outcome]) -> int:
    """Write a new private JSONL file. Existing destinations are never replaced."""
    import os

    from .media.validation import canonical

    count = 0
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf8"
    ) as out:
        for row in rows:
            out.write(canonical(row.as_dict()) + "\n")
            count += 1
    return count
