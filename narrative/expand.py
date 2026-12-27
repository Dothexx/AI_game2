"""用更强的模型批量起草新故事块，把内容密度提上去。

上一节量到的问题很具体：5 章 × 7 地点 = 35 帧，平均只有 1.29 个可用块，
57% 的帧根本没有选择可做。路由在那种密度下没有意义。

这个模块做三件事：
1. **找缺口**——哪些 (章节, 地点) 只有 0–1 个块，该补哪几个角色。
2. **批量起草**——把已有的块当范本、把 canon 事实当护栏，让模型按槽位产出。
3. **验收**——字段、枚举、长度、去重、（章节,地点,角色）三元组冲突，一条不合格就丢。

产物有两份：JSON 给我们的管线，TS 片段给他们直接粘进 ``interludes.ts``。
"""

from __future__ import annotations

import argparse
import json
import os
import re

from .features import GAME
from .gamedata import FATE_DIR, load_interludes
from .llm import Client, LlmError

# 这几条是硬护栏：模型很容易在这里犯错，而错了会让整个世界观塌掉。
GUARDRAILS = [
    "不要写原作台词，也不要复述原作场面；只写这个人在这部作品里会做的事。",
    "不要揭示任何秘密：Saber 的真名、樱身上的东西、弓兵是谁，都不许在对话里挑明。",
    "只用给定角色表里的人；不要发明新人物、新组织、新地名。",
    "不要写「她终于明白了」这类结论句；只写看得见的动作与说得出口的话。",
    "士郎是说话直、爱管闲事、做饭修理都在行的人；不要把他写成油嘴滑舌的。",
    "同一批里不要重复同一种情境结构：帮忙、冲突、发现、沉默、玩笑，至少覆盖三种。",
    "不要连续写「帮她修某样东西」——换掉动词，也换掉谁在帮谁。",
]

FIELD_SPEC = """每条字段：
  id        小写英文 + 下划线，全局唯一，例如 rin_rain
  requires  可选，一个英文单词的触发附加条件（没有就省略）
  place     地点，从：{places}
  companion 同伴，从：{cast}
  chapter   1 到 5
  mood      可选，人物立绘表情
  choice    给玩家的那个选项，一句话，十到十六字
  cue       选完之后紧接着的一句提示，一句话
  scene     场景描写，80 到 160 字，具体、有物件、有动作
  reply     同伴的台词，一到两句，不超过 45 字
  gesture   同伴的动作，一句话，不超过 40 字
  after     收尾旁白，一句话，不超过 45 字"""

SCHEMA = """严格输出 JSON，不要解释，不要 markdown 围栏：
{{"interludes": [ {{ "id": "...", "place": "...", "companion": "...", "chapter": 3,
  "choice": "...", "cue": "...", "scene": "...", "reply": "...", "gesture": "...", "after": "..." }} ]}}"""


# 哪些章节可能出现哪些地点。第 1 章就跑到大空洞是写错设定，先挡掉。
PLACE_CHAPTERS = {
    "shirou_house": (1, 2, 3, 4, 5),
    "school_gate": (1, 2, 3),
    "night_town": (1, 2, 3, 4, 5),
    "warehouse": (1, 2, 3),
    "church": (2, 3, 4, 5),
    "forest": (2, 3, 4, 5),
    "cavern": (4, 5),
}

# 同伴的顺序：越靠前越常在场，补位时按这个顺序挑还没用过的。
COMPANION_ORDER = ("saber", "rin", "sakura", "archer", "illya",
                   "kotomine", "lancer", "rider", "berserker", "gilgamesh")


def frames() -> list[tuple[int, str]]:
    return [(chapter, place) for chapter in range(1, GAME.max_chapter + 1)
            for place in GAME.places if chapter in PLACE_CHAPTERS.get(place, ())]


def gaps(interludes: list[dict], min_per_frame: int = 2,
         per_slot: int = 1) -> list[dict]:
    """按 (章节, 地点, 同伴) 找缺口。

    只按帧找缺口会得到一堆「同一个角色又一件小事」，密度上去了多样性没上去；
    所以槽位细到同伴：这一帧已经用过谁，就从剩下的里挑。
    """
    used = {}
    for item in interludes:
        used.setdefault((int(item["chapter"]), item["place"]), set()).add(item.get("companion"))

    slots = []
    for chapter, place in frames():
        have = used.get((chapter, place), set())
        free = [who for who in COMPANION_ORDER if who not in have][:max(per_slot, 1)]
        need = min_per_frame - len(have)
        if need <= 0 or not free:
            continue
        for who in free[:need]:
            slots.append({"chapter": chapter, "place": place, "companion": who,
                          "have": sorted(have)})
    return slots


def exemplars(interludes: list[dict], k: int = 3) -> str:
    picked = interludes[:k]
    lines = []
    for item in picked:
        lines.append(json.dumps({key: item.get(key) for key in
                                 ("id", "place", "companion", "chapter", "choice",
                                  "cue", "scene", "reply", "gesture", "after")},
                                ensure_ascii=False))
    return "\n".join(lines)


def build_prompt(slots: list[dict], cast: list[str], style: str) -> str:
    want = "\n".join(
        f"- 第{s['chapter']}章 · {s['place']} · 同伴必须是 {s['companion']}"
        f"（这一帧已有：{'、'.join(s['have']) or '无'}）"
        for s in slots)
    return f"""给《Fate/stay night》改编的文字游戏补写一次性互动场景（interlude）。
它们是玩家在某章某地点、与某位同伴在场时才会触发的可选场景，做完就消失。

# 已有场景的风格范本（照这个密度与语气写，不要重复它们的情节）
{style}

# 必须遵守
{chr(10).join('- ' + rule for rule in GUARDRAILS)}

# 字段规范
{FIELD_SPEC.format(places="、".join(GAME.places), cast="、".join(cast))}

# 这一批要填的槽位（一条一行，同伴必须照写）
{want}

# 输出
{SCHEMA}

一共写 {len(slots)} 条，每条严格对应上面的一个槽位（章节、地点、同伴都不能改）。
"""


def _bigrams(text: str) -> set:
    """字符 bigram 集合。用于**近似重复检测**，不是给模型的特征。"""
    chars = [ch for ch in str(text) if ch.strip() and "\u4e00" <= ch <= "\u9fff"
             or ch.isalnum()]
    return {a + b for a, b in zip(chars, chars[1:])}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def validate(raw: dict, existing_ids: set, existing_triples: set,
             signatures: list | None = None, max_similarity: float = 0.45) -> tuple[dict | None, list[str]]:
    problems = []
    for field in ("id", "place", "companion", "chapter", "choice", "cue",
                  "scene", "reply", "gesture", "after"):
        if not raw.get(field):
            problems.append(f"缺字段 {field}")
    if problems:
        return None, problems
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,30}", str(raw["id"])):
        problems.append(f"id 不合规 {raw['id']!r}")
    if raw["id"] in existing_ids:
        problems.append(f"id 重复 {raw['id']}")
    if raw.get("place") not in GAME.places:
        problems.append(f"place 不在表内 {raw.get('place')!r}")
    if raw.get("companion") not in GAME.entities:
        problems.append(f"companion 不在角色表 {raw.get('companion')!r}")
    try:
        chapter = int(raw["chapter"])
        if not 1 <= chapter <= GAME.max_chapter:
            problems.append(f"chapter 越界 {chapter}")
    except (TypeError, ValueError):
        problems.append(f"chapter 不是整数 {raw.get('chapter')!r}")
        chapter = 0
    for field, low, high in (("scene", 40, 200), ("reply", 4, 60),
                             ("gesture", 4, 50), ("after", 4, 60),
                             ("choice", 4, 24), ("cue", 4, 30)):
        text = str(raw.get(field, ""))
        if not low <= len(text) <= high:
            problems.append(f"{field} 长度 {len(text)} 不在 {low}-{high}")
    triple = (chapter, raw.get("place"), raw.get("companion"))
    if triple in existing_triples:
        problems.append(f"与已有场景撞了 {triple}")
    # 同质化是批量起草的第一种失效模式：同角色同地点最容易写成同一个故事。
    #
    # 这里用 bigram 集合的 Jaccard，不用 32 维哈希余弦：后者在百字文本上会饱和
    # （不同的场景也能到 0.8），它适合当模型特征，不适合当重复度度量。
    if signatures:
        grams = _bigrams(raw.get("scene", ""))
        worst = max(((_jaccard(grams, other), name) for name, other in signatures),
                    default=(0.0, ""))
        if worst[0] > max_similarity:
            problems.append(f"与 {worst[1]} 过于相似（Jaccard {worst[0]:.2f}）")
    if problems:
        return None, problems
    clean = {key: raw[key] for key in
             ("id", "place", "companion", "choice", "cue", "scene",
              "reply", "gesture", "after")}
    clean["chapter"] = chapter
    if raw.get("requires"):
        clean["requires"] = str(raw["requires"])
    if raw.get("mood"):
        clean["mood"] = str(raw["mood"])
    return clean, []


def draft(client: Client, slots: list[dict], existing: list[dict],
          model: str | None = None, per_call: int = 5) -> tuple[list, list]:
    cast = list(GAME.entities)
    style = exemplars(existing)
    existing_ids = {item["id"] for item in existing}
    existing_triples = {(int(item["chapter"]), item["place"], item.get("companion"))
                        for item in existing}
    accepted, rejected = [], []

    signatures = [(item["id"], _bigrams(item["scene"])) for item in existing]

    for start in range(0, len(slots), per_call):
        chunk = slots[start:start + per_call]
        focus = list({slot["place"] for slot in chunk})
        prompt = build_prompt(chunk, cast, style)
        try:
            payload = client.json("你是这部文字游戏的场景编剧。", prompt,
                                  model=model, max_tokens=4000)
        except LlmError as exc:
            print(f"  ! 第 {start // per_call + 1} 批失败：{exc}")
            continue
        produced = payload.get("interludes", [])
        kept = 0
        wanted = {(s["chapter"], s["place"], s["companion"]) for s in chunk}
        for raw in produced:
            clean, problems = validate(raw, existing_ids, existing_triples, signatures)
            if clean is None:
                rejected.append({"raw": raw, "problems": problems})
                continue
            # 只收本批槽位范围内的，防止模型跑到别处去
            if (clean["chapter"], clean["place"], clean["companion"]) not in wanted:
                rejected.append({"raw": raw, "problems": [
                    f"与槽位不符 {clean['chapter']}/{clean['place']}/{clean['companion']}"]})
                continue
            existing_ids.add(clean["id"])
            existing_triples.add((clean["chapter"], clean["place"], clean["companion"]))
            signatures.append((clean["id"], _bigrams(clean["scene"])))
            accepted.append(clean)
            kept += 1
        print(f"  第 {start // per_call + 1} 批（{'/'.join(sorted(focus))}）："
              f"收到 {len(produced)}，通过 {kept}，累计 {len(accepted)}")
    return accepted, rejected


def to_ts(items: list[dict]) -> str:
    """生成可直接粘进 interludes.ts 的片段。"""
    rows = []
    for item in items:
        rows.append(
            f'  {{id:"{item["id"]}",place:"{item["place"]}",'
            f'companion:"{item["companion"]}",chapter:{item["chapter"]},\n'
            f'    choice:"{item["choice"]}",\n'
            f'    cue:"{item["cue"]}",\n'
            f'    scene:"{item["scene"]}",\n'
            f'    reply:"{item["reply"]}",\n'
            f'    gesture:"{item["gesture"]}",\n'
            f'    after:"{item["after"]}"}},')
    return "// 由 narrative.expand 起草，需要人工复核后再并进 scenes 数组。\n" + "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gaps", type=int, default=12, help="补几个槽位")
    parser.add_argument("--min-per-frame", type=int, default=3,
                        help="每个 (章节,地点) 至少要有几段")
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--out", default="data/interludes_draft.json")
    parser.add_argument("--ts", default="integrations/interludes_draft.ts")
    parser.add_argument("--dry-run", action="store_true", help="只打印缺口，不调模型")
    parser.add_argument("--include", default="",
                        help="逗号分隔的已起草 JSON，避免重复造同一段")
    args = parser.parse_args()

    existing = load_interludes()
    for path in [p for p in args.include.split(",") if p]:
        try:
            with open(path, encoding="utf-8") as handle:
                existing += json.load(handle).get("interludes", [])
        except (OSError, json.JSONDecodeError) as exc:
            print(f"  跳过 {path}：{exc}")
    print(f"已有 {len(existing)} 段互动")
    slots = gaps(existing, min_per_frame=args.min_per_frame)[:args.gaps]
    print("最大缺口：")
    for slot in slots:
        print(f"  第{slot['chapter']}章 {slot['place']:<12} {slot['companion']:<9}"
              f"（已有 {'、'.join(slot['have']) or '无'}）")
    if args.dry_run:
        return

    client = Client()
    print(f"\n用 {args.model} 起草（{len(slots)} 个槽位）")
    accepted, rejected = draft(client, slots, existing, args.model)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump({"model": args.model, "interludes": accepted,
                   "rejected": rejected[:10]}, handle, ensure_ascii=False, indent=1)
    if accepted:
        os.makedirs(os.path.dirname(args.ts) or ".", exist_ok=True)
        with open(args.ts, "w", encoding="utf-8") as handle:
            handle.write(to_ts(accepted))

    print(f"\n通过 {len(accepted)} 条，拒绝 {len(rejected)} 条 -> {args.out}")
    print(f"调用 {client.calls} 次，输入 {client.prompt_tokens} / 输出 {client.completion_tokens} tokens")
    for item in accepted[:4]:
        print(f"  [{item['chapter']}·{item['place']}·{item['companion']}] "
              f"{item['choice']} —— {item['reply'][:28]}")


if __name__ == "__main__":
    main()
