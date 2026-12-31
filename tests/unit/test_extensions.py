import pytest
from eon_ers import ERS, errors
from eon_ers.batch import Job
from eon_ers.extensions import apply
from eon_ers.multimodal import Sample


class Adapter:
    name = "local"
    version = "1.0.0"
    capability = "provide"

    def transform(self, payload):
        return Job(payload["request_id"], audio=Sample(bytes(8)))


def test_extensions():
    adapter = Adapter()
    assert isinstance(apply(adapter, {"request_id": "a"}), Job)
    adapter.capability = "export"
    with pytest.raises(errors.InternalError):
        apply(adapter, ERS().analyze_multimodal())
    adapter.version = "unknown"
    with pytest.raises(errors.UnsupportedOperationError):
        apply(adapter, {})
