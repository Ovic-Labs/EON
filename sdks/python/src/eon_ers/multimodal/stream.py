"""Single-owner ordered async stream with bounded admission."""

import asyncio
from copy import deepcopy
from dataclasses import replace
from time import perf_counter as monotonic
from typing import Any
from uuid import uuid4

from ..developer import Developer
from ..engine.decision import Result
from ..errors import ERSError, ResourceError, RuntimeError
from ..media.common import Context, check, identifier, integer
from .normalize import normalize
from .pipeline import Estimate, analyze
from .request import DEFAULT, Options, Request, Sample


class Session:
    def __init__(self, sdk: Developer, options: Options = DEFAULT) -> None:
        check(isinstance(options, Options))
        self.sdk = sdk
        self._correlation = uuid4().hex
        self._sequence = 0
        self.options = options
        self.queue: asyncio.Queue[
            tuple[str, Sample, Context, asyncio.Future[Estimate]] | None
        ] = asyncio.Queue(options.capacity)
        self.task: asyncio.Task[None] | None = None
        self.active: Context | None = None
        self.closed = False
        self._closing: asyncio.Task[None] | None = None
        self.rejected = 0
        self.latest: Estimate | None = None
        self.cache: dict[str, Sample] = {}
        self.last: dict[str, int] = {}

    async def __aenter__(self) -> "Session":
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.stop(cancel=exc_type is not None)

    async def start(self) -> None:
        if self.task or self.closed:
            raise RuntimeError("Stream already started or closed")
        self.sdk._ready()
        self.task = asyncio.create_task(self._run())

    def submit(self, k: str, s: Sample) -> asyncio.Future[Estimate]:
        if self.closed or not self.task:
            raise RuntimeError("Stream inactive")
        check(
            k in self.options.enabled
            and isinstance(s, Sample)
            and type(s.pre_cropped) is bool
        )
        identifier(s.source_id)
        stamp = integer(
            s.data.timestamp_us if isinstance(s.data, Result) else s.timestamp_us
        )
        check(stamp > self.last.get(k, -1), "Unordered stream timestamp")
        if self.queue.full():
            self.rejected += 1
            raise ResourceError("Stream queue full")
        ctx = Context(self.sdk._config)
        check(isinstance(s.data, (bytes, Result)))
        check(
            s.pcm is None or (k == "audio" and type(s.pcm) is tuple and len(s.pcm) == 3)
        )
        if isinstance(s.data, bytes):
            ctx.size(len(s.data))
            ctx.guard((self.queue.qsize() + 2) * ctx.config.max_input_bytes)
        else:
            normalize(s.data, k)
            s = deepcopy(s)
        if (
            k == "video"
            and stamp - self.last.get(k, -self.options.interval_ms * 1000)
            < self.options.interval_ms * 1000
        ):
            raise ResourceError("Below sampling interval")
        future = asyncio.get_running_loop().create_future()
        future.add_done_callback(lambda f: ctx.cancel.set() if f.cancelled() else None)
        self.queue.put_nowait((k, s, ctx, future))
        self.last[k] = stamp
        return future

    async def submit_audio(self, s: Sample) -> Estimate:
        return await self.submit("audio", s)

    async def submit_video(self, s: Sample) -> Estimate:
        return await self.submit("video", s)

    def _process(self, k: str, s: Sample, ctx: Context) -> Estimate:
        delay = (monotonic() - ctx.start) * 1000
        o = self.options
        started = monotonic()
        if k == "video" and not isinstance(s.data, Result):
            try:
                frame = Request(ctx, o).read(self.sdk, "vision", s)[0]
            except ERSError:
                self.cache.pop(k, None)
                raise
            s = replace(s, data=replace(frame, modality="video"))
        if k == "video":
            old = self.cache.get(k)
            rows = old.data if old and old.source_id == s.source_id else []
            s = replace(
                s,
                data=[
                    r
                    for r in rows
                    if r.timestamp_us >= s.data.timestamp_us - o.window_us
                ][1 - o.frames :]
                + [s.data]
                if o.frames > 1
                else [s.data],
            )
        result = analyze(self.sdk, {**self.cache, k: s}, o, ctx)
        result.processing.update(
            queue_ms=delay, event_ms=(monotonic() - started) * 1000
        )
        if result.status not in ("FAILED", "CANCELLED"):
            item = result.modalities[k]
            if item["evidence"]:
                data: Any = [Result(**deepcopy(r)) for r in item["evidence"]]
                self.cache[k] = replace(s, data=data if k == "video" else data[0])
            else:
                self.cache.pop(k, None)
        else:
            self.cache.pop(k, None)
        return result

    async def _run(self) -> None:
        while True:
            job = await self.queue.get()
            if job is None:
                return
            k, s, ctx, future = job
            self.active = ctx
            try:
                if future.cancelled():
                    continue
                ctx.guard()
                self.latest = await asyncio.to_thread(self._process, k, s, ctx)
                self.sdk._event(
                    "stream",
                    self._correlation,
                    self._sequence,
                    self.latest.status,
                    self.latest.processing["error"],
                )
                self._sequence += 1
                if not future.done():
                    future.set_result(self.latest)
            except Exception as exc:
                self.latest = None
                self.cache.pop(k, None)
                if not future.done():
                    future.set_exception(exc)
            finally:
                self.active = None
                del job, s, future

    async def get_latest_result(self) -> Estimate | None:
        return self.latest

    async def stop(self, *, cancel: bool = False) -> None:
        if not self.closed:
            self.closed = True
            if cancel:
                if self.active:
                    self.active.cancel.set()
                while not self.queue.empty():
                    job = self.queue.get_nowait()
                    if job:
                        job[3].cancel()
            self._closing = asyncio.create_task(self._drain())
        if self._closing:
            await asyncio.shield(self._closing)

    async def _drain(self) -> None:
        if self.task:
            await self.queue.put(None)
            await self.task
        self.cache.clear()
        self.last.clear()
        self.latest = None
