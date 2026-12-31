"""OVIC EON EMS public API."""

from .contracts import Config, Context, Event, Result
from .core import EMS, verify_source
from .ports import Grant
from .validation import EMSException, configuration, defaults, validate

__version__ = "0.1.0"
__all__ = [
    "EMS",
    "EMSException",
    "Grant",
    "Config",
    "Context",
    "Event",
    "Result",
    "configuration",
    "defaults",
    "validate",
    "verify_source",
]
