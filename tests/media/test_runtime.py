from time import sleep

import pytest
from eon_ers import ERSConfig
from eon_ers.errors import InvalidInputError, ResourceError
from eon_ers.media import Context, File
from eon_ers.media.vision import process
from eon_ers.media.workers import bounded, scratch

from .fixtures import picture


@pytest.mark.parametrize(
    "path",
    [
        "../x.png",
        "c:/private.png",
        "NUL.png",
        "a:b.png",
        "//server/file.png",
        "bad\\a.jpg",
        "a.bin\x00.txt",
    ],
)
def test_reject_path(path, tmp_path, capsys):
    with pytest.raises(InvalidInputError) as err:
        process(File(tmp_path, path))
    assert path not in str(err.value)
    assert capsys.readouterr().err == ""


def test_scratch_cleanup(tmp_path):
    with pytest.raises(ValueError), scratch(tmp_path) as path:
        (path / "temp").write_bytes(b"abc")
        raise ValueError
    assert not list(tmp_path.iterdir())


def test_budget():
    with pytest.raises(ResourceError):
        process(picture(), context=Context(ERSConfig(max_input_bytes=10)))
    with pytest.raises(ResourceError):
        process(
            picture(size=(1500, 1500)), context=Context(ERSConfig(memory_limit_mb=64))
        )


def test_backpressure_and_cancel():
    yielded = []

    def numbers():
        for k in range(20):
            yielded.append(k)
            yield k

    ctx = Context(ERSConfig(thread_count=2))
    it = bounded(numbers(), lambda k, c: k * k, capacity=3, context=ctx)
    assert next(it) == 0 and len(yielded) == 3
    assert next(it) == 1 and len(yielded) == 4
    ctx.cancel.set()
    with pytest.raises(ResourceError):
        next(it)


def test_timeout():
    with pytest.raises(ResourceError):
        list(
            bounded(
                [0], lambda k, c: sleep(0.04), context=Context(ERSConfig(timeout_ms=5))
            )
        )
