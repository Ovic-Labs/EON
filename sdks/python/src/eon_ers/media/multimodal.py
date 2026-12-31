"""Associate observed frame times to sample indices, never infer missing media."""

from typing import Iterable

from .. import SCHEMA_VERSION
from .common import MAX_TIME, Report, check, identifier, integer


def align(
    session_id: str,
    *,
    clock_id: str,
    audio: Report | None = None,
    video: Report | None = None,
    frame_times: Iterable[int | None] = (),
    audio_clock: str | None = None,
    video_clock: str | None = None,
    audio_offset_us: int = 0,
    video_offset_us: int = 0,
    tolerance_us: int = 20000,
) -> Report:
    identifier(session_id)
    identifier(clock_id)
    integer(tolerance_us, 0, 1000000)
    check(audio is not None or video is not None)
    sources = []
    missing = []
    errors = []
    first: int | None
    last: int | None
    start = count = rate = 0
    for kind, item, domain, offset in (
        ("audio", audio, audio_clock, audio_offset_us),
        ("video", video, video_clock, video_offset_us),
    ):
        if item is None:
            missing.append(kind)
            continue
        check(domain == clock_id, "Supply timestamps in one declared clock domain")
        integer(offset, -60000000, 60000000)
        check(
            item.get("schema_version") == SCHEMA_VERSION
            and item.get("status") in ("processed", "partial", "interrupted")
        )
        if item["status"] != "processed":
            errors.append(kind + "_" + item["status"])
        if kind == "audio":
            first = integer(item.get("timestamp_us"))
            start = integer(first + offset)
            rate = integer(item.get("sample_rate"), 8000, 192000)
            count = integer(item.get("sample_count"), 1, rate * 600)
            last = integer(first + count * 1000000 // rate)
        else:
            first, last = item.get("first_us"), item.get("last_us")
            if first is not None:
                integer(first)
            if last is not None:
                integer(last, first or 0)
        check(
            isinstance(item.get("quality"), dict)
            and isinstance(item.get("history"), list)
        )
        sources.append(
            dict(
                modality=kind,
                source_id=identifier(item.get("source_id")),
                status=item["status"],
                start_us=first,
                end_us=last,
                history=item["history"],
                quality=item["quality"],
                offset_us=offset,
            )
        )
    rows: list[Report] = []
    previous = -1
    matched = 0
    maximum = None
    for stamp in frame_times:
        check(video is not None and len(rows) < 36000)
        normalized = index = error = None
        if stamp is None:
            if "missing_timestamp" not in errors:
                errors.append("missing_timestamp")
        else:
            integer(stamp, previous + 1)
            previous = stamp
            normalized = integer(stamp + video_offset_us, 0, MAX_TIME)
            if audio is not None:
                nearest = min(
                    count - 1, max(0, ((normalized - start) * rate + 500000) // 1000000)
                )
                error = abs(
                    normalized - start - (nearest * 1000000 + rate // 2) // rate
                )
                maximum = max(maximum or 0, error)
                if error <= tolerance_us:
                    index = nearest
                    matched += 1
                elif "outside_tolerance" not in errors:
                    errors.append("outside_tolerance")
        rows.append(
            dict(
                frame_us=stamp,
                normalized_us=normalized,
                sample_index=index,
                error_us=error,
            )
        )
    if video is not None and not rows:
        errors.append("no_frames")
    status = "partial" if errors or missing else "processed"
    if audio is not None and video is not None and not matched:
        status = "unsynchronized"
    return dict(
        schema_version=SCHEMA_VERSION,
        session_id=session_id,
        clock_id=clock_id,
        status=status,
        tolerance_us=tolerance_us,
        sources=sources,
        missing=missing,
        errors=errors,
        associations=rows,
        quality=dict(
            coverage=matched / len(rows) if audio is not None and rows else None,
            max_error_us=maximum,
        ),
    )
