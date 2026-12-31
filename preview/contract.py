"""Fail closed on an inconsistent signal or model envelope before serialization."""

import math
import re


class Problem(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code
        super().__init__(code)


def require(ok):
    if not ok:
        raise RuntimeError("Invalid measurement response")


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def validate_measurements(d):
    requested = set(d["requested"])
    media = d["media"]
    estimate = d["estimate"]
    channels = estimate["modalities"]
    require(set(channels) == {"audio", "vision", "video"})
    require(
        media and set(media) | set(d["errors"]) == requested == set(d["input_sha256"])
    )
    if d["mode"] == "EXPERIMENTAL_CUES":
        require(
            digest(estimate["processing"]["preprocessing_sha256"])
            and digest(d["config_sha256"])
        )
        require(
            set(media) == set(d["timing"])
            and all(map(digest, d["input_sha256"].values()))
        )
        for k, info in media.items():
            require(
                digest(info["processed_sha256"])
                and info["original_media"]
                and info["processed_media"]
            )
            require(
                all(
                    math.isfinite(v) and v >= 0
                    for v in d["timing"][k].values()
                    if v is not None
                )
            )
            if k == "video":
                require(
                    0
                    < len(info["frames"])
                    == info["selected"]
                    <= info["decoded"]
                    <= 1800
                )
        require(not estimate["estimated_signals"]["probabilities_validated"])
        used = estimate["fusion"]["used"]
        require(
            set(used) <= set(media)
            and bool(used) == bool(estimate["estimated_signals"]["category"])
        )
        require(all(digest(v) for v in d["model_artifact_sha256"].values()))
        for k, m in channels.items():
            require((k in requested) == (m["status"] != "DISABLED"))
            if k in used:
                require(m["status"] == "SUCCESS" and m["evidence"])
            for row in m["evidence"]:
                values = row["scores"]
                if values:
                    require(
                        set(values) == set(row["raw_logits"])
                        and all(map(math.isfinite, row["raw_logits"].values()))
                    )
                    require(
                        ("vision" if k == "video" else k) in d["model_artifact_sha256"]
                    )
                    require(
                        row["model_inference_ms"] is not None
                        and math.isfinite(row["model_inference_ms"])
                    )
                    if k != "audio":
                        require(
                            digest(row["crop_sha256"])
                            and "detector" in d["model_artifact_sha256"]
                        )
                    require(
                        all(math.isfinite(v) and 0 <= v <= 1 for v in values.values())
                        and abs(sum(values.values()) - 1) < 1e-6
                    )
                if row["prediction"]:
                    require(
                        row["prediction"]["label_id"] in values
                        and row["model_inference_ms"] is not None
                        and row["model"]["stage"] == "EXPERIMENTAL"
                    )
        return
    require(d["mode"] == "SIGNAL_ANALYSIS" and d["execution"] == "NO_FUSION")
    require(estimate["fusion"] == {"strategy": None, "used": [], "scores": []})
    require(
        estimate["estimated_signals"]
        == dict(category=None, scores={}, probabilities_validated=False)
    )
    require(
        estimate["status"]
        == ("PARTIALLY_COMPLETED" if d["errors"] else "MODEL_UNAVAILABLE")
    )
    require(not d["model_artifact_sha256"] and digest(d["config_sha256"]))
    require(
        set(media) == set(d["timing"]) and all(map(digest, d["input_sha256"].values()))
    )
    for key, channel in channels.items():
        require(
            channel["status"] == channel["reason"]
            and channel["status"]
            in {
                "DISABLED",
                "MODEL_UNAVAILABLE",
                "INVALID_INPUT",
                "UNSUPPORTED_MEDIA",
                "PARTIALLY_COMPLETED",
            }
        )
        require((key not in requested) == (channel["status"] == "DISABLED"))
        require(not channel["evidence"] and channel["weight"] is None)
        if key not in media:
            continue
        m = media[key]
        require(
            digest(m["processed_sha256"])
            and m["original_media"]
            and m["processed_media"]
            and m["quality_metrics"]
            and m["preprocessing_operations"]
        )
        if key == "video":
            require(0 < len(m["frames"]) == m["selected"] <= m["decoded"] <= 1800)
        timing = d["timing"][key]
        require(timing["model_inference_ms"] is None)
        require(
            all(math.isfinite(v) and v >= 0 for v in timing.values() if v is not None)
        )
