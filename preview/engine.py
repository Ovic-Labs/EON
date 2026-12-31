"""Single-flight adapter around the public ERS SDK. No media persistence."""

import json
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import Event, Lock
from time import perf_counter

from eon_ers import ERS, __version__
from eon_ers.errors import ERSError, InvalidInputError, ResourceError
from eon_ers.media import Context, audio, vision
from eon_ers.multimodal import Options, Sample
from eon_ers.wire import read

from .contract import Problem, validate_measurements

KINDS = ("vision", "audio", "video")
MAX_BYTES = 16 * 1024 * 1024
LIMIT_MS = 30000


@dataclass(frozen=True)
class Budget(Context):
    paused: Event = field(default_factory=Event)

    def guard(self, allocation=0):
        super().guard(allocation)
        while self.paused.is_set():
            self.cancel.wait(0.05)
            super().guard(allocation)


def elapsed(t):
    return round(1000 * (perf_counter() - t), 3)


class Engine:
    def __init__(
        self,
        directory="",
        timeout=LIMIT_MS,
        *,
        test_fixtures=False,
        background=(255, 255, 255),
        threads=1,
        models_dir=None,
        threshold=0.75,
        nms=0.35,
        minimum=0.5,
        margin=0.1,
        interval_ms=200,
    ):
        self.sdk = ERS(
            model_directory=directory,
            device="cpu",
            thread_count=threads,
            timeout_ms=timeout,
            max_input_bytes=MAX_BYTES,
            memory_limit_mb=512,
            log_level="ERROR",
        )
        self.lock = Lock()
        self.job = None
        self.models = {}
        self.last = None
        self.started = perf_counter()
        self.recent = deque(maxlen=1200)
        self.counts = dict(completed=0, failed=0, cancelled=0, rejected=0)
        self.process = None
        try:
            import psutil

            self.process = psutil.Process()
            self.process.cpu_percent()
        except (ImportError, OSError):
            pass
        self.test_fixtures = test_fixtures is True
        self.background = background
        self.mode = "FIXTURE_TEST" if self.test_fixtures else "SIGNAL_ANALYSIS"
        self.cues = None
        self.detector = None
        self.load_ms = {}
        self.last_measurement = None
        self.config = dict(
            mode=self.mode,
            version=__version__,
            background=background,
            threads=threads,
            timeout_ms=timeout,
            max_bytes=MAX_BYTES,
            interval_ms=interval_ms,
            frame_limit=1800,
            audio_hz=16000,
        )
        if not self.test_fixtures:
            from eon_ers import signals

            signals.cv2.setNumThreads(threads)
            self.detector = signals.Detector() if models_dir is None else None
            self.config.update(
                detector=signals.CASCADE_PIN
                if self.detector is not None and self.detector.net is not None
                else None,
                opencv=signals.cv2.__version__,
                vad=signals.webrtcvad.__version__,
            )
            for k in ("vision", "audio"):
                self.models[k] = dict(
                    id=None,
                    version=None,
                    loaded=False,
                    stage="UNAVAILABLE",
                    error="NO_QUALIFIED_MODEL",
                )
        if models_dir is not None and not self.test_fixtures:
            from eon_ers.cues import CueRuntime

            self.mode = "EXPERIMENTAL_CUES"
            self.cues = CueRuntime(
                Path(models_dir), threads, threshold, nms, minimum, margin
            )
            self.detector = self.cues
            self.models = self.cues.models
            self.load_ms = self.cues.load_ms
            self.config.update(
                model_pins={
                    k: m["model_artifact_sha256"] for k, m in self.models.items()
                },
                mode=self.mode,
                detector=self.models["detector"]["model_artifact_sha256"],
                threshold=threshold,
                nms=nms,
                live_voice_tail_ms=200,
                minimum=minimum,
                margin=margin,
                preprocessing="oriented-rgb8/similarity112/wave16k-spectral-v3",
            )
        for ref in self.sdk.catalog.refs if self.test_fixtures else ():
            start = perf_counter()
            info = dict(id=ref.model_id, version=ref.version, loaded=False, error=None)
            try:
                self.sdk.activate(ref.model_id, experimental=True)
                meta = read(self.sdk.catalog.artifact(ref).with_name("manifest.json"))
                info.update(
                    loaded=True,
                    labels=meta["labels"],
                    stage=meta["stage"],
                    architecture=meta["architecture"],
                    scope=meta["dataset"]["scope"],
                    model_artifact_sha256=ref.pin,
                    license=meta["license"],
                )
            except ERSError as exc:
                info["error"] = exc.code
                self.sdk.unload_model(ref.modality)
            self.models[ref.modality] = info
            self.load_ms[ref.modality] = elapsed(start)
        self.config["models"] = self.models
        self.fingerprint = sha256(
            json.dumps(self.config, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self.diagnostics = dict(
            sdk=self.sdk.doctor(),
            configuration=self.config,
            config_sha256=self.fingerprint,
        )

    def health(self, key=None):
        with self.lock:
            now = perf_counter()
            loaded = sum(m["loaded"] for m in self.models.values())
            state = (
                "RUNNING"
                if self.job
                else "READY"
                if loaded == len(self.models)
                else "DEGRADED"
                if loaded
                else "MODEL_UNAVAILABLE"
            )
            progress = None
            if self.job and self.job["id"] == key:
                progress = {k: self.job[k] for k in ("frames", "timestamp_us")}
                progress["paused"] = self.job["ctx"].paused.is_set()
            cpu = rss = None
            if self.process:
                try:
                    cpu = self.process.cpu_percent()
                    rss = self.process.memory_info().rss
                except OSError:
                    pass
            return dict(
                schema_version="1",
                version=__version__,
                state=state,
                mode=self.mode,
                production_qualified=False,
                model_load_ms=self.load_ms,
                last_measurement=self.last_measurement,
                config_sha256=self.fingerprint,
                detector=self.config.get("detector"),
                backend="cpu",
                models=self.models,
                active=int(self.job is not None),
                queue=0,
                counts=self.counts.copy(),
                last_success=self.last,
                progress=progress,
                cpu_percent=cpu,
                rss_bytes=rss,
                per_second=sum(t > now - 60 for t in self.recent)
                / max(1, min(now - self.started, 60)),
                timeout_ms=self.sdk.config.timeout_ms,
                max_bytes=MAX_BYTES,
            )

    def control(self, key, action):
        with self.lock:
            if not self.job or self.job["id"] != key:
                raise Problem(404, "NO_JOB")
            ctx = self.job["ctx"]
            if action == "cancel":
                ctx.cancel.set()
            elif action == "pause" and self.job["video"]:
                ctx.paused.set()
            elif action == "resume" and self.job["video"]:
                ctx.paused.clear()
            else:
                raise Problem(400, "INVALID_CONTROL")

    def begin(self, key, parts):
        with self.lock:
            if self.job:
                self.counts["rejected"] += 1
                raise Problem(429, "BUSY")
            ctx = Budget(self.sdk.config)
            self.job = dict(
                id=key, ctx=ctx, video="video" in parts, frames=0, timestamp_us=None
            )
            return ctx

    def run(self, key, parts, stamp=0, ctx=None, *, live=False):
        if ctx is None:
            ctx = self.begin(key, parts)
        outcome = "failed"
        try:
            if (
                not parts
                or not set(parts) <= set(KINDS)
                or any(type(v) is not bytes or not v for v in parts.values())
                or sum(map(len, parts.values())) > MAX_BYTES
            ):
                raise Problem(400, "BAD_REQUEST")
            received_at = datetime.now(timezone.utc).isoformat()
            digests = {k: sha256(v).hexdigest() for k, v in parts.items()}
            result = (
                self._process(ctx, parts, stamp)
                if self.test_fixtures
                else self._measure(ctx, parts, stamp, live=live)
            )
            e = result["estimate"]
            used = e["fusion"]["used"]
            result.update(
                mode=self.mode,
                config_sha256=self.fingerprint,
                started_at=received_at,
                input_sha256=digests,
                model_artifact_sha256={
                    k: m["model_artifact_sha256"]
                    for k, m in self.models.items()
                    if m["loaded"]
                },
                execution="MULTIMODAL"
                if len(used) > 1
                else "SINGLE_CHANNEL"
                if used
                else "NO_FUSION",
            )
            if not self.test_fixtures:
                validate_measurements(result)
            if e["status"] == "PROCESSING_ERROR":
                raise Problem(500, "INFERENCE_FAILED")
            result["backend_ms"] = elapsed(ctx.start)
            ctx.guard()
            outcome = "completed"
            return dict(schema_version="1", id=key, **result)
        except (ERSError, Problem) as exc:
            if ctx.cancel.is_set():
                outcome = "cancelled"
                raise Problem(409, "CANCELLED") from None
            if (perf_counter() - ctx.start) * 1000 >= ctx.config.timeout_ms:
                raise Problem(408, "TIMEOUT") from None
            if isinstance(exc, Problem):
                raise
            raise Problem(422, exc.code) from None
        finally:
            with self.lock:
                if outcome == "completed":
                    self.last_measurement = result["estimate"]["timestamp"]
                    if result["estimate"]["fusion"]["used"]:
                        self.last = self.last_measurement
                    self.recent.append(perf_counter())
                self.counts[outcome] += 1
                self.job = None

    def _measure(self, ctx, parts, stamp, *, live=False):
        from eon_ers.signals import inspect_audio, inspect_video, read_image

        def progress(n, t):
            ctx.guard()
            with self.lock:
                self.job.update(frames=n, timestamp_us=t)

        media = {}
        errors = {}
        timings = {}
        observations = {}

        def frame_cue(pixels, face, stamp, index):
            ctx.guard()
            value = self.cues.predict("vision", pixels, face, stamp)
            value["frame_index"] = index
            observations.setdefault("video", []).append(value)

        def audio_cue(samples, info):
            ctx.guard()
            info["live_window"] = live
            observations["audio"] = [self.cues.predict("audio", samples, info, stamp)]

        for kind, data in parts.items():
            ctx.guard()
            start = perf_counter()
            try:
                if kind == "vision":
                    picture, info, timing = read_image(data, ctx, self.background)
                    t = perf_counter()
                    info["face_detection"] = self.detector.detect(picture.pixels)
                    timing["face_detection_ms"] = elapsed(t)
                    info["timestamp_us"] = stamp
                    if self.cues:
                        ctx.guard()
                        observations[kind] = [
                            self.cues.predict(
                                kind, picture.pixels, info["face_detection"], stamp
                            )
                        ]
                elif kind == "audio":
                    info, timing = inspect_audio(
                        data, ctx, audio_cue if self.cues else None
                    )
                    info.update(info["original_media"])
                    info["timestamp_us"] = stamp
                else:
                    info, timing = inspect_video(
                        data,
                        ctx,
                        self.detector,
                        progress,
                        self.config["interval_ms"],
                        frame_cue if self.cues else None,
                    )
                    if info["status"] == "PARTIAL":
                        errors[kind] = "ERS_001"
                media[kind] = info
                for phase in ["model_inference_ms", "crop_ms", "model_prepare_ms"]:
                    values = [
                        r[phase]
                        for r in observations.get(kind, [])
                        if r.get(phase) is not None
                    ]
                    timing[phase] = sum(values) if values else None
                timings[kind] = dict(**timing, total_ms=elapsed(start))
            except ERSError as exc:
                observations.pop(kind, None)
                ctx.guard()
                errors[kind] = exc.code
        if not media:
            code = next(iter(errors.values()))
            if set(parts) == {"audio"} and code in ("ERS_001", "ERS_006"):
                raise Problem(415 if code == "ERS_006" else 422, "INVALID_AUDIO")
            raise Problem(415 if code == "ERS_006" else 422, code)
        channels = {}
        for k in KINDS:
            reason = (
                "DISABLED"
                if k not in parts
                else "PARTIALLY_COMPLETED"
                if k in media and k in errors
                else "UNSUPPORTED_MEDIA"
                if errors.get(k) == "ERS_006"
                else "INVALID_INPUT"
                if k in errors
                else "MODEL_UNAVAILABLE"
            )
            channels[k] = dict(
                status=reason,
                reason=reason,
                evidence=[],
                temporal=None,
                reliability=None,
                weight=None,
            )
        estimate = dict(
            timestamp=datetime.now(timezone.utc).isoformat(),
            status="PARTIALLY_COMPLETED" if errors else "MODEL_UNAVAILABLE",
            modalities=channels,
            estimated_signals=dict(
                category=None, scores={}, probabilities_validated=False
            ),
            fusion=dict(strategy=None, used=[], scores=[]),
            uncertainty=dict(sources=["MODEL_UNAVAILABLE"], calibration="UNAVAILABLE"),
            conflict=dict(status="INSUFFICIENT_INFORMATION"),
            explanation=dict(
                available=list(media),
                excluded={k: v["reason"] for k, v in channels.items()},
                contributions={},
            ),
            processing=dict(fusion_ms=None),
        )
        if self.cues:
            from eon_ers.cues import combine

            combine(estimate, media, observations, self.models)
            if channels["video"]["temporal"]:
                timings["video"]["temporal_ms"] = channels["video"]["temporal"][
                    "analysis_ms"
                ]
            estimate["processing"]["preprocessing_sha256"] = sha256(
                self.config["preprocessing"].encode()
            ).hexdigest()
            estimate["processing"]["models"] = {
                k: dict(
                    id=m["id"], version=m["version"], stage=m["stage"], error=m["error"]
                )
                for k, m in self.models.items()
            }
        return dict(
            estimate=estimate,
            requested=list(parts),
            errors=errors,
            timing=timings,
            media=media,
        )

    def _process(self, ctx, parts, stamp):
        inputs = {}
        errors = {}
        timing = {}
        media = {}

        def sink(row):
            ctx.guard()
            if len(rows) >= 300 or row.timestamp_us > 60_000_000:
                raise ResourceError("Clip limit")
            rows.append(row)
            with self.lock:
                self.job.update(frames=len(rows), timestamp_us=row.timestamp_us)

        for kind, data in parts.items():
            ctx.guard()
            net = "audio" if kind == "audio" else "vision"
            if not self.models[net]["loaded"]:
                errors[kind] = "ERS_005"
                continue
            t = perf_counter()
            prep = None
            try:
                if kind == "vision":
                    picture = vision.process(
                        data,
                        vision.Profile(normalize=False),
                        timestamp_us=stamp,
                        context=ctx,
                    )
                    media[kind] = dict(
                        width=picture.pixels.shape[1],
                        height=picture.pixels.shape[0],
                        format=picture.report["source_format"],
                    )
                    prep = elapsed(t)
                    # The whole frame is the synthetic icon canvas. No face localization.
                    value = self.sdk.analyze_image(
                        picture, pre_cropped=True, timestamp_us=stamp
                    )
                elif kind == "audio":
                    sound = audio.process(
                        data, target_rate=16000, mono=True, context=ctx
                    )
                    media[kind] = sound.report["original"]
                    prep = elapsed(t)
                    value = self.sdk.analyze_audio(sound)
                elif kind == "video":
                    rows = []
                    info = self.sdk.analyze_video(
                        data,
                        200,
                        max_frames=1801,
                        batch_size=1,
                        pre_cropped=True,
                        context=ctx,
                        sink=sink,
                    )
                    report = info["report"]["stream"]
                    if (
                        report["decoded"] > 1800
                        or report["last_us"] is not None
                        and report["last_us"] > 60_000_000
                    ):
                        raise ResourceError("Clip limit")
                    if not rows or report["status"] != "processed":
                        raise InvalidInputError("Incomplete video")
                    media[kind] = dict(
                        **report,
                        selected=len(rows),
                        skipped=report["decoded"] - len(rows),
                        sampled_fps=len(rows) / (perf_counter() - t),
                    )
                    value = rows
                else:
                    raise InvalidInputError("Unknown modality")
                inputs["image" if kind == "vision" else kind] = Sample(value)
            except ERSError as exc:
                errors[kind] = exc.code
                media.pop(kind, None)
            finally:
                duration = elapsed(t)
                timing[kind] = dict(
                    total_ms=duration,
                    preprocess_ms=prep,
                    recognition_ms=round(duration - prep, 3)
                    if prep is not None
                    else None,
                )
        ctx.guard()
        if not inputs:
            codes = list(errors.values())
            code = next((k for k in codes if k != "ERS_005"), "ERS_005")
            raise Problem(503 if code == "ERS_005" else 422, code)
        opts = Options(
            enabled=tuple(parts),
            interval_ms=self.config["interval_ms"],
            frames=300,
            window_us=60_000_000,
            duration_us=60_000_000,
            decode_limit=1800,
        )
        estimate = self.sdk.analyze_multimodal(**inputs, options=opts, context=ctx)
        if estimate.status in ("FAILED", "CANCELLED"):
            raise Problem(422, estimate.processing["error"] or "ERS_001")
        errors.update(estimate.processing["errors"])
        return dict(
            estimate=estimate.as_dict(),
            requested=list(parts),
            errors=errors,
            timing=timing,
            media=media,
        )

    def close(self):
        with self.lock:
            if self.job:
                self.job["ctx"].cancel.set()
        self.sdk.close()
