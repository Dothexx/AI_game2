"""Minimal PDF text dumper: no third-party libs, zlib only."""
import re, sys, zlib

PATH = r"C:\Users\90356\Downloads\00020-AIIDE.WeiC.pdf"
data = open(PATH, "rb").read()


def parse_objs(data):
    objs = {}
    for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", data):
        num = int(m.group(1))
        start = m.end()
        end = data.find(b"endobj", start)
        if end < 0:
            end = len(data)
        objs[num] = data[start:end]
    return objs


def split_stream(obj):
    i = obj.find(b"stream")
    if i < 0:
        return obj, None
    d = obj[:i]
    j = i + 6
    if obj[j:j + 2] == b"\r\n":
        j += 2
    elif obj[j:j + 1] in (b"\r", b"\n"):
        j += 1
    k = obj.find(b"endstream", j)
    if k < 0:
        k = len(obj)
    return d, obj[j:k]


def inflate(d, s):
    if s is None:
        return None
    if b"FlateDecode" in d:
        try:
            return zlib.decompress(s)
        except Exception:
            try:
                return zlib.decompressobj().decompress(s)
            except Exception:
                return b""
    return s


objs = parse_objs(data)
print("objects:", len(objs), file=sys.stderr)

fonts = []
streams = {}
for n, o in objs.items():
    d, s = split_stream(o)
    if b"/Type" in d and b"/Font" in d:
        fonts.append((n, d[:400]))
    if s is not None:
        dec = inflate(d, s)
        if dec:
            streams[n] = dec

print(f"\n=== FONTS ({len(fonts)}) ===", file=sys.stderr)
for n, d in fonts[:40]:
    txt = re.sub(rb"\s+", b" ", d).decode("latin-1")
    print(f"[{n}] {txt[:260]}", file=sys.stderr)

# sample content streams
print(f"\n=== STREAMS ({len(streams)}) ===", file=sys.stderr)
shown = 0
for n, st in streams.items():
    if b"BT" in st and b"Tj" in st or b"TJ" in st:
        print(f"--- obj {n} ---", file=sys.stderr)
        print(st[:1200].decode("latin-1"), file=sys.stderr)
        shown += 1
        if shown >= 2:
            break
