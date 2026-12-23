"""Small helper for a hex view of binary files (offset, hex bytes, text)."""


def rows(data, base=0, width=16):
    data = bytes(data or b"")
    width = max(1, int(width or 16))
    out = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        out.append({
            "offset": int(base) + off,
            "hex": " ".join("%02x" % byte for byte in chunk),
            "ascii": "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk),
        })
    return out


def text(data, base=0, width=16):
    width = max(1, int(width or 16))
    lines = []
    for row in rows(data, base=base, width=width):
        lines.append("%08x  %s  |%s|" % (row["offset"], row["hex"].ljust(width * 3 - 1), row["ascii"]))
    return "\n".join(lines)
