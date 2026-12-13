# -*- coding: utf-8 -*-
"""生成控制台图标 basalt-console.ico（纯标准库，不依赖 Pillow）。

用法：python make_icon.py
"""
import os
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

BG = (0x18, 0x1C, 0x23, 255)
COLS = [
    ([(8, 3.5), (13, 6.3), (13, 17.7), (8, 20.5), (3, 17.7), (3, 6.3)], (0x91, 0x8E, 0xF7, 255)),
    ([(18, 3.5), (23, 6.3), (23, 17.7), (18, 20.5), (13, 17.7), (13, 6.3)], (0x6C, 0x78, 0x89, 255)),
    ([(13, 9.5), (18, 12.3), (18, 23.7), (13, 26.5), (8, 23.7), (8, 12.3)], (0x98, 0xA3, 0xB4, 255)),
]
SCALE = 8.0
CX, CY = 13.0, 15.0


def in_poly(px, py, poly):
    hit = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            xin = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < xin:
                hit = not hit
    return hit


def in_round_rect(px, py, size, r):
    if px < 0 or py < 0 or px >= size or py >= size:
        return False
    if px < r and py < r:
        return (px - r) ** 2 + (py - r) ** 2 <= r * r
    if px >= size - r and py < r:
        return (px - (size - r)) ** 2 + (py - r) ** 2 <= r * r
    if px < r and py >= size - r:
        return (px - r) ** 2 + (py - (size - r)) ** 2 <= r * r
    if px >= size - r and py >= size - r:
        return (px - (size - r)) ** 2 + (py - (size - r)) ** 2 <= r * r
    return True


def draw(size):
    k = size / 256.0
    r = 56 * k
    polys = [([((x - CX) * SCALE * k + size / 2.0, (y - CY) * SCALE * k + size / 2.0) for x, y in pts], col)
             for pts, col in COLS]
    buf = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            if not in_round_rect(x + 0.5, y + 0.5, size, r):
                continue
            col = BG
            for pts, c in polys:
                if in_poly(x + 0.5, y + 0.5, pts):
                    col = c
                    break
            i = (y * size + x) * 4
            buf[i:i + 4] = bytes(col)
    return bytes(buf)


def downsample(buf, size, target):
    step = size // target
    out = bytearray(target * target * 4)
    for y in range(target):
        for x in range(target):
            acc = [0, 0, 0, 0]
            for dy in range(step):
                for dx in range(step):
                    i = ((y * step + dy) * size + (x * step + dx)) * 4
                    for c in range(4):
                        acc[c] += buf[i + c]
            n = step * step
            i = (y * target + x) * 4
            out[i:i + 4] = bytes([acc[c] // n for c in range(4)])
    return bytes(out)


def png(size, rgba):
    raw = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4] for y in range(size))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def ico(entries):
    head = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    dir_bytes = b""
    for size, data in entries:
        dim = size if size < 256 else 0
        dir_bytes += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + dir_bytes + b"".join(d for _, d in entries)


def main():
    big = draw(256)
    entries = [(256, png(256, big))]
    for s in (64, 32, 16):
        entries.append((s, png(s, downsample(big, 256, s))))
    path = os.path.join(HERE, "basalt-console.ico")
    with open(path, "wb") as f:
        f.write(ico(entries))
    print("wrote", path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    main()
