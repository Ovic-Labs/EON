import json
import os
import struct
import subprocess
from pathlib import Path

from eon_ers.media.audio import measure_pcm
from jsonschema import validate


def test_pcm_contract():
    args = [-32768, 0, 16384, 32767]
    raw = struct.pack("<4h", *args)
    descriptor = dict(
        schema_version="1.0.0",
        kind="pcm",
        source_id="test",
        timestamp_us=123,
        sample_rate=16000,
        channels=2,
        sample_format="s16le",
        byte_length=len(raw),
        duration_ms=1,
        buffer_id="test1",
    )
    validate(
        descriptor, json.loads(Path("schemas/input/audio.schema.json").read_text())
    )
    params = [
        descriptor[key]
        for key in ("sample_rate", "channels", "source_id", "timestamp_us")
    ]
    reference = measure_pcm(raw, *params)
    schema = json.loads(Path("schemas/processing/pcm.schema.json").read_text())
    validate(reference, schema)
    executable = (
        os.getenv("PROBE_DIR", "build/cpp")
        + "/pcm"
        + (".exe" if os.name == "nt" else "")
    )
    node = "import {measurePCM} from '@ovic-labs/eon-ers';console.log(JSON.stringify(measurePCM(new Int16Array([-32768,0,16384,32767]),...JSON.parse(process.argv[1]))))"
    for cmd in (
        [executable, *map(str, params)],
        ["node", "--input-type=module", "-e", node, json.dumps(params)],
    ):
        result = json.loads(subprocess.check_output(cmd, timeout=15))
        validate(result, schema)
        assert result == reference
