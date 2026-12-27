"""Extract text from the AIIDE PDF without third-party libraries."""
import re, sys, zlib

PATH = r"C:\Users\90356\Downloads\00020-AIIDE.WeiC.pdf"
OUT = r"D:\AI_game2\tools\paper.txt"
data = open(PATH, "rb").read()


def parse_objs(data):
    objs = {}
    for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", data):
        start = m.end()
        end = data.find(b"endobj", start)
        objs[int(m.group(1))] = data[start:end if end > 0 else len(data)]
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
    return d, obj[j:k if k > 0 else len(obj)]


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


LIG = {1: "", 2: "fi", 3: "fl", 4: "ff", 5: "ffi", 6: "ffl", 11: "-", 12: "", 13: "", 14: ""}

TOKEN = re.compile(
    rb"(?P<str>\((?:\\.|[^\\()])*\))"
    rb"|(?P<hex><[0-9A-Fa-f\s]+>)"
    rb"|(?P<num>-?\d*\.?\d+)"
    rb"|(?P<open>\[)"
    rb"|(?P<close>\])"
    rb"|(?P<op>[A-Za-z'\"*]+)",
    re.S,
)


def unescape(s):
    body = s[1:-1]
    out = bytearray()
    i = 0
    n = len(body)
    while i < n:
        c = body[i:i + 1]
        if c == b"\\":
            nx = body[i + 1:i + 2]
            table = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f",
                     b"(": b"(", b")": b")", b"\\": b"\\"}
            if nx in table:
                out += table[nx]
                i += 2
                continue
            m = re.match(rb"\\([0-7]{1,3})", body[i:])
            if m:
                out.append(int(m.group(1), 8) & 0xFF)
                i += 1 + len(m.group(1))
                continue
            i += 2
            continue
        out += c
        i += 1
    return out


def dec(raw):
    s = raw.decode("latin-1")
    return "".join(LIG.get(ord(ch), ch) if ord(ch) < 32 else ch for ch in s)


def extract(content):
    lines, cur = [], []
    in_arr = 0

    def flush():
        if cur:
            s = "".join(cur).strip()
            if s:
                lines.append(s)
            cur.clear()

    for m in TOKEN.finditer(content):
        g = m.lastgroup
        if g == "str":
            cur.append(dec(unescape(m.group("str"))))
        elif g == "num":
            if in_arr:
                try:
                    if float(m.group("num")) < -100:
                        cur.append(" ")
                except ValueError:
                    pass
        elif g == "open":
            in_arr += 1
        elif g == "close":
            in_arr = max(0, in_arr - 1)
        else:
            if m.group("op") in (b"Td", b"TD", b"T*", b"Tm", b"BT", b"ET"):
                flush()
    flush()
    return "\n".join(lines)


objs = parse_objs(data)
order = {n: i for i, n in enumerate(objs)}
pages = [n for n, o in objs.items()
         if b"/Type /Page" in o and b"/Type /Pages" not in o and b"/Contents" in o]
pages.sort(key=lambda n: order[n])

texts = []
for idx, pnum in enumerate(pages, 1):
    page = objs.get(pnum, b"")
    refs = re.search(rb"/Contents\s*\[([^\]]*)\]", page)
    if refs:
        nums = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", refs.group(1))]
    else:
        one = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", page)
        nums = [int(one.group(1))] if one else []
    chunk = []
    for n in nums:
        d, s = split_stream(objs.get(n, b""))
        raw = inflate(d, s)
        if raw:
            chunk.append(extract(raw))
    texts.append(f"\n\n===== PAGE {idx} =====\n" + "\n".join(chunk))

out = "".join(texts)
open(OUT, "w", encoding="utf-8").write(out)
print("pages=%d chars=%d out=%s" % (len(pages), len(out), OUT))
