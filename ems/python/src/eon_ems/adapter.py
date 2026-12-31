"""Public preview-v1 response adapter. No dependency on ERS source or weights."""

from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from math import exp, isfinite, log
from typing import Any, cast
from uuid import uuid4

from .contracts import (
    Context,
    Disposition,
    Event,
    Modality,
    Observation,
    Provenance,
    Temporal,
)
from .validation import EMSException, ensure, instant, strict_json, utc, validate

KINDS: tuple[Modality, ...] = ("vision", "audio", "video")
STATUS: dict[str, Disposition] = {
    "MODEL_UNAVAILABLE": "MODEL_UNAVAILABLE",
    "DISABLED": "MODALITY_UNAVAILABLE",
    "UNAVAILABLE": "MODALITY_UNAVAILABLE",
    "MODALITY_UNAVAILABLE": "MODALITY_UNAVAILABLE",
    "ABSTAINED": "ABSTAINED",
    "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE",
    "INVALID_INPUT": "INVALID_INPUT",
    "INVALID_AUDIO": "INVALID_INPUT",
    "UNSUPPORTED_MEDIA": "INVALID_INPUT",
    "PROCESSING_ERROR": "PROCESSING_ERROR",
    "FAILED": "PROCESSING_ERROR",
    "PARTIALLY_COMPLETED": "UNCERTAIN",
    "SUCCESS": "OBSERVED",
    "UNKNOWN": "UNCERTAIN",
}


def object_map(x: Any) -> dict[str, Any]:
    ensure(type(x) is dict)
    return cast(dict[str, Any], x)


def observation(
    k: Modality, ch: dict[str, Any], row: dict[str, Any] | None
) -> Observation:
    r = row if row is not None else ch
    status = r["status"]
    state = STATUS[status]
    reason = r.get("reason")
    model = {} if r.get("model") is None else object_map(r["model"])
    if r.get("end_us") is not None:
        ensure(
            k == "audio"
            and type(r.get("timestamp_us")) is int
            and type(r["end_us"]) is int
            and r["end_us"] > r["timestamp_us"]
        )
    if row is not None:
        ensure(
            set(row)
            <= {
                "model",
                "reason",
                "status",
                "uncertainty",
                "prediction",
                "scores",
                "timestamp_us",
                "end_us",
                "frame_index",
                "model_inference_ms",
                "crop_sha256",
                "crop_ms",
                "model_prepare_ms",
                "raw_logits",
                "spectral_gate",
            }
        )
        ensure(status != "DISABLED")
    uncertainty = (
        object_map(r["uncertainty"]) if r.get("uncertainty") is not None else {}
    )
    pred = r.get("prediction")
    category = object_map(pred)["label_id"] if pred is not None else None
    scores = object_map(r.get("scores", {}))
    logits = object_map(r.get("raw_logits", {}))
    if scores:
        ensure(
            len(scores) <= 32
            and all(type(x) in (float, int) and 0 <= x <= 1 for x in scores.values())
        )
        ensure(abs(sum(scores.values()) - 1) < 1e-6)
    if logits:
        ensure(set(logits) == set(scores))
        ensure(all(type(x) in (float, int) and isfinite(x) for x in logits.values()))
        peak = max(logits.values())
        weights = {key: exp(value - peak) for key, value in logits.items()}
        total = sum(weights.values())
        ensure(all(abs(scores[key] - w / total) < 1e-6 for key, w in weights.items()))
    if scores:
        # Preview v1 ships no qualified profile. Never accept a claimed upgrade.
        ensure(model.get("stage") in (None, "EXPERIMENTAL"))
        ensure(uncertainty.get("calibration") in (None, "UNVALIDATED"))
        if model.get("model_id") == "onnx-community/wav2vec2-base-superb-er-ONNX":
            ensure(k == "audio" and set(scores) == {"ang", "neu", "sad", "hap"})
        elif model.get("model_id") == "facial_expression_recognition_mobilefacenet":
            ensure(
                k in ("vision", "video")
                and set(scores)
                == {
                    "angry",
                    "disgust",
                    "fearful",
                    "happy",
                    "neutral",
                    "sad",
                    "surprised",
                }
            )
        entropy = uncertainty.get("entropy")
        if entropy is not None:
            ensure(type(entropy) in (float, int) and len(scores) > 1)
            expected = -sum(x * log(max(x, 1e-30)) for x in scores.values()) / log(
                len(scores)
            )
            ensure(abs(entropy - expected) < 1e-6)
    ensure((status == "SUCCESS") == (category is not None))
    if category is not None:
        ensure(
            row is not None
            and category in scores
            and all(
                scores[category] > value
                for name, value in scores.items()
                if name != category
            )
        )
        if not all(
            model.get(field) for field in ("model_id", "model_version", "stage")
        ) or not uncertainty.get("calibration"):
            state = "UNCERTAIN"
    elif reason in ("LOW_SCORE", "AMBIGUOUS", "UNKNOWN"):
        state = "ABSTAINED"
    return Observation(
        schema_version="1.0.0",
        modality=k,
        status=status,
        reason=reason,
        channel_status=ch["status"],
        channel_reason=ch.get("reason"),
        disposition=state,
        abstained=state in ("ABSTAINED", "INSUFFICIENT_EVIDENCE"),
        model_id=model.get("model_id"),
        model_version=model.get("model_version"),
        qualification=model.get("stage"),
        category=category,
        scores=scores,
        raw_logits=logits,
        calibration=uncertainty.get("calibration"),
        uncertainty=uncertainty.get("status"),
        entropy=uncertainty.get("entropy"),
        offset_us=r.get("timestamp_us"),
        end_us=r.get("end_us"),
        frame_index=r.get("frame_index"),
    )


class PreviewAdapter:
    def __init__(self, clock: Callable[[], datetime]):
        self.clock = clock

    def adapt(
        self,
        payload: bytes,
        context: Context,
        received: datetime,
        version: str | None = None,
        session_start: datetime | None = None,
        session_end: datetime | None = None,
    ) -> Event:
        try:
            d = strict_json(payload)
            if "schema_version" not in d and set(d) == {"id", "error", "status"}:
                # Error envelopes have no timestamp or model evidence. Report the failure only.
                ensure(type(d["error"]) is str)
                if d["status"] in (
                    "INVALID_AUDIO",
                    "INVALID_INPUT",
                    "UNSUPPORTED_MEDIA",
                ):
                    raise EMSException("EMS_INVALID_EVENT")
                if d["status"] == "MODEL_UNAVAILABLE":
                    raise EMSException("EMS_MODEL_UNAVAILABLE")
                if d["status"] in ("TIMEOUT", "PROCESSING_ERROR", "CANCELLED"):
                    raise EMSException("EMS_PROCESSING_ERROR")
            ensure("schema_version" in d)
            ensure(d["schema_version"] == "1", "EMS_SCHEMA_VERSION_UNSUPPORTED")
            ensure(
                set(d)
                <= {
                    "schema_version",
                    "id",
                    "estimate",
                    "requested",
                    "errors",
                    "timing",
                    "media",
                    "mode",
                    "config_sha256",
                    "started_at",
                    "input_sha256",
                    "model_artifact_sha256",
                    "execution",
                    "backend_ms",
                    "transport",
                }
            )
            ensure(d["mode"] in ("EXPERIMENTAL_CUES", "SIGNAL_ANALYSIS"))
            e = object_map(d["estimate"])
            channels = object_map(e["modalities"])
            ensure(set(channels) == set(KINDS))
            requested = d["requested"]
            ensure(
                type(requested) is list
                and 1 <= len(requested) <= 3
                and len(set(requested)) == len(requested)
                and set(requested) <= set(KINDS)
            )
            ensure(set(d.get("input_sha256", {})) <= set(requested))
            ensure(
                set(d.get("model_artifact_sha256", {}))
                <= {"detector", "audio", "vision"}
            )
            summary = object_map(e["estimated_signals"])
            ensure(summary["probabilities_validated"] is False)
            used = e["fusion"]["used"]
            ensure(
                type(used) is list
                and len(set(used)) == len(used)
                and set(used) <= set(requested)
            )
            category = summary["category"]
            ensure(bool(used) == (category is not None))
            if "execution" in d:
                ensure(
                    d["execution"]
                    == (
                        "MULTIMODAL"
                        if len(used) > 1
                        else "SINGLE_CHANNEL"
                        if used
                        else "NO_FUSION"
                    )
                )
            ensure(set(object_map(d.get("errors", {}))) <= set(requested) - set(used))
            obs: list[Observation] = []
            for k in KINDS:
                ch = object_map(channels[k])
                ensure(
                    ch["status"] in STATUS
                    and (k in requested) == (ch["status"] != "DISABLED")
                )
                rows = ch["evidence"]
                ensure(type(rows) is list and len(rows) <= (300 if k == "video" else 1))
                if not rows:
                    ensure(ch["status"] != "SUCCESS")
                    obs.append(observation(k, ch, None))
                else:
                    ensure(k in requested)
                    part = [observation(k, ch, object_map(r)) for r in rows]
                    if ch["status"] == "SUCCESS":
                        ensure(all(o["category"] for o in part))
                    if k == "video":
                        stamps = [o["offset_us"] for o in part]
                        ensure(
                            all(
                                a is not None and b is not None and a < b
                                for a, b in zip(stamps, stamps[1:], strict=False)
                            )
                        )
                    obs.extend(part)
                if k in used:
                    ensure(ch["status"] == "SUCCESS")
                    # Check the reported vote against preview-v1's published label map.
                    if k == "video":
                        ensure(len(rows) >= 2)
                    for item in rows:
                        label = item["prediction"]["label_id"]
                        if k == "audio":
                            label = {
                                "neu": "neutral",
                                "hap": "happy",
                                "ang": "angry",
                                "sad": "sad",
                            }.get(label, label)
                        ensure(label == category)
            status = e["status"]
            disposition = STATUS[status]
            if used:
                ensure(
                    status in ("SUCCESS", "PARTIALLY_COMPLETED")
                    and d["mode"] == "EXPERIMENTAL_CUES"
                )
            if status == "SUCCESS":
                ensure(set(used) == set(requested))
            if d["mode"] == "SIGNAL_ANALYSIS":
                ensure(not any(o["scores"] or o["category"] for o in obs))
            u = object_map(e.get("uncertainty", {}))
            conflict = object_map(e.get("conflict", {})).get("status")
            if conflict == "SIGNIFICANT_DISAGREEMENT":
                ensure(not used)
            if status in ("SUCCESS", "PARTIALLY_COMPLETED"):
                # Preview v1 has no trusted calibrated profile. Never promote a self-declared score.
                disposition = "UNCERTAIN" if used else "INSUFFICIENT_EVIDENCE"
            if status == "INSUFFICIENT_EVIDENCE" and any(
                o["disposition"] == "ABSTAINED" for o in obs
            ):
                disposition = "ABSTAINED"
            p = Provenance(
                schema_version="1.0.0",
                source_engine="ERS",
                source_version=version,
                source_schema="1",
                source_event_id=d["id"],
                source_mode=d["mode"],
                source_sha256=sha256(payload).hexdigest(),
                config_sha256=d.get("config_sha256"),
                input_sha256=d.get("input_sha256", {}),
                model_artifacts=d.get("model_artifact_sha256", {}),
            )
            t = Temporal(
                schema_version="1.0.0",
                occurred_at=utc(instant(e["timestamp"])),
                ingested_at=utc(received),
                processed_at=utc(self.clock()),
                session_start=utc(session_start) if session_start else None,
                session_end=utc(session_end) if session_end else None,
            )
            event = Event(
                schema_version="1.0.0",
                event_id=uuid4().hex,
                correlation_id=d["id"],
                provenance=p,
                context=context,
                temporal=t,
                observations=obs,
                status=status,
                disposition=disposition,
                reported_category=category,
                uncertainty_sources=u.get("sources", []),
                calibration=u.get("calibration"),
                conflict=conflict,
                contributors=used,
            )
            validate("Event", event)
            return event
        except EMSException as exc:
            if exc.code in (
                "EMS_SCHEMA_VERSION_UNSUPPORTED",
                "EMS_INVALID_EVENT",
                "EMS_PROCESSING_ERROR",
                "EMS_MODEL_UNAVAILABLE",
            ):
                raise
        except (
            ValueError,
            KeyError,
            TypeError,
            OverflowError,
            RecursionError,
            AttributeError,
        ):
            pass
        raise EMSException("EMS_ERS_SCHEMA_MISMATCH")
