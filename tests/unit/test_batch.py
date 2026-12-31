from threading import Event

import pytest
from eon_ers import ERS, errors
from eon_ers.batch import Job, save
from eon_ers.multimodal import Sample


def test_batch(tmp_path):
    sdk = ERS.load("examples/contracts/profile.json")
    sdk.activate("ers-audio-synthetic", experimental=True)
    jobs = [
        Job("a", audio=Sample(b"bad")),
        Job("b", audio=Sample(bytes(16000), pcm=(16000, 1, "s16le"))),
    ]
    seen = []
    out = list(sdk.process_batch(jobs, progress=seen.append, batch_size=1))
    assert out == seen and out[0].error and out[1].result and not out[1].error
    assert len(list(sdk.process_batch(jobs, fail_fast=True))) == 1
    flag = Event()
    assert (
        len(list(sdk.process_batch(jobs, cancel=flag, progress=lambda r: flag.set())))
        == 1
    )
    path = tmp_path / "out.jsonl"
    assert save(path, out) == 2
    with pytest.raises(FileExistsError):
        save(path, out)
    with pytest.raises(errors.InvalidInputError):
        list(sdk.process_batch([], batch_size=257))


def test_async_cleanup():
    import asyncio

    async def run():
        with ERS() as sdk:
            async with sdk.create_stream_session() as session:
                assert session.task
            assert session.closed and session.task.done()

    asyncio.run(run())


def test_logs(capsys):
    sdk = ERS(log_level="INFO")
    list(sdk.process_batch([Job("sensitive_id", audio=Sample(b"private_audio"))]))
    logs = capsys.readouterr().err
    assert "correlation" in logs and "sensitive" not in logs and "private" not in logs
