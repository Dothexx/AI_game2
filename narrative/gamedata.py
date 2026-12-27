"""把项目里**人工写的**事件数据抽成 storylet。

来源：``D:\\AI_game\\src\\data\\fate\\``
* ``fixed-events.ts`` —— 6 个固定事件，字段里有 ``required``（在场角色）与 ``backgrounds``（地点），
  这是真正可执行的机器条件，不是散文。
* ``interludes.ts`` —— 19 段一次性互动，条件是 ``place / companion / chapter``。

这些条件的价值和 LLM 编出来的条件完全不同：它们是人写的、在试玩里被验证过的。
所以我们把条件**原样翻成状态 DSL**，而不是重新编一遍。

``endings.ts`` 和 ``threads.ts`` 的条件是 JS 箭头函数，这里不解析——
结局判定属于收束逻辑，不是路由问题。
"""

from __future__ import annotations

import argparse
import json
import os
import re

FATE_DIR = os.environ.get("FATE_DIR", r"D:\AI_game\src\data\fate")

_FIELD = re.compile(
    r'(?P<key>\w+)\s*:\s*(?:"(?P<str>(?:[^"\\]|\\.)*)"|(?P<num>-?\d+)|\[(?P<list>[^\]]*)\])',
    re.S,
)


def _blocks(source: str, start_marker: str) -> list[dict]:
    """从 TS 源码里切出对象字面量。只认 ``{ key: "..." | 数字 | [字符串] }``。"""
    start = source.find(start_marker)
    if start < 0:
        raise ValueError(f"找不到 {start_marker}")
    body = source[start:]
    end = body.find("\n];")
    body = body[: end if end > 0 else len(body)]

    items, depth, in_string, escape, buffer = [], 0, False, False, []
    for ch in body:
        if in_string:
            buffer.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            buffer.append(ch)
            continue
        if ch == "{":
            depth += 1
            if depth == 1:
                buffer = []
                continue
        elif ch == "}":
            depth -= 1
            if depth == 0:
                items.append(_parse_fields("".join(buffer)))
                continue
        if depth >= 1:
            buffer.append(ch)
    return [item for item in items if item]


def _parse_fields(text: str) -> dict:
    fields = {}
    for match in _FIELD.finditer(text):
        key = match.group("key")
        if match.group("str") is not None:
            fields[key] = match.group("str").replace('\\"', '"').replace("\\n", "\n")
        elif match.group("num") is not None:
            fields[key] = int(match.group("num"))
        elif match.group("list") is not None:
            fields[key] = re.findall(r'"((?:[^"\\]|\\.)*)"', match.group("list"))
    return fields


def load_interludes(path: str | None = None) -> list[dict]:
    with open(path or os.path.join(FATE_DIR, "interludes.ts"), encoding="utf-8") as handle:
        return _blocks(handle.read(), "const scenes: Interlude[]")


def load_fixed_events(path: str | None = None) -> list[dict]:
    with open(path or os.path.join(FATE_DIR, "fixed-events.ts"), encoding="utf-8") as handle:
        return _blocks(handle.read(), "export const FIXED_EVENTS")


def interlude_to_storylet(raw: dict) -> dict:
    return {
        "id": f"interlude:{raw['id']}",
        "family": "interlude",
        "text": raw.get("cue", "") or raw.get("choice", ""),
        "requires": {
            "world.place": ("in", [raw["place"]]),
            "world.chapter": ("==", int(raw["chapter"])),
            "world.present": ("has", raw["companion"]),
        },
        "effects": {},
        "motive": 1,
        "tension": 0.35,
        "cooldown": 99,
        "ends": False,
        "source": "interludes.ts",
        "payload": {
            "companion": raw.get("companion"),
            "place": raw.get("place"),
            "choice": raw.get("choice"),
            "reply": raw.get("reply"),
            "after": raw.get("after"),
        },
    }


def fixed_to_storylet(raw: dict) -> dict:
    return {
        "id": f"fixed:{raw['id']}",
        "family": "fixed_event",
        "text": raw.get("lead", "") or raw.get("title", ""),
        "requires": {
            "world.chapter": (">=", int(raw.get("minChapter", 1))),
            "world.place": ("in", raw.get("backgrounds") or []),
            "world.present": ("has_all", raw.get("required") or []),
        },
        "effects": {},
        "motive": 3,
        "tension": 0.8,
        "cooldown": 999,
        "ends": False,
        "source": "fixed-events.ts",
        "payload": {
            "title": raw.get("title"),
            "must": raw.get("must"),
            "deadline": raw.get("deadline"),
            "approachAt": raw.get("approachAt"),
        },
    }


def build_blocks() -> dict:
    interludes = [interlude_to_storylet(raw) for raw in load_interludes()]
    fixed = [fixed_to_storylet(raw) for raw in load_fixed_events()]
    return {"source": "D:\\AI_game\\src\\data\\fate", "blocks": fixed + interludes}


def coverage(blocks: list[dict]) -> dict:
    """这些条件用到了哪些状态维度——也就是我们的 schema 缺什么。"""
    used = {"world.place": 0, "world.chapter": 0, "world.present": 0}
    for block in blocks:
        for key in block["requires"]:
            used[key] = used.get(key, 0) + 1
    places = sorted({v for b in blocks for v in _operand(b, "world.place", "in")})
    casts = sorted({v for b in blocks
                    for key in ("has", "has_all")
                    for v in _operand(b, "world.present", key)})
    return {"dimensions": used, "places": places, "cast": casts}


def _operand(block, key, op):
    value = block["requires"].get(key)
    if not value or value[0] != op:
        return []
    operand = value[1]
    return operand if isinstance(operand, list) else [operand]


def _as_dsl(requires: dict) -> dict:
    """JSON 里是列表，条件求值要元组。"""
    return {key: (tuple(value) if isinstance(value, list) else value)
            for key, value in requires.items()}


def frame_state(schema, chapter: int, place: str, present: list[str]) -> dict:
    """把「章节 / 地点 / 在场」构造成 schema 认可的状态。

    人写的条件读 ``world.present``（列表），编码器读 ``X.pos``；
    这里一次写齐，保证两边永远同步。
    """
    state = {"clock": chapter, "world.chapter": chapter, "world.place": place,
             "world.present": list(present)}
    for who in schema.entities:
        state[f"{who}.pos"] = "front" if who in present else "away"
    return state


def to_storylets(blocks: list[dict]) -> list:
    from .world import Storylet

    return [Storylet(id=b["id"], family=b["family"], text=b["text"],
                     requires=_as_dsl(b["requires"]), effects={},
                     motive=b["motive"], tension=b["tension"],
                     cooldown=b["cooldown"], scene="") for b in blocks]


def encode_demo(blocks: list[dict]) -> None:
    """证明 place / chapter / present 真的进了特征向量。"""
    from .features import DEFAULT, GAME, encode_decision
    from .world import check

    library = to_storylets(blocks)
    print(f"\nGAME schema：{len(GAME.entities)} 个实体、{len(GAME.places)} 个地点、"
          f"章节上限 {GAME.max_chapter} → 实体 {GAME.d_ent} 维 / 全局 {GAME.d_global} 维 / "
          f"候选 {GAME.d_cand} 维")
    print(f"DEFAULT schema（实验世界）：实体 {DEFAULT.d_ent} / 全局 {DEFAULT.d_global} / "
          f"候选 {DEFAULT.d_cand}")

    for chapter, place, present in PLAY_FRAMES[:3]:
        state = frame_state(GAME, chapter, place, present)
        cands = [s for s in library if check(state, s.requires)[0]]
        if not cands:
            continue
        decision = encode_decision(state, cands, {}, None, GAME)
        used = sum(1 for v in decision["glob"][5:13] if v)     # flags + place one-hot
        print(f"  第{chapter}章 {place:<12} 候选 {len(cands)} 条 "
              f"→ ents {len(decision['ents'])}×{len(decision['ents'][0])} "
              f"glob {len(decision['glob'])}（地点/旗标位非零 {used} 个）")

    a = frame_state(GAME, 2, "church", ["shirou", "saber"])
    b = frame_state(GAME, 2, "warehouse", ["shirou", "saber"])
    ga = encode_decision(a, library[:1], {}, None, GAME)["glob"]
    gb = encode_decision(b, library[:1], {}, None, GAME)["glob"]
    diff = sum(1 for x, y in zip(ga, gb) if x != y)
    print(f"  同章节、同在场，只换地点：全局向量有 {diff} 位不同 "
          f"（改 schema 前这里恒为 0）")


PLAY_FRAMES = [
    (1, "warehouse", ["shirou", "saber"]),
    (1, "warehouse", ["shirou", "saber", "lancer"]),
    (1, "school_gate", ["shirou", "sakura"]),
    (2, "church", ["shirou", "saber", "kotomine", "rin"]),
    (2, "shirou_house", ["shirou", "saber"]),
    (3, "shirou_house", ["shirou", "rin"]),
    (3, "night_town", ["shirou", "saber"]),
    (4, "forest", ["shirou", "illya"]),
]


def play(blocks: list[dict]) -> None:
    """用真实条件跑一遍：这些块到底在什么场合才出现。"""
    from .world import check

    print("\n按真实条件逐帧检查（章节 / 地点 / 在场）")
    for chapter, place, present in PLAY_FRAMES:
        state = {"clock": chapter, "world.chapter": chapter,
                 "world.place": place, "world.present": present}
        hits = [block["id"] for block in blocks
                if check(state, _as_dsl(block["requires"]))[0]]
        mark = "、".join(hits) if hits else "（无）"
        print(f"  第{chapter}章 · {place:<12}· {'/'.join(present):<28}→ {mark}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data/fate_blocks.json")
    parser.add_argument("--play", action="store_true", help="用真实条件跑一遍逐帧检查")
    parser.add_argument("--encode", action="store_true", help="证明新 schema 的字段真的进了特征")
    args = parser.parse_args()

    payload = build_blocks()
    blocks = payload["blocks"]
    info = coverage(blocks)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)

    print(f"抽出 {len(blocks)} 块：固定事件 {sum(1 for b in blocks if b['family'] == 'fixed_event')}，"
          f"一次性互动 {sum(1 for b in blocks if b['family'] == 'interlude')}")
    print("条件维度用量：", info["dimensions"])
    print("地点取值：", info["places"])
    print("在场角色：", info["cast"])
    print(f"\n已写入 {args.out}")
    for block in blocks[:3]:
        print(f"  {block['id']}  requires={block['requires']}")
    if args.play:
        play(blocks)
    if args.encode:
        encode_demo(blocks)


if __name__ == "__main__":
    main()
