import os
import re
from dataclasses import asdict, dataclass

from .errors import ConfigurationError

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LIMITS = {
    "thread_count": (1, 256),
    "memory_limit_mb": (64, 65536),
    "timeout_ms": (1, 600000),
    "max_input_bytes": (1, 67108864),
}
PROFILES: dict[str, dict[str, object]] = {
    "default": {},
    "development": {"log_level": "DEBUG"},
    "testing": {"log_level": "ERROR", "timeout_ms": 1000},
}


@dataclass(frozen=True, slots=True)
class ERSConfig:
    """Resolved immutable settings. Direct construction uses no environment."""

    device: str = "cpu"
    processing_mode: str = "sync"
    model_id: str = ""
    model_directory: str = ""
    log_level: str = "WARNING"
    thread_count: int = 1
    memory_limit_mb: int = 512
    timeout_ms: int = 30000
    max_input_bytes: int = 16777216
    retain_inputs: bool = False
    api_enabled: bool = False

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if key in LIMITS:
                lo, hi = LIMITS[key]
                valid = type(value) is int and lo <= value <= hi
            elif key in ("retain_inputs", "api_enabled"):
                valid = value is False
            elif type(value) is not str:
                valid = False
            elif key == "model_id":
                valid = re.fullmatch(r"[A-Za-z0-9_-]{0,64}", value) is not None
            elif key == "model_directory":
                valid = len(value) <= 240 and (
                    not value
                    or all(
                        re.fullmatch(r"[A-Za-z0-9_-]+", part)
                        for part in value.split("/")
                    )
                )
            else:
                valid = (
                    value
                    in {
                        "device": ("cpu",),
                        "processing_mode": ("sync",),
                        "log_level": LEVELS,
                    }[key]
                )
            if not valid:
                raise ConfigurationError(f"Check supported values for {key}")

    @classmethod
    def resolve(cls, **options: object) -> "ERSConfig":
        profile = os.getenv("ERS_PROFILE", "default")
        if profile not in PROFILES:
            raise ConfigurationError("Check ERS_PROFILE")
        values = PROFILES[profile].copy()
        for key in asdict(cls()):
            raw = os.getenv("ERS_" + key.upper())
            if raw is None or key in options:
                continue
            if key in LIMITS and re.fullmatch("[1-9][0-9]{0,8}", raw):
                values[key] = int(raw)
            elif key in ("retain_inputs", "api_enabled") and raw == "false":
                values[key] = False
            else:
                values[key] = raw
        if options.keys() - asdict(cls()).keys():
            raise ConfigurationError("Remove unknown option")
        values.update(options)
        return cls(**values)  # type: ignore[arg-type]
