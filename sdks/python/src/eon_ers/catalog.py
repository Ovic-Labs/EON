"""Read-only local registry with independent, explicit trust roots."""

import hashlib
import re
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .errors import InvalidInputError, ModelUnavailableError
from .wire import parse


class Stage(StrEnum):
    EXPERIMENTAL = "EXPERIMENTAL"
    TRAINED = "TRAINED"
    VALIDATED = "VALIDATED"
    RELEASE_CANDIDATE = "RELEASE_CANDIDATE"
    PRODUCTION_QUALIFIED = "PRODUCTION_QUALIFIED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class ModelRef:
    model_id: str
    version: str
    modality: str
    pin: str
    manifest_pin: str | None = None

    def __post_init__(self) -> None:
        if not (
            (
                self.manifest_pin is None
                or re.fullmatch("[a-f0-9]{64}", self.manifest_pin)
            )
            and self.modality in ("audio", "vision")
            and re.fullmatch("[A-Za-z0-9_-]{1,64}", self.model_id)
            and re.fullmatch(r"\d{1,8}\.\d{1,8}\.\d{1,8}", self.version)
            and re.fullmatch("[a-f0-9]{64}", self.pin)
        ):
            raise InvalidInputError("Check model reference")


FIXTURES = (
    ModelRef(
        "ers-vision-synthetic",
        "0.1.0",
        "vision",
        "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc0617f7aa0ced1982e",
        "bdf7b09c8a6c62c4064a4f44b96f513d2e4d1abfabb21acc54e24902e851aefb",
    ),
    ModelRef(
        "ers-audio-synthetic",
        "0.1.0",
        "audio",
        "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54757b82357d86dbdf4",
        "20c3e8cf86afd86529de589775dcd201fec00bf53cc32f1f9e4989ea7f04585c",
    ),
)


class Catalog:
    """List enrolled entries only. Never trust a pin supplied by a manifest."""

    def __init__(self, directory: str, refs: tuple[ModelRef, ...] = FIXTURES) -> None:
        from .config import ERSConfig

        ERSConfig(model_directory=directory)
        if len(refs) > 128 or len({(r.model_id, r.version) for r in refs}) != len(refs):
            raise InvalidInputError("Check catalog size and versions")
        self.directory = directory
        self.refs = refs

    @property
    def available(self) -> bool:
        try:
            if not self.directory:
                return False
            p = Path.cwd()
            for part in self.directory.split("/"):
                p = p / part
                if (
                    not p.is_dir()
                    or getattr(p.lstat(), "st_file_attributes", 0) & 1024
                    or p.is_symlink()
                ):
                    return False
            return True
        except OSError:
            return False

    def resolve(self, model_id: str, version: str | None = None) -> ModelRef:
        found = [
            r
            for r in self.refs
            if r.model_id == model_id and (version is None or version == r.version)
        ]
        if len(found) != 1:
            raise ModelUnavailableError("Select an enrolled ID and version")
        return found[0]

    def artifact(self, r: ModelRef) -> Path:
        if not self.available or r not in self.refs:
            raise ModelUnavailableError("Check registry and enrollment")
        folder = Path(self.directory) / r.model_id / r.version
        path = folder / "weights.eon"
        try:
            for part in (folder.parent, folder, path, folder / "manifest.json"):
                if (
                    part.is_symlink()
                    or getattr(part.lstat(), "st_file_attributes", 0) & 1024
                ):
                    raise ValueError
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError
            manifest = folder / "manifest.json"
            if not manifest.is_file():
                raise ValueError
            with manifest.open("rb") as handle:
                body = handle.read(65537)
            if len(body) > 65536 or (
                r.manifest_pin and hashlib.sha256(body).hexdigest() != r.manifest_pin
            ):
                raise ValueError
            m = parse(body)
            if any(
                m.get(k) != v
                for k, v in dict(
                    model_id=r.model_id,
                    model_version=r.version,
                    modality=r.modality,
                    format="EON3",
                    stage="TRAINED",
                    sha256=r.pin,
                    architecture="dense32-16-relu-v1",
                ).items()
            ):
                raise ValueError
            with path.open("rb") as f:
                raw = f.read(2000001)
            if len(raw) > 2000000 or hashlib.sha256(raw).hexdigest() != r.pin:
                raise ValueError
            return path
        except (OSError, ValueError, InvalidInputError):
            raise ModelUnavailableError(
                "Missing, incompatible or damaged model"
            ) from None

    def inspect(self, model_id: str, version: str | None = None) -> dict[str, Any]:
        r = self.resolve(model_id, version)
        out: dict[str, Any] = dict(
            schema_version="1.0.0",
            model_id=r.model_id,
            model_version=r.version,
            modality=r.modality,
            sha256=None,
            scope=None,
            side=None,
            available=False,
            compatible=False,
            stage=Stage.UNAVAILABLE.value,
        )
        try:
            path = self.artifact(r)
            out.update(sha256=r.pin, available=True)
            from .engine.registry import load_model

            net = load_model(path, r.pin, experimental=True)
            if (net.model_id, net.version, net.modality) == (
                r.model_id,
                r.version,
                r.modality,
            ):
                out.update(
                    scope=net.scope,
                    side=net.side,
                    compatible=True,
                    stage=Stage.TRAINED.value,
                )
        except (ModelUnavailableError, ImportError):
            pass
        return out

    def list(self) -> list[dict[str, Any]]:
        return [self.inspect(r.model_id, r.version) for r in self.refs]
