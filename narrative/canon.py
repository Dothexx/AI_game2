"""从 ``D:\\AI_game\\src\\data\\fate\\canon.ts`` 读取原作场面。

那个文件是 TypeScript，但 ``canonScenes`` 就是一组对象字面量，没必要为此引入
Node 或 TS 解析器——手写一个只认 ``{ key: value }`` 的小解析器更省事，也更能
容忍原文里的中文标点。
"""

from __future__ import annotations

import os
import re

CANON_PATH = os.environ.get("FATE_CANON", r"D:\AI_game\src\data\fate\canon.ts")

_FIELD = re.compile(r'(?P<key>\w+)\s*:\s*(?:"(?P<str>(?:[^"\\]|\\.)*)"|(?P<num>-?\d+))', re.S)


def _unescape(text: str) -> str:
    return (text.replace('\\"', '"').replace("\\n", "\n")
            .replace("\\t", "\t").replace("\\\\", "\\"))


def parse_canon(path: str = CANON_PATH) -> list[dict]:
    source = open(path, encoding="utf-8").read()
    start = source.find("canonScenes")
    body = source[start:] if start >= 0 else source

    scenes, depth, buffer = [], 0, []
    for ch in body:
        if ch == "{":
            depth += 1
            if depth == 1:
                buffer = []
                continue
        elif ch == "}":
            depth -= 1
            if depth == 0:
                fields = {}
                for match in _FIELD.finditer("".join(buffer)):
                    if match.group("str") is not None:
                        fields[match.group("key")] = _unescape(match.group("str"))
                    else:
                        fields[match.group("key")] = int(match.group("num"))
                if "id" in fields and "text" in fields:
                    scenes.append(fields)
                continue
        if depth >= 1:
            buffer.append(ch)
    return scenes


def stats(scenes: list[dict]) -> dict:
    by_route, by_day = {}, {}
    for scene in scenes:
        by_route[scene.get("route", "?")] = by_route.get(scene.get("route", "?"), 0) + 1
        by_day[scene.get("day", -1)] = by_day.get(scene.get("day", -1), 0) + 1
    return {"n": len(scenes), "routes": by_route,
            "days": dict(sorted(by_day.items())),
            "avg_chars": round(sum(len(s["text"]) for s in scenes) / max(len(scenes), 1), 1)}


if __name__ == "__main__":
    scenes = parse_canon()
    info = stats(scenes)
    print("场次数", info["n"])
    print("按线路", info["routes"])
    print("按日次", info["days"])
    print("平均字数", info["avg_chars"])
    for scene in scenes[:3]:
        print(f"\n[{scene['route']} d{scene['day']}] {scene['scene']}")
        print("  ", scene["summary"][:80])
