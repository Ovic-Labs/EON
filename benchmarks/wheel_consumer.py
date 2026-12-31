"""External wheel check. Run from the project root with PYTHONPATH unset."""

import eon_ers
import numpy as np

assert "site-packages" in eon_ers.__file__
with eon_ers.ERS.load("examples/contracts/profile.json") as sdk:
    for channel in ("vision", "audio"):
        sdk.activate("ers-" + channel + "-synthetic", experimental=True)
        row = sdk.analyze_batch(channel, np.zeros((1, 256)), [1.0], [1])[0]
        assert row.modality == channel and row.timestamp_us == 1
assert sdk.state == "STOPPED"
print(eon_ers.__version__, "consumer OK")
