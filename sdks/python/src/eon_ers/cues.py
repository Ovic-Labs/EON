"""Pinned local ONNX cue networks for development. No remote loading or identities."""

from __future__ import annotations

from hashlib import sha256
from importlib import import_module
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Any

import numpy as np

from .media.common import Report, check
from .signals import cv2, ms

BASE = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
REV = "e2191e9e8b692c19c7d96e2a1d789ab1df5b7259"
SPECS: dict[str, Report] = {
    "detector": dict(
        id="face_detection_yunet",
        version="2023mar",
        architecture="YuNet",
        file="face_detection_yunet_2023mar.onnx",
        size=232589,
        pin="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        license="MIT",
        labels=["face"],
        input="BGR8 HWC, longest side 320 and 640",
        dataset="YuNet training project, WIDER Face benchmark",
        runtime="OpenCV DNN",
    ),
    "vision": dict(
        id="facial_expression_recognition_mobilefacenet",
        version="2022july",
        architecture="MobileFaceNet",
        file="facial_expression_recognition_mobilefacenet_2022july.onnx",
        size=4791892,
        pin="4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9",
        license="Apache-2.0",
        labels=["angry", "disgust", "fearful", "happy", "neutral", "sad", "surprised"],
        input="RGB NCHW 1x3x112x112 [-1,1]",
        dataset="RAF-DB evaluation, complete training lineage unavailable",
        runtime="OpenCV DNN",
    ),
    "audio": dict(
        id="onnx-community/wav2vec2-base-superb-er-ONNX",
        version=REV,
        architecture="Wav2Vec2ForSequenceClassification",
        file="superb-er.onnx",
        size=378495202,
        pin="158cff05806c3e99a949414da4fa199051534dc1ef0fcaf361d6244571f54f7d",
        license="Apache-2.0",
        labels=["neu", "hap", "ang", "sad"],
        input="mono float32 1xT 16000 Hz, no normalization",
        dataset="SUPERB ER / IEMOCAP",
        runtime="ONNX Runtime CPU",
    ),
}
TARGET = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=float,
)


def url(k: str) -> str:
    if k == "audio":
        return f"https://huggingface.co/{SPECS[k]['id']}/resolve/{REV}/onnx/model.onnx"
    return (
        BASE
        + (
            "face_detection_yunet/"
            if k == "detector"
            else "facial_expression_recognition/"
        )
        + str(SPECS[k]["file"])
    )


def align(rgb: Any, points: Any) -> Any:
    """Least-squares non-reflecting similarity fit, with residual and scale checks."""
    p = np.asarray(points, dtype=float)
    check(
        p.shape == (5, 2)
        and bool(np.isfinite(p).all())
        and float(np.linalg.norm(p[0] - p[1])) >= 8
    )
    x, y = p.T
    A = np.zeros((10, 4))
    A[::2] = np.stack((x, -y, np.ones(5), np.zeros(5)), axis=1)
    A[1::2] = np.stack((y, x, np.zeros(5), np.ones(5)), axis=1)
    v, _, rank, _ = np.linalg.lstsq(A, TARGET.ravel(), rcond=None)
    check(rank == 4 and float(np.sqrt(np.mean((A @ v - TARGET.ravel()) ** 2))) < 9)
    a, b, u, w = v
    return cv2.warpAffine(
        rgb, np.array([[a, -b, u], [b, a, w]]), (112, 112), flags=cv2.INTER_LINEAR
    )


def spectral_gate(samples: Any) -> Report:
    """Reject steady narrow-band tones and spectrally flat noise after VAD."""
    frames = samples[: len(samples) // 320 * 320].reshape(-1, 320)
    active = frames[np.mean(frames**2, axis=1) > 1e-6]
    if not len(active):
        return dict(reason="LOW_ENERGY")
    power = np.abs(np.fft.rfft(active * np.hanning(320), axis=1)) ** 2 + 1e-16
    top3 = np.partition(power, -3, axis=1)[:, -3:].sum(axis=1)
    concentration = float(np.median(top3 / power.sum(axis=1)))
    flatness = float(
        np.median(np.exp(np.mean(np.log(power), axis=1)) / power.mean(axis=1))
    )
    return dict(
        median_top3_energy=concentration,
        median_flatness=flatness,
        reason="NARROW_BAND_TONE"
        if concentration > 0.97
        else "BROADBAND_NOISE"
        if flatness > 0.45
        else None,
    )


def score_decision(scores: Report, minimum: float, margin: float) -> Report:
    """Expose independent, uncalibrated acceptance checks without promoting a leader."""
    top, second = sorted(scores, key=lambda k: scores[k], reverse=True)[:2]
    gap = scores[top] - scores[second]
    reason = (
        "LOW_SCORE"
        if scores[top] < minimum
        else "AMBIGUOUS"
        if gap < margin or gap == 0
        else None
    )
    return dict(
        leader=top,
        leader_score=scores[top],
        runner_up=second,
        gap=gap,
        minimum=minimum,
        minimum_gap=margin,
        reason=reason,
        calibration="UNVALIDATED",
        calibrated_probability=None,
        reliability=None,
    )


class CueRuntime:
    def __init__(
        self,
        folder: Path,
        threads: int = 1,
        threshold: float = 0.75,
        nms: float = 0.35,
        minimum: float = 0.5,
        margin: float = 0.1,
    ):
        check(
            1 <= threads <= 8
            and 0 < threshold <= 1
            and 0 < nms < 1
            and 0 <= minimum <= 1
            and 0 <= margin <= 1
        )
        self.lock = RLock()
        self.threshold, self.nms, self.minimum, self.margin = (
            threshold,
            nms,
            minimum,
            margin,
        )
        self.models: dict[str, Report] = {}
        self.nets: dict[str, Any] = {}
        self.load_ms: dict[str, float] = {}
        for k, s in SPECS.items():
            t = perf_counter()
            m = self.models[k] = dict(
                **s,
                task=k,
                scope="research",
                training_metadata="Upstream pretrained weights. Full training records not supplied.",
                local_evaluation="NOT_PERFORMED",
                limitations=[
                    "No calibration or independent local validation",
                    "Research use only",
                ],
                stage="UNAVAILABLE",
                loaded=False,
                model_artifact_sha256=None,
                error="ARTIFACT_MISSING",
                calibration="UNVALIDATED",
                device="CPU",
                source=url(k),
                lifecycle=["REGISTERED"],
            )
            path = folder / s["file"]
            if not path.is_file():
                continue
            m["lifecycle"].append("DOWNLOADED")
            try:
                if path.is_symlink() or path.stat().st_size != s["size"]:
                    raise ValueError()
                with path.open("rb") as f:
                    buf = f.read(s["size"] + 1)
                if sha256(buf).hexdigest() != s["pin"]:
                    raise ValueError()
                m["model_artifact_sha256"] = s["pin"]
                m["lifecycle"].append("VERIFIED")
                net = self._load(k, buf, threads)
                del buf
                self.nets[k] = net
                m.update(stage="EXPERIMENTAL", loaded=True, error=None)
                m["lifecycle"].extend(["LOADED", "EXPERIMENTAL"])
            except Exception as exc:
                m.update(
                    stage="REJECTED",
                    error="DEPENDENCY_MISSING"
                    if isinstance(exc, ImportError)
                    else "ARTIFACT_INVALID"
                    if not m["model_artifact_sha256"]
                    else "LOAD_FAILED",
                )
                m["lifecycle"].append("REJECTED")
            self.load_ms[k] = ms(t)

    def _load(self, k: str, buf: bytes, threads: int) -> Any:
        if k == "audio":
            ort = import_module("onnxruntime")
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = threads
            opts.inter_op_num_threads = 1
            opts.enable_cpu_mem_arena = False
            opts.log_severity_level = 3
            net = ort.InferenceSession(buf, opts, providers=["CPUExecutionProvider"])
            # This pinned export has one dynamic float input and four logits.
            inputs, outputs = net.get_inputs(), net.get_outputs()
            check(
                len(inputs) == len(outputs) == 1
                and inputs[0].name == "input_values"
                and outputs[0].name == "logits"
                and inputs[0].type == outputs[0].type == "tensor(float)"
                and len(inputs[0].shape) == len(outputs[0].shape) == 2
                and outputs[0].shape[1] == 4
            )
            self._speech(net, np.zeros((1, 16000), np.float32))
            return net
        raw = np.frombuffer(buf, np.uint8)
        if k == "detector":
            net = cv2.FaceDetectorYN.create(
                "onnx",
                raw,
                np.empty(0, np.uint8),
                (320, 320),
                self.threshold,
                self.nms,
                500,
                cv2.dnn.DNN_BACKEND_OPENCV,
                cv2.dnn.DNN_TARGET_CPU,
            )
            net.detect(np.zeros((320, 320, 3), np.uint8))
            return net
        net = cv2.dnn.readNetFromONNX(raw)
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        net.setInput(np.zeros((1, 3, 112, 112), np.float32), "data")
        check(net.forward("label").shape == (1, 7))
        return net

    def _speech(self, net: Any, x: Any) -> Any:
        check(
            x.dtype == np.float32
            and x.ndim == 2
            and x.shape[0] == 1
            and 8000 <= x.shape[1] <= 64000
            and x.flags.c_contiguous
            and bool(np.isfinite(x).all())
        )
        logits = net.run(["logits"], {"input_values": x})[0]
        check(logits.shape == (1, 4) and bool(np.isfinite(logits).all()))
        return logits

    def detect(self, pixels: Any) -> Report:
        m = self.models["detector"]
        out: Report = dict(
            detector=dict(
                model_id=m["id"],
                version=m["version"],
                threshold=self.threshold,
                nms=self.nms,
            ),
            detector_sha256=m["model_artifact_sha256"],
            boxes=None,
            search_sizes=[],
            status="DETECTOR_UNAVAILABLE",
            reason=m["error"],
        )
        if not m["loaded"]:
            return out
        try:
            with self.lock:
                return self._detect(pixels, out)
        except Exception:
            return dict(
                out,
                status="DETECTOR_ERROR",
                reason="INVALID_INPUT_OR_DETECTOR_OUTPUT",
                boxes=None,
            )

    def _detect(self, rgb: Any, out: Report) -> Report:
        h, w, c = rgb.shape
        check(c == 3 and rgb.dtype == np.uint8 and h > 0 and w > 0)
        if min(h, w) < 24:
            return dict(
                out, status="LOW_RESOLUTION", boxes=[], reason="IMAGE_TOO_SMALL"
            )
        net = self.nets["detector"]
        coords = []
        scores = []
        points = []
        for limit in (320, 640):
            scale = min(2.0, limit / max(h, w))
            a, b = max(1, round(w * scale)), max(1, round(h * scale))
            if [a, b] in out["search_sizes"]:
                continue
            out["search_sizes"].append([a, b])
            frame = cv2.resize(
                rgb,
                (a, b),
                interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR,
            )
            net.setInputSize((a, b))
            ok, rows = net.detect(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
            check(bool(ok))
            if rows is None:
                continue
            for row in rows:
                check(
                    len(row) == 15
                    and bool(np.isfinite(row).all())
                    and 0 <= row[-1] <= 1
                )
                x, y, bw, bh = row[:4].astype(float)
                x0, y0 = max(0, int(x * w / a)), max(0, int(y * h / b))
                x1, y1 = (
                    min(w, round((x + bw) * w / a)),
                    min(h, round((y + bh) * h / b)),
                )
                if x1 <= x0 or y1 <= y0:
                    continue
                coords.append([x0, y0, x1 - x0, y1 - y0])
                scores.append(float(row[-1]))
                points.append((row[4:14].reshape(5, 2) * [w / a, h / b]).tolist())
        boxes: list[Report] = []
        for i in np.asarray(
            cv2.dnn.NMSBoxes(coords, scores, self.threshold, self.nms)
        ).reshape(-1):
            x, y, bw, bh = coords[i]
            crop = rgb[y : y + bh, x : x + bw]
            gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
            quality: Report = dict(
                brightness=float(gray.mean() / 255),
                contrast=float(gray.std() / 255),
                laplacian_variance=float(cv2.Laplacian(gray, cv2.CV_32F).var()),
                occlusion=None,
                visibility=None,
            )
            reason = (
                "FACE_TOO_SMALL"
                if min(bw, bh) < 48
                else "LOW_QUALITY_FACE"
                if quality["contrast"] < 0.03 or not 0.06 < quality["brightness"] < 0.96
                else "SUCCESS"
            )
            boxes.append(
                dict(
                    x=x,
                    y=y,
                    width=bw,
                    height=bh,
                    face_id=f"face_{len(boxes) + 1:03d}",
                    status=reason,
                    detection_score=scores[i],
                    landmarks_available=True,
                    landmarks=points[i],
                    center=[(x + bw / 2) / w, (y + bh / 2) / h],
                    area_fraction=bw * bh / (w * h),
                    quality=quality,
                )
            )
        status = (
            "NO_FACE_DETECTED"
            if not boxes
            else "MULTIPLE_FACES_DETECTED"
            if len(boxes) > 1
            else boxes[0]["status"]
        )
        return dict(
            out,
            status=status,
            boxes=boxes,
            reason="NO_PROPOSAL_ABOVE_THRESHOLD" if not boxes else None,
        )

    def predict(self, k: str, data: Any, info: Report, stamp: int = 0) -> Report:
        check(k in ("vision", "audio"))
        m = self.models[k]
        result: Report = dict(
            status="MODEL_UNAVAILABLE",
            reason=m["error"],
            model=dict(model_id=m["id"], model_version=m["version"], stage=m["stage"]),
            timestamp_us=stamp,
            prediction=None,
            scores={},
            uncertainty=dict(
                status="unavailable", calibration="UNVALIDATED", entropy=None
            ),
            model_inference_ms=None,
        )
        if not m["loaded"]:
            return result

        def abstain(reason: str) -> Report:
            result.update(status="INSUFFICIENT_EVIDENCE", reason=reason)
            result["uncertainty"]["status"] = "abstained"
            return result

        if k == "vision":
            if info["status"] in ("DETECTOR_UNAVAILABLE", "DETECTOR_ERROR"):
                return dict(
                    result,
                    status="MODEL_UNAVAILABLE"
                    if info["status"] == "DETECTOR_UNAVAILABLE"
                    else "PROCESSING_ERROR",
                    reason=info["status"],
                )
            if info["status"] != "SUCCESS":
                return abstain(info["status"])
            t = perf_counter()
            try:
                crop = align(data, info["boxes"][0]["landmarks"])
            except Exception:
                return abstain("ALIGNMENT_REJECTED")
            result["crop_sha256"] = sha256(crop).hexdigest()
            result["crop_ms"] = ms(t)
            t = perf_counter()
            x = np.ascontiguousarray(
                (crop.astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)[None]
            )
        else:
            check(
                data.ndim == 1
                and 0 < len(data) <= 64000
                and bool(np.isfinite(data).all())
            )
            result["end_us"] = stamp + len(data) * 1000000 // 16000
            if len(data) < 8000:
                return abstain("SHORT_AUDIO")
            q = info["processed_quality"]
            voice = info["acoustics"]
            if q["peak"] < 0.001:
                return abstain("SILENCE")
            if q["rms"] < 0.003:
                return abstain("LOW_ENERGY")
            if info["quality_metrics"]["clipping_ratio"] > 0.1:
                return abstain("CLIPPING")
            if voice["usable_voice_ms"] < 200:
                return abstain("INSUFFICIENT_VOICE_ACTIVITY")
            contrast = voice["level_contrast_db"]
            if contrast is not None and contrast < 3:
                return abstain("LOW_LEVEL_CONTRAST")
            result["spectral_gate"] = spectral_gate(data)
            if result["spectral_gate"]["reason"]:
                return abstain(result["spectral_gate"]["reason"])
            if info.get("live_window"):
                # Overlap must never give old speech another vote on a quiet hop.
                if voice["trailing_voice_ms"] < 200:
                    return abstain("SPEECH_INTERRUPTED")
                recent = spectral_gate(data[-16000:])
                if recent["reason"]:
                    return abstain(recent["reason"])
            t = perf_counter()
            x = np.ascontiguousarray(data.reshape(1, -1), dtype=np.float32)
        result["model_prepare_ms"] = ms(t)
        try:
            with self.lock:
                t = perf_counter()
                net = self.nets[k]
                if k == "vision":
                    net.setInput(x, "data")
                    logits = net.forward("label")
                else:
                    logits = self._speech(net, x)
                result["model_inference_ms"] = ms(t)
                check(
                    logits.shape == (1, len(m["labels"]))
                    and bool(np.isfinite(logits).all())
                )
                raw = logits[0].astype(float)
        except Exception:
            return dict(
                result, status="PROCESSING_ERROR", reason="INVALID_NETWORK_OUTPUT"
            )
        p = np.exp(raw - raw.max())
        p /= p.sum()
        result["raw_logits"] = dict(zip(m["labels"], raw.tolist(), strict=True))
        result["scores"] = dict(zip(m["labels"], p.tolist(), strict=True))
        result["uncertainty"]["entropy"] = float(
            -np.sum(p * np.log(np.maximum(p, 1e-30))) / np.log(len(p))
        )
        decision = score_decision(result["scores"], self.minimum, self.margin)
        if k == "audio":
            info["decision"] = decision
        if decision["reason"]:
            return abstain(decision["reason"])
        result["uncertainty"]["status"] = "experimental"
        return dict(
            result,
            status="SUCCESS",
            reason=None,
            prediction=dict(label_id=m["labels"][int(p.argmax())]),
        )


def combine(
    estimate: Report,
    media: Report,
    observations: dict[str, list[Report]],
    models: dict[str, Report],
) -> None:
    """Exact agreement over aligned, admitted labels. No calibrated joint score."""
    labels = {}
    refs = {}
    times: dict[str, tuple[int, int]] = {}
    channels = estimate["modalities"]
    for k, observed in observations.items():
        channel = channels[k]
        channel["evidence"] = observed
        valid = [r for r in observed if r["prediction"] is not None]
        names = [r["prediction"]["label_id"] for r in valid]
        if k == "video":
            temporal_start = perf_counter()
            channel["temporal"] = dict(
                sampled=len(observed),
                accepted=len(valid),
                changes=sum(a != b for a, b in zip(names, names[1:], strict=False)),
                counts={n: names.count(n) for n in sorted(set(names))},
            )
            channel["temporal"]["analysis_ms"] = ms(temporal_start)
        if channel["status"] == "PARTIALLY_COMPLETED":
            continue
        if not valid:
            channel.update(status=observed[0]["status"], reason=observed[0]["reason"])
            continue
        if k == "video" and (
            len(valid) < 2 or len(valid) != len(observed) or len(set(names)) != 1
        ):
            channel.update(
                status="INSUFFICIENT_EVIDENCE", reason="INCOMPLETE_OR_VARIABLE_SEQUENCE"
            )
            continue
        channel.update(status="SUCCESS", reason=None)
        labels[k] = dict(neu="neutral", ang="angry", sad="sad", hap="happy").get(
            names[0], names[0]
        )
        times[k] = (
            valid[0]["timestamp_us"],
            valid[-1]["end_us"] if "end_us" in valid[-1] else valid[-1]["timestamp_us"],
        )
        refs[k] = [r["timestamp_us"] for r in valid]
    for channel in channels.values():
        channel["reliability"] = dict(
            gate="ACCEPTED" if channel["status"] == "SUCCESS" else "EXCLUDED",
            reason=channel["reason"],
            validated_reliability=None,
        )
    t = perf_counter()
    aligned = bool(labels) and max(a for a, b in times.values()) <= min(
        b for a, b in times.values()
    )
    conflict = aligned and len(set(labels.values())) > 1
    used = list(labels) if aligned and not conflict else []
    combined = len(used) > 1
    sources = ["UNCALIBRATED_MODEL"]
    if conflict:
        sources.append("LABEL_DISAGREEMENT")
    if labels and not aligned:
        sources.append("TIMESTAMP_MISMATCH")
    requested = [k for k, v in channels.items() if v["status"] != "DISABLED"]
    if len(labels) < len(requested):
        sources.append("MISSING_OR_REJECTED_EVIDENCE")
    if used:
        status = "SUCCESS" if len(used) == len(requested) else "PARTIALLY_COMPLETED"
    elif all(channels[k]["status"] == "MODEL_UNAVAILABLE" for k in requested):
        status = "MODEL_UNAVAILABLE"
    elif any(channels[k]["status"] == "PROCESSING_ERROR" for k in requested):
        status = "PROCESSING_ERROR"
    else:
        status = "INSUFFICIENT_EVIDENCE"
    estimate["estimated_signals"]["category"] = labels[used[0]] if used else None
    estimate.update(
        status=status,
        uncertainty=dict(calibration="UNVALIDATED", sources=sources),
        conflict=dict(
            status="SIGNIFICANT_DISAGREEMENT"
            if conflict
            else "NO_CONFLICT_DETECTED"
            if combined
            else "INSUFFICIENT_INFORMATION",
            native_comparison=labels,
        ),
        fusion=dict(
            strategy="UNANIMOUS_LABELS" if len(labels) > 1 else None,
            used=used,
            scores=[],
        ),
        explanation=dict(
            requested=requested,
            available=list(media),
            processed=list(observations),
            model_available=[
                k
                for k in requested
                if models["audio" if k == "audio" else "vision"]["loaded"]
            ],
            detector_available=[
                k for k in requested if k != "audio" and models["detector"]["loaded"]
            ],
            abstained=[
                k for k in requested if channels[k]["status"] == "INSUFFICIENT_EVIDENCE"
            ],
            excluded={
                k: v["reason"]
                or ("LABEL_DISAGREEMENT" if conflict else "TIMESTAMP_MISMATCH")
                for k, v in channels.items()
                if k not in used
            },
            contributions={k: labels[k] for k in used},
            evidence_references=refs,
        ),
    )
    estimate["processing"]["fusion_ms"] = ms(t) if len(labels) > 1 else None
