"""Local ERS developer command line."""

import argparse
import json
import sys
from time import perf_counter
from typing import Any, Never, Sequence

from . import ERS, __version__
from .errors import ERSError, InvalidInputError, ModelUnavailableError


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise InvalidInputError("Invalid arguments. Use eon-ers --help")


def parser() -> Parser:
    p = Parser(prog="eon-ers", description="Local CPU SDK. Synthetic engineering only.")
    p.add_argument("--config", help="Local JSON profile")
    p.add_argument("--json", action="store_true", help="Compact JSON")
    p.add_argument(
        "--experimental", action="store_true", help="Allow verified TRAINED fixtures"
    )
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("version", "doctor", "benchmark", "readiness"):
        sub.add_parser(name)
    cfg = sub.add_parser("config")
    cfg.add_argument("action", choices=["validate"])
    cfg.add_argument("file")
    models = sub.add_parser("models").add_subparsers(dest="action", required=True)
    models.add_parser("list")
    inspect = models.add_parser("inspect")
    inspect.add_argument("model_id")
    inspect.add_argument("--version")
    a = sub.add_parser("analyze").add_subparsers(dest="action", required=True)
    for kind in ("image", "audio", "video", "multimodal"):
        arg = a.add_parser(kind)
        if kind == "multimodal":
            for k in ("image", "audio", "video"):
                arg.add_argument("--" + k)
        else:
            arg.add_argument("file")
        if kind != "audio":
            arg.add_argument("--pre-cropped", action="store_true")
    return p


def run(e: ERS, a: argparse.Namespace) -> tuple[Any, int]:
    if a.command == "version":
        return {"sdk_version": __version__}, 0
    if a.command == "config":
        return {"valid": True}, 0
    if a.command == "readiness":
        if not a.config:
            raise InvalidInputError("Provide a profile")
        from .operations import Runtime

        worker = Runtime(a.config)
        worker.start(experimental=a.experimental)
        try:
            return worker.health(), 0
        finally:
            worker.stop()
    if a.command == "doctor":
        info = e.doctor()
        if not a.json:
            # Keep the compact diagnostics wire contract stable.
            info["runtime_version"] = __version__
            info["configuration_valid"] = True
            channels = {m["modality"] for m in info["models"] if m["compatible"]}
            info["available_modalities"] = (
                [
                    k
                    for k in e.profile.options().enabled
                    if ("vision" if k == "video" else k) in channels
                ]
                if info["health"]["media"]
                else []
            )
            info["inference_ready"] = False
            if a.experimental and not info["issues"]:
                for model in info["models"]:
                    e.activate(model["model_id"], experimental=True)
                info["health"] = e.health()
                info["inference_ready"] = bool(info["available_modalities"])
        return info, 1 if info["issues"] else 0
    if a.command == "models":
        if a.action == "list":
            return e.catalog.list(), 0
        m = e.catalog.inspect(a.model_id, a.version)
        return m, 0 if m["compatible"] else 1
    if a.command == "benchmark":
        before = perf_counter()
        for _ in range(100):
            with ERS(log_level="ERROR"):
                pass
        return {
            "operation": "initialize_and_close",
            "iterations": 100,
            "mean_ms": (perf_counter() - before) * 10,
        }, 0
    if not a.experimental:
        raise ModelUnavailableError("Supply --experimental for synthetic fixtures only")
    from .multimodal import Sample

    files = (
        {k: getattr(a, k, None) for k in ("image", "audio", "video")}
        if a.action == "multimodal"
        else {a.action: a.file}
    )
    supplied = {k: v for k, v in files.items() if v is not None}
    if not supplied:
        raise InvalidInputError("Supply at least one input")
    for kind in sorted({"audio" if k == "audio" else "vision" for k in supplied}):
        selected = e.config.model_id or f"ers-{kind}-synthetic"
        try:
            e.activate(selected, experimental=True)
        except ModelUnavailableError:
            if a.action != "multimodal":
                raise
    if a.action == "image":
        return e.analyze_image(a.file, pre_cropped=a.pre_cropped).as_dict(), 0
    if a.action == "audio":
        return e.analyze_audio(a.file).as_dict(), 0
    opts = e.profile.options()
    if a.action == "video":
        data = e.analyze_video(
            a.file,
            opts.interval_ms,
            pre_cropped=a.pre_cropped,
            max_frames=min(4096, opts.decode_limit),
        )
        return dict(
            report=data["report"], results=[r.as_dict() for r in data["results"]]
        ), 0
    samples = {
        k: Sample(v, pre_cropped=a.pre_cropped and k != "audio")
        for k, v in supplied.items()
    }
    result = e.analyze_multimodal(
        image=samples.get("image"),
        audio=samples.get("audio"),
        video=samples.get("video"),
    )
    return result.as_dict(), 1 if result.status in ("FAILED", "CANCELLED") else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    compact = "--json" in args
    try:
        a = parser().parse_args([x for x in args if x != "--json"])
        a.json = compact
        with ERS.load(a.file if a.command == "config" else a.config) as e:
            value, code = run(e, a)
            pretty = not compact and (not a.config or e.profile.output == "pretty")
            print(
                json.dumps(
                    value, sort_keys=True, indent=2 if pretty else None, allow_nan=False
                )
            )
            return code
    except ERSError as exc:
        print(
            json.dumps(exc.as_dict()) if compact else f"{exc.code} {exc}",
            file=sys.stderr,
        )
        return 2
    except (ImportError, OSError, ValueError):
        print(
            json.dumps({"error": "Check installation, media extra and local files"}),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
