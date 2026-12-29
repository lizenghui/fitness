"""Synthetic fixtures for the browser flow; never use the real project as a test."""
import json
from pathlib import Path
import struct
import zlib
from annual_report.tests.test_reports import fixture


def png(width, height, colors):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    rows = []
    for y in range(height):
        color = colors[0] if y < height // 2 else colors[1]
        rows.append(b"\0" + bytes(color) * width)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")


if __name__ == "__main__":
    target = Path("/private/tmp/fitness-browser-fixtures")
    target.mkdir(exist_ok=True)
    (target / "training.json").write_text(json.dumps(fixture(),ensure_ascii=False),encoding="utf-8")
    (target / "before.png").write_bytes(png(600,800,[(65,85,72),(145,170,140)]))
    (target / "after.png").write_bytes(png(600,800,[(125,165,65),(195,230,100)]))
    print(target)
