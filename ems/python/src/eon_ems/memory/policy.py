"""Deterministic eligibility, classification and engineering priority."""

import math
import re
from dataclasses import dataclass
from typing import Any

from ..contracts import Event
from ..storage.ports import Access, Prepared, require

Data = dict[str, Any]
FEATURES = ("coverage", "unclipped_fraction", "context")
CHANNELS = {
    "vision": "FACIAL_EXPRESSION",
    "audio": "ACOUSTIC",
    "video": "VIDEO_OBSERVATION",
}
QUALITY = {
    "vision": "brightness contrast blur_score exposure_ratio resolution_valid corrupted face_visible occlusion transparency decodable compression_artifacts",
    "audio": "peak rms clipping_ratio silence_ratio snr_db corrupted rate_valid channels_valid",
    "video": "irregular timestamps_valid decode_errors dropped mean_brightness mean_blur resolution_valid",
}


@dataclass(frozen=True)
class Policy:
    allow_uncertain: bool = False
    eligibility_version: str = "eligibility-1"
    scoring_version: str = "priority-1"
    weights: tuple[float, float, float] = (2.0, 1.0, 1.0)
    enabled: tuple[str, ...] = ("vision", "audio", "video")

    def __post_init__(self) -> None:
        require(
            type(self.allow_uncertain) is bool
            and type(self.weights) is tuple
            and len(self.weights) == 3
        )
        require(
            all(type(x) in (int, float) and 0 <= x <= 1000 for x in self.weights)
            and sum(self.weights) > 0
        )
        require(
            type(self.enabled) is tuple
            and 0 < len(self.enabled) <= 3
            and all(type(x) is str and x in CHANNELS for x in self.enabled)
            and len(set(self.enabled)) == len(self.enabled)
        )
        for version in (self.eligibility_version, self.scoring_version):
            require(
                type(version) is str and re.fullmatch("[A-Za-z0-9_.-]{1,48}", version)
            )


def quality_metrics(wire: Data) -> Data:
    media = wire.get("media", {})
    require(type(media) is dict, "INVALID_QUALITY")
    result: Data = {}
    for name in wire["requested"]:
        desc = media.get(name, {})
        require(type(desc) is dict, "INVALID_QUALITY")
        metrics = desc.get("quality_metrics")
        if metrics is None:
            continue
        require(type(metrics) is dict, "INVALID_QUALITY")
        selected = {}
        for k in QUALITY[name].split():
            if k in metrics:
                x = metrics[k]
                require(
                    x is None
                    or type(x) is bool
                    or (type(x) in (int, float) and -1e12 <= x <= 1e12),
                    "INVALID_QUALITY",
                )
                if (
                    k in ("exposure_ratio", "clipping_ratio", "silence_ratio")
                    and x is not None
                ):
                    require(type(x) in (int, float) and 0 <= x <= 1, "INVALID_QUALITY")
                selected[k] = x
        result[name] = selected
    return result


def classify(e: Event) -> str:
    used = e["contributors"]
    if not used:
        return "DIAGNOSTIC"
    return "MULTIMODAL" if len(used) > 1 else CHANNELS[used[0]]


def eligibility(a: Access, item: Prepared, policy: Policy) -> str:
    e = item.event
    if e["conflict"] == "SIGNIFICANT_DISAGREEMENT":
        return "INELIGIBLE_CONFLICT"
    if e["disposition"] not in ("OBSERVED", "UNCERTAIN"):
        return "INELIGIBLE_" + e["disposition"]
    if not e["contributors"] or e["status"] != "SUCCESS" or not e["reported_category"]:
        return "INELIGIBLE_INCOMPLETE"
    # Transient inspection allows partial metadata. Durable review requires
    # identifiable source models, input digests and an explicit calibration state.
    provenance = e["provenance"]
    for observation in e["observations"]:
        channel = observation["modality"]
        if channel not in e["contributors"]:
            continue
        model_key = "audio" if channel == "audio" else "vision"
        if not (
            observation["model_id"]
            and observation["model_version"]
            and observation["qualification"] == "EXPERIMENTAL"
            and observation["calibration"] == "UNVALIDATED"
            and provenance["input_sha256"].get(channel)
            and provenance["model_artifacts"].get(model_key)
            and provenance["config_sha256"]
        ):
            return "INELIGIBLE_INCOMPLETE"
    if not set(e["contributors"]).issubset(policy.enabled):
        return "INELIGIBLE_MODALITY_UNAVAILABLE"
    if e["disposition"] == "UNCERTAIN" and not (
        policy.allow_uncertain and a.review is True
    ):
        return "INELIGIBLE_UNCERTAIN"
    require(item.memory_id, "INVALID_CANDIDATE")
    return (
        "ELIGIBLE_WITH_UNCERTAINTY" if e["disposition"] == "UNCERTAIN" else "ELIGIBLE"
    )


def assess(features: Data, policy: Policy, at: str) -> Data:
    require(
        type(features) is dict and set(features) <= set(FEATURES), "INVALID_FEATURE"
    )
    for x in features.values():
        require(
            x is None or (type(x) in (int, float) and 0 <= x <= 1 and math.isfinite(x)),
            "INVALID_FEATURE",
        )
    weights = dict(zip(FEATURES, policy.weights, strict=True))
    available = {k: w for k, w in weights.items() if features.get(k) is not None and w}
    total = sum(available.values())
    terms = {k: w * features[k] / total for k, w in available.items()}
    score = (
        sum(terms.values()) if total and features.get("coverage") is not None else None
    )
    return dict(
        importance_score=None if score is None else round(score, 8),
        importance_score_version=policy.scoring_version,
        importance_explanation=dict(
            status="INSUFFICIENT_INPUTS" if score is None else "ASSESSED",
            range=[0, 1],
            weights=weights,
            features=features,
            contributions=terms,
            missing=[k for k in FEATURES if features.get(k) is None],
            assessed_at=at,
        ),
    )


def encode(e: Event, quality: Data, policy: Policy, t: str) -> Data:
    used = sorted(e["contributors"])
    requested = e["provenance"]["input_sha256"]
    require(
        used and set(used) <= set(requested) and e["reported_category"],
        "INVALID_CANDIDATE",
    )
    # The preview reports fractions of extremely exposed pixels and clipped
    # audio samples. No corresponding whole-video measurement is defined.
    fractions = []
    for channel, field in (("vision", "exposure_ratio"), ("audio", "clipping_ratio")):
        ratio = quality.get(channel, {}).get(field)
        if channel in used and ratio is not None:
            fractions.append(1 - ratio)
    features = {
        "coverage": len(used) / len(requested),
        "unclipped_fraction": sum(fractions) / len(fractions) if fractions else None,
        "context": 1 if e["context"]["application_tag"] else None,
    }
    return dict(
        memory_schema_version="1.0.0",
        memory_type="UNCERTAIN_OBSERVATION"
        if e["disposition"] == "UNCERTAIN"
        else "OBSERVATION",
        observation_type=classify(e),
        observation_category=e["reported_category"],
        source_modality=used,
        input_quality_metadata=quality,
        created_by_component="EMS",
        eligibility_policy_version=policy.eligibility_version,
        enabled_channels=list(policy.enabled),
        allow_uncertain=policy.allow_uncertain,
        **assess(features, policy, t),
    )
