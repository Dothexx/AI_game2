"""用外部 LLM 给场景标"这段文字改了什么"。

这是补数据的一条正路，但要说清楚它的性质：

* 它标出来的东西可以**拿去训练**——便宜、能扩量；
* 它标出来的东西**不能直接当评测集**——同一个模型族既是导演又是评委，
  等于自己给自己打分。

所以这里顺便量一个能自证的数字：同一段场景用两套差别很大的提示词各标一次，
比较两次的一致率。一致率高，说明"这段文字对应哪些改动"在文本里是有明确答案的；
一致率低，说明这类标注本身就带噪声，标了也不能当真值。
"""

from __future__ import annotations

import json

PERSON_FIELDS = ("status", "motive", "emotion", "health", "energy")
WORLD_FIELDS = ("place",)

RULES = """你是 Fate/stay night 的场记。读一段场景正文，只判断它让**哪些角色的状态字段**发生了变化。

要求：
1. 只标正文里**直接体现**的变化。推测、气氛、作者意图都不算。
2. 没写到的字段不要出现在结果里；正文没有任何变化就返回 {"changes": {}}。
3. 每个字段的值必须逐字来自 vocab 里对应的列表。
4. place 只能取 vocab.places 里的地点 id。
5. 不要新增角色，只允许 state.people 里已有的 id。
6. affinity 是"该角色对主人公士郎的好感"，只有正文明确写了态度转变才给 delta，
   取值 -3 到 3 的整数，并在 reason 里指出是哪句话。

输出 JSON：{"changes": {"<id>": {"<字段>": <值>}}, "reason": "<一句话>"}"""

RULES_STRICT = """你是一个严格的标注员，宁可漏标也不要错标。

给你一段视觉小说场景正文和当前人物状态。你的任务只有一件：
找出**文本里能逐字指认出依据**的状态变化，其余一律不动。

判定标准（逐条比对）：
- 角色 A 换了地方 → A.place 改，取 vocab.places 的 id；
- 正文写了 A 在做某件事 → A.status；
- 正文写了 A 的打算 → A.motive；
- 正文写了 A 的情绪 → A.emotion；
- 正文写了 A 受伤或恢复 → A.health；
- 正文写了 A 疲劳或恢复 → A.energy；
- 正文明确写了 A 对士郎态度的转变 → affinity 的整数 delta。

如果某一句既能读成"没有变化"也能读成"有变化"，按没有变化处理。
结果里只保留你真的找到依据的角色。

输出 JSON：{"changes": {"<id>": {...}}, "evidence": {"<id>": "<原文片段>"}}"""


def build_prompt(initial: dict, scene: str, terms: dict, variant: str = "a") -> str:
    vocab = {field: terms.get(field, []) for field in PERSON_FIELDS}
    payload = {
        "state": initial,
        "scene": scene,
        "vocab": {**vocab, "places": sorted(terms.get("places", []))},
    }
    rules = RULES if variant == "a" else RULES_STRICT
    return f"{rules}\n\n输入：\n{json.dumps(payload, ensure_ascii=False)}"


def parse(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("没有 JSON")
    return json.loads(raw[start:end + 1])


def validate(changes: dict, initial: dict, terms: dict) -> dict:
    """只留下合法字段与合法取值。非法项直接丢弃，不做修补。"""
    people = initial.get("people") or {}
    vocab = {field: set(terms.get(field) or []) for field in PERSON_FIELDS}
    places = set(terms.get("places") or [])
    out: dict = {}
    for who, fields in (changes or {}).items():
        if who not in people or not isinstance(fields, dict):
            continue
        kept = {}
        for field, value in fields.items():
            if field == "place":
                if value in places:
                    kept[field] = value
            elif field in vocab and value in vocab[field]:
                kept[field] = value
            elif field == "affinityDelta" and isinstance(value, int) and -3 <= value <= 3:
                kept[field] = value
        if kept:
            out[who] = kept
    return out


def agreement(left: dict, right: dict) -> float:
    """两份标注逐 (角色, 字段) 比较：完全相同算一致，一边有一边没有算不一致。"""
    def flat(changes):
        return {(who, field): value
                for who, fields in changes.items() for field, value in fields.items()}

    a, b = flat(left), flat(right)
    if not a and not b:
        return 1.0
    keys = set(a) | set(b)
    return sum(1 for key in keys if a.get(key) == b.get(key)) / max(len(keys), 1)
