from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from time import perf_counter as monotonic

from ..engine.api import Inference
from ..errors import ERSError, ModelUnavailableError
from ..media.common import Context, Report, check
from .fusion import combine, conflict, interpret, uncertainty
from .reliability import assess
from .request import DEFAULT, KINDS, Options, Request, Sample


@dataclass(frozen=True)
class Estimate:
    status: str
    timestamp: str
    estimated_signals: Report
    modalities: Report
    uncertainty: Report
    conflict: Report
    fusion: Report
    explanation: Report
    processing: Report
    schema_version: str = "1.0"

    def decision(self) -> Report:
        return dict(
            schema_version=self.schema_version,
            status=self.status,
            category=self.estimated_signals["category"],
            scores=self.fusion["scores"],
            weights=[self.modalities[k]["weight"] for k in KINDS],
            probabilities_validated=False,
            strategy=self.fusion["strategy"],
            conflict=self.conflict["status"],
            distance=self.conflict["distance"],
        )

    def to_json(self) -> str:
        """Portable decision plus retained Phase 3 evidence. Use as_dict for full details."""
        from ..wire import dumps

        return dumps(
            "export",
            dict(
                schema_version="1.0.0",
                decision=self.decision(),
                evidence=[r for k in KINDS for r in self.modalities[k]["evidence"]],
            ),
        )

    def as_dict(self) -> Report:
        return asdict(self)


def analyze(
    sdk: Inference,
    inputs: dict[str, Sample],
    options: Options = DEFAULT,
    context: Context | None = None,
) -> Estimate:
    sdk._ready()
    check(isinstance(options, Options) and isinstance(inputs, dict))
    ctx = context or Context(sdk._config)
    r = Request(ctx, options)
    failure = None
    items: dict[str, Report] = {}
    start = monotonic()
    try:
        ctx.guard()
        r.collect(sdk, inputs)
        start = monotonic()
        for k, rows in r.rows.items():
            try:
                items[k] = assess(k, rows, options)
                items[k]["source_id"] = r.sources[k]
            except (
                ERSError,
                ValueError,
                TypeError,
                IndexError,
                KeyError,
                AttributeError,
                OverflowError,
            ):
                r.errors[k] = "ERS_001"
        ctx.guard()
    except ERSError as exc:
        failure = exc.code
        items.clear()
    for k in KINDS:
        if k not in items:
            reason = (
                "MODEL_UNAVAILABLE"
                if r.errors.get(k) == ModelUnavailableError.code
                else "INVALID"
                if k in r.errors
                else "DISABLED"
                if k not in options.enabled
                else "UNAVAILABLE"
            )
            items[k] = dict(
                status="INVALID" if reason == "INVALID" else "UNAVAILABLE",
                reason=reason,
                reliability=None,
                quality=None,
                scores=[],
                entropy=None,
                weight=0.0,
                evidence=[],
                used_us=[],
                temporal=None,
            )
    f = combine(items, options)
    c = conflict(items, f["used"], options.conflict)
    signals = interpret(items, f, c, options)
    u = uncertainty(items, c)
    if failure or not any(v["evidence"] for v in items.values()):
        status = "CANCELLED" if ctx.cancel.is_set() else "FAILED"
    elif r.partial or r.errors or len(f["used"]) < len(options.enabled):
        status = "PARTIALLY_COMPLETED"
    else:
        status = "COMPLETED"
    r.step(status)
    explain = dict(
        available=[k for k, v in items.items() if v["evidence"]],
        excluded={k: v["reason"] for k, v in items.items() if v["reason"]},
        contributions={k: v["weight"] for k, v in items.items()},
        evidence_references={
            k: v["used_us"] for k, v in items.items() if k in f["used"]
        },
    )
    now = monotonic()
    return Estimate(
        status,
        datetime.now(timezone.utc).isoformat(),
        signals,
        items,
        u,
        c,
        f,
        explain,
        dict(
            states=r.history,
            errors=r.errors,
            error=failure,
            partial_video=r.partial,
            latency_ms=(now - ctx.start) * 1000,
            fusion_ms=(now - start) * 1000,
            modality_ms=r.latency,
            config=options.fingerprint(ctx),
        ),
    )
