"""CPU lifecycle with opt-in research networks."""

import json
import sys
from enum import StrEnum
from pathlib import Path
from threading import Event
from types import TracebackType
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Never, Self

if TYPE_CHECKING:
    from .batch import Job, Outcome
    from .media import Context
    from .multimodal import Estimate, Options, Session

from .config import LEVELS
from .config import ERSConfig as ERSConfig
from .developer import Developer, Profile
from .errors import RuntimeError, UnsupportedOperationError

__version__ = "0.6.1"
SCHEMA_VERSION = "1.0.0"


class State(StrEnum):
    UNINITIALIZED = "UNINITIALIZED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


class ERS(Developer):
    """Local CPU SDK. Media operations require the optional media extra."""

    _state: State

    def __init__(self, *, auto_start: bool = True, **options: object) -> None:
        self._models = {}
        self._profile = Profile()
        self._config = ERSConfig.resolve(**options)
        self._state = State.UNINITIALIZED
        if auto_start:
            self.initialize()

    @classmethod
    def load(cls, config: str | Path | None = None, **overrides: object) -> Self:
        """Load JSON, overlay explicit runtime options and start without loading weights."""
        from .developer import load_profile

        profile = load_profile(Path(config)) if config is not None else Profile()
        values = {**profile.runtime, **overrides}
        ERSConfig.resolve(**values)
        sdk = cls(**values)
        sdk._profile = profile
        return sdk

    @property
    def state(self) -> State:
        return self._state

    @property
    def config(self) -> ERSConfig:
        return self._config

    def _transition(self, state: State, level: str = "INFO") -> None:
        self._state = state
        if LEVELS.index(level) >= LEVELS.index(self.config.log_level):
            try:
                print(
                    json.dumps(
                        dict(level=level, event="lifecycle", state=state, device="cpu")
                    ),
                    file=sys.stderr,
                )
            except (OSError, ValueError):
                pass

    def initialize(self) -> None:
        if self.state != State.UNINITIALIZED:
            raise RuntimeError("Initialize a fresh instance")
        self._transition(State.INITIALIZING, "DEBUG")
        self._transition(State.READY)

    def close(self) -> None:
        self._models.clear()
        if self.state == State.READY:
            self._transition(State.STOPPING, "DEBUG")
        if self.state != State.STOPPED:
            self._transition(State.STOPPED)

    def analyze_multimodal(
        self,
        *,
        image: Any = None,
        audio: Any = None,
        video: Any = None,
        options: "Options | None" = None,
        context: "Context | None" = None,
    ) -> "Estimate":
        from .multimodal import Sample
        from .multimodal.pipeline import analyze

        inputs = {
            k: x if isinstance(x, Sample) else Sample(x)
            for k, x in (("vision", image), ("audio", audio), ("video", video))
            if x is not None
        }
        return analyze(
            self,
            inputs,
            self.profile.options() if options is None else options,
            context,
        )

    def process_batch(
        self,
        jobs: "Iterable[Job]",
        *,
        batch_size: int | None = None,
        cancel: Event | None = None,
        progress: "Callable[[Outcome],None]|None" = None,
        fail_fast: bool = False,
    ) -> "Iterator[Outcome]":
        from .batch import process

        return process(
            self,
            jobs,
            batch_size=batch_size,
            cancel=cancel,
            progress=progress,
            fail_fast=fail_fast,
        )

    def create_stream_session(self, options: "Options | None" = None) -> "Session":
        from .multimodal import Session

        self._ready()
        return Session(self, self.profile.options() if options is None else options)

    def recognize(self, source: object) -> Never:
        raise UnsupportedOperationError("Recognition requires a future backend")

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
