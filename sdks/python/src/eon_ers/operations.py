"""Single-flight CPU service boundary. One instance per worker."""

import json
import sys
from threading import Condition, Event
from time import perf_counter
from typing import Any
from uuid import uuid4

from . import ERS
from .errors import (
    ConfigurationError,
    ERSError,
    ModelUnavailableError,
    ResourceError,
    RuntimeError,
)
from .media.common import Context
from .multimodal import Estimate


class Runtime:
    def __init__(
        self, profile: str, required: tuple[str, ...] = ("vision", "audio")
    ) -> None:
        if (
            type(required) is not tuple
            or not required
            or any(k not in ("vision", "audio") for k in required)
            or len(set(required)) != len(required)
        ):
            raise ConfigurationError("Specify distinct required networks")
        self._profile = profile
        self._required = required
        self._id = uuid4().hex
        self._state = "UNINITIALIZED"
        self._lock = Condition()
        self._sdk: ERS | None = None
        self._cancel = Event()
        self._models: dict[str, str] = {}
        self._metrics: dict[str, int | float | None] = dict(
            requests=0,
            successful=0,
            failed=0,
            cancelled=0,
            rejected=0,
            partial=0,
            last_request_ms=None,
            load_ms=None,
        )
        self._error: str | None = None
        self._deps = False

    def health(self) -> dict[str, Any]:
        with self._lock:
            return dict(
                runtime_id=self._id,
                state=self._state,
                live=self._sdk is not None,
                ready=self._state == "READY",
                dependencies=self._deps,
                models=dict(self._models),
                required=list(self._required),
                error=self._error,
                active=int(self._state in ("RUNNING", "SHUTTING_DOWN")),
                queue_depth=0,
                metrics=self._metrics.copy(),
                production_qualified=False,
            )

    def start(self, *, experimental: bool = False) -> None:
        with self._lock:
            if self._state not in ("UNINITIALIZED", "STOPPED", "FAILED"):
                raise RuntimeError("Runtime already active")
            self._state = "INITIALIZING"
            self._error = None
            self._deps = False
        start = perf_counter()
        sdk = None
        try:
            sdk = ERS.load(self._profile)
            deps = bool(sdk.health()["media"])
            if not deps:
                raise ModelUnavailableError("Install media dependencies")
            for kind in self._required:
                if kind not in sdk.profile.options().enabled and not (
                    kind == "vision" and "video" in sdk.profile.options().enabled
                ):
                    raise ConfigurationError("Required network disabled")
                sdk.activate(f"ers-{kind}-synthetic", experimental=experimental)
            models = {n["modality"]: n["model_id"] for n in sdk.loaded_models()}
        except BaseException as exc:
            if sdk:
                sdk.close()
            with self._lock:
                self._state = "FAILED"
                self._error = (
                    exc.code if isinstance(exc, ERSError) else "INITIALIZATION"
                )
                self._metrics["load_ms"] = (perf_counter() - start) * 1000
                self._lock.notify_all()
            raise
        with self._lock:
            self._sdk = sdk
            self._deps = deps
            self._models = models
            self._state = "READY"
            self._metrics["load_ms"] = (perf_counter() - start) * 1000
            self._lock.notify_all()

    def _count(self, k: str) -> None:
        self._metrics[k] = (self._metrics[k] or 0) + 1

    def analyze(
        self, *, image: Any = None, audio: Any = None, video: Any = None
    ) -> Estimate:
        with self._lock:
            self._count("requests")
            sdk = self._sdk
            if not sdk or self._state not in ("READY", "DEGRADED"):
                self._count("rejected")
                raise ResourceError("Worker busy or unavailable")
            self._cancel = Event()
            self._state = "RUNNING"
        start = perf_counter()
        modality_ms: dict[str, float] = {}
        outcome = "failed"
        code: str | None = "INTERNAL"
        try:
            result = sdk.analyze_multimodal(
                image=image,
                audio=audio,
                video=video,
                context=Context(sdk.config, self._cancel),
            )
            modality_ms = dict(result.processing["modality_ms"])
            code = result.processing["error"] or next(
                iter(result.processing["errors"].values()), None
            )
            if result.status == "CANCELLED":
                outcome = "cancelled"
            elif result.status == "COMPLETED":
                outcome = "successful"
            elif result.status == "PARTIALLY_COMPLETED":
                outcome = "partial"
            return result
        except ERSError as exc:
            code = exc.code
            raise
        finally:
            with self._lock:
                duration = (perf_counter() - start) * 1000
                self._metrics["last_request_ms"] = duration
                for k in ("vision", "audio", "video"):
                    self._metrics[f"last_{k}_ms"] = modality_ms.get(k)
                self._count(outcome)
                self._error = code
                if self._state == "SHUTTING_DOWN":
                    self._close()
                else:
                    self._state = (
                        "DEGRADED"
                        if outcome == "failed" or (code and outcome == "partial")
                        else "READY"
                    )
                self._lock.notify_all()
            level = "ERROR" if outcome == "failed" else "WARNING" if code else "INFO"
            from .config import LEVELS

            if LEVELS.index(level) >= LEVELS.index(sdk.config.log_level):
                try:
                    print(
                        json.dumps(
                            dict(
                                level=level,
                                event="inference",
                                runtime_id=self._id,
                                request_id=uuid4().hex,
                                models=[f"ers-{k}-synthetic" for k in self._required],
                                modalities=[
                                    k
                                    for k, v in (
                                        ("vision", image),
                                        ("audio", audio),
                                        ("video", video),
                                    )
                                    if v is not None
                                ],
                                duration_ms=duration,
                                outcome=outcome,
                                error=code,
                            )
                        ),
                        file=sys.stderr,
                    )
                except (ValueError, OSError):
                    pass

    def _close(self) -> None:
        if self._sdk:
            self._sdk.close()
        self._sdk = None
        self._models.clear()
        self._state = "STOPPED"

    def stop(self, *, cancel: bool = False, timeout: float = 30) -> None:
        if type(timeout) not in (float, int) or not 0 <= timeout <= 3600:
            raise ConfigurationError("Invalid timeout")
        with self._lock:
            if self._state == "INITIALIZING":
                raise RuntimeError("Initialization in progress")
            if self._state in ("RUNNING", "SHUTTING_DOWN"):
                self._state = "SHUTTING_DOWN"
                if cancel:
                    self._cancel.set()
                if not self._lock.wait_for(
                    lambda: self._state != "SHUTTING_DOWN", timeout
                ):
                    raise ResourceError("Shutdown still pending")
            else:
                self._close()
