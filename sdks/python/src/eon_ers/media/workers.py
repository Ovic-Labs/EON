"""Bounded, ordered admission. Work must check the supplied context."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Iterable, Iterator, TypeVar

from .common import Context, integer

T = TypeVar("T")
R = TypeVar("R")


def bounded(
    items: Iterable[T],
    operation: Callable[[T, Context], R],
    *,
    context: Context | None = None,
    capacity: int = 2,
) -> Iterator[R]:
    ctx = context or Context()
    integer(capacity, 1, 256)
    source = iter(items)
    pending: deque[Future[R]] = deque()

    def run(item: T) -> R:
        ctx.guard()
        result = operation(item, ctx)
        ctx.guard()
        return result

    with ThreadPoolExecutor(max_workers=min(ctx.config.thread_count, capacity)) as pool:
        done = False
        try:
            while True:
                while len(pending) < capacity and not done:
                    ctx.guard()
                    try:
                        item = next(source)
                    except StopIteration:
                        done = True
                    else:
                        pending.append(pool.submit(run, item))
                if not pending:
                    break
                while True:
                    ctx.guard()
                    try:
                        result = pending[0].result(timeout=0.01)
                    except TimeoutError:
                        if pending[0].done():
                            result = pending[0].result()
                        else:
                            continue
                    break
                pending.popleft()
                ctx.guard()
                yield result
        except BaseException:
            ctx.cancel.set()
            for future in pending:
                future.cancel()
            raise


@contextmanager
def scratch(root: Path) -> Iterator[Path]:
    """Explicit temporary workspace for trusted extensions only."""
    with TemporaryDirectory(dir=root, prefix="ers-") as folder:
        yield Path(folder)
