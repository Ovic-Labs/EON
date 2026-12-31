"""Redacted installation and registry diagnostics."""

import os
import platform
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from .developer import Developer


def doctor(sdk: Developer) -> dict[str, Any]:
    health = sdk.health()
    dependencies: dict[str, str | None] = {}
    for k in ("av", "numpy", "scipy", "jsonschema", "soundfile", "psutil"):
        try:
            dependencies[k] = version(k)
        except PackageNotFoundError:
            dependencies[k] = None
    memory = None
    try:
        import psutil  # type: ignore[import-untyped]

        memory = int(psutil.virtual_memory().available)
    except (ImportError, OSError):
        pass
    issues = []
    if not health["prepared"]:
        issues.append("Install eon-ers-python[media] for inference")
    status = (
        "UNCONFIGURED"
        if not sdk._config.model_directory
        else "AVAILABLE"
        if sdk.catalog.available
        else "UNAVAILABLE"
    )
    models = sdk.catalog.list() if status == "AVAILABLE" else []
    if status == "UNCONFIGURED":
        issues.append("Configure a local model directory for inference")
    if status == "UNAVAILABLE":
        issues.append("Check local registry permissions and root")
    if any(not m["compatible"] for m in models):
        issues.append("Verify enrolled payloads, pins and media dependencies")
    if sdk._config.model_id and not any(
        m["model_id"] == sdk._config.model_id for m in models
    ):
        issues.append("Selected model not enrolled")
    return dict(
        health=health,
        python=platform.python_version(),
        system=platform.system(),
        architecture=platform.machine(),
        logical_cpus=os.cpu_count(),
        available_bytes=memory,
        dependencies=dependencies,
        registry=status,
        models=models,
        issues=issues,
    )
