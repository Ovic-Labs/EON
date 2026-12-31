"""Local developer operations, with lazy imports for optional media dependencies."""

from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .catalog import Catalog
from .engine.api import Inference
from .errors import InvalidInputError

if TYPE_CHECKING:
    from .multimodal import Options


@dataclass(frozen=True)
class Profile:
    runtime: dict[str, Any] = field(default_factory=dict)
    multimodal: dict[str, Any] = field(default_factory=dict)
    output: str = "json"
    batch_size: int = 8

    def options(self) -> "Options":
        from .multimodal import Options

        return Options(**self.multimodal)


def load_profile(path: Path) -> Profile:
    from .config import ERSConfig
    from .errors import ConfigurationError
    from .wire import read, validate

    try:
        doc = read(path)
        if "schema_version" not in doc:
            ERSConfig.resolve(**doc)
            return Profile(runtime=doc)
        validate("profile", doc)
        doc.pop("schema_version")
        opts = doc.get("multimodal", {})
        if "enabled" in opts:
            opts["enabled"] = tuple(opts["enabled"])
        profile = Profile(**doc)
        profile.options()
        ERSConfig.resolve(**profile.runtime)
        return profile
    except (InvalidInputError, TypeError, ValueError):
        raise ConfigurationError("Check SDK profile and version") from None


class Developer(Inference):
    """Lifecycle-bound model and developer operations."""

    _profile: Profile

    def _event(
        self, event: str, correlation: str, index: int, status: str, error: str | None
    ) -> None:
        import json
        import sys

        from .config import LEVELS

        level = (
            "ERROR"
            if status == "FAILED"
            else "WARNING"
            if error or status == "PARTIALLY_COMPLETED"
            else "INFO"
        )
        if LEVELS.index(level) >= LEVELS.index(self._config.log_level):
            try:
                print(
                    json.dumps(
                        dict(
                            event=event,
                            level=level,
                            correlation=correlation,
                            index=index,
                            status=status,
                            error=error,
                        )
                    ),
                    file=sys.stderr,
                )
            except (OSError, ValueError):
                pass

    def doctor(self) -> dict[str, Any]:
        from .diagnostics import doctor

        return doctor(self)

    def health(self) -> dict[str, Any]:
        """Report supported local facilities separately from loaded models."""
        from . import __version__

        available = all(
            find_spec(k) is not None
            for k in ("numpy", "scipy", "av", "soundfile", "jsonschema")
        )
        return dict(
            schema_version="1.0.0",
            sdk_version=__version__,
            state=str(self._state),
            backend="cpu",
            prepared=available,
            media=available,
            streaming=available,
            loaded=sorted(self._models),
            production_qualified=False,
        )

    @property
    def catalog(self) -> Catalog:
        return Catalog(self._config.model_directory)

    def activate(
        self,
        model_id: str | None = None,
        version: str | None = None,
        *,
        experimental: bool = False,
        catalog: Catalog | None = None,
    ) -> dict[str, Any]:
        """Verify an enrolled artifact and activate it with explicit opt-in."""
        from .errors import ModelUnavailableError

        self._ready()
        registry = catalog or self.catalog
        ref = registry.resolve(model_id or self._config.model_id, version)
        from .engine.registry import load_model

        if experimental is not True:
            raise ModelUnavailableError("Verify the model and opt in explicitly")
        net = load_model(registry.artifact(ref), ref.pin, experimental=True)
        if (net.model_id, net.version, net.modality) != (
            ref.model_id,
            ref.version,
            ref.modality,
        ):
            raise ModelUnavailableError("Incompatible model")
        self._models[net.modality] = net
        return net.metadata

    def unload_model(self, modality: str) -> None:
        """Release the runtime reference. Stop dependent sessions first."""
        self._ready()
        if modality not in ("vision", "audio"):
            raise InvalidInputError("Expected audio or vision")
        self._models.pop(modality, None)

    def loaded_models(self) -> list[dict[str, Any]]:
        self._ready()
        return [
            dict(
                schema_version="1.0.0",
                **n.metadata,
                modality=k,
                sha256=n.digest,
                side=n.side,
                scope=n.scope,
                compatible=True,
                available=True,
            )
            for k, n in sorted(self._models.items())
        ]

    @property
    def profile(self) -> Profile:
        return self._profile
