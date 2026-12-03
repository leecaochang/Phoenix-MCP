"""Read a picture's type and pixel size from its own header bytes.

Shared by Agent Chat attachments, AI Task pictures and generated images, so a renamed or truncated
file is refused before it reaches a provider or Home Assistant.
"""
from __future__ import annotations


# JPEG start-of-frame markers carry the dimensions; C4, C8 and CC share the
# range but are table and extension markers.
_JPEG_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def image_kind_and_size(data: bytes) -> tuple[str, int, int] | None:
    """The MIME type and pixel size an image's own header declares, or None.

    Read from the bytes rather than trusted from the request, so a renamed or
    truncated file is refused before it reaches a provider.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        return "image/png", int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return "image/gif", int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if not data.startswith(b"\xff\xd8\xff"):
        return None
    index = 2
    while index + 4 <= len(data):
        if data[index] != 0xFF:
            return None
        marker = data[index + 1]
        if marker == 0xFF:
            index += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD9:
            index += 2
            continue
        length = int.from_bytes(data[index + 2:index + 4], "big")
        if length < 2:
            return None
        if marker in _JPEG_SOF:
            if index + 9 > len(data):
                return None
            height = int.from_bytes(data[index + 5:index + 7], "big")
            width = int.from_bytes(data[index + 7:index + 9], "big")
            return "image/jpeg", width, height
        index += 2 + length
    return None
