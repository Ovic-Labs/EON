"""Bounded EXIF orientation extraction. Ignore all other private tags."""

from .common import check


def orientation(data: bytes, fmt: str) -> int:
    offset = {"PNG": 8, "WEBP": 12, "JPEG": 2}.get(fmt, len(data))
    for _ in range(65536):
        if offset + 4 > len(data):
            break
        if fmt == "JPEG":
            if data[offset] != 255 or data[offset + 1] in (0xDA, 0xD9):
                break
            size = int.from_bytes(data[offset + 2 : offset + 4], "big")
            check(size >= 2)
            end = offset + 2 + size
            if (
                data[offset + 1] == 225
                and data[offset + 4 : offset + 10] == b"Exif\0\0"
            ):
                return _tag(data[offset + 10 : end])
            offset = end
        else:
            png = fmt == "PNG"
            k = offset + (0 if png else 4)
            size = int.from_bytes(data[k : k + 4], "big" if png else "little")
            end = offset + 8 + size
            if (png and data[offset + 4 : offset + 8] == b"eXIf") or (
                not png and data[offset : offset + 4] == b"EXIF"
            ):
                check(size <= 1048576)
                return _tag(data[offset + 8 : end].removeprefix(b"Exif\0\0"))
            offset = end + (4 if png else size % 2)
    return 1


def _tag(tiff: bytes) -> int:
    check(tiff[:4] in (b"II*\0", b"MM\0*"))
    little = tiff[:2] == b"II"

    def value(i: int, n: int = 2) -> int:
        check(i + n <= len(tiff))
        return int.from_bytes(tiff[i : i + n], "little" if little else "big")

    start = value(4, 4)
    count = value(start)
    check(count <= 4096 and start + 2 + 12 * count <= len(tiff))
    for i in range(start + 2, start + 2 + 12 * count, 12):
        if value(i) == 274:
            check(value(i + 2) == 3 and value(i + 4, 4) == 1)
            result = value(i + 8)
            check(1 <= result <= 8)
            return result
    return 1
