"""离线编译器：把原作场面交给 LLM，编译成可执行 storylet。

这是整条链路里唯一需要模型的地方，而且只在开发期跑一次。
运行时不需要它——剧本被编译成条件与效果之后，路由只要查表和一个 5k 参数的前向。

状态槽位是**借用**的：A=士郎、B=凛、C=樱，字段沿用 ``pos/goal/trust/knows``。
这么做是为了不重写特征编码器和模型；代价是语义被压扁，这一点写在报告里。
"""

from __future__ import annotations

import argparse
import json
import os
import time

from .canon import parse_canon
from .llm import Client, LlmError
from .world import ENUMS, RANGES, apply_effects, validate_transition

FAMILIES = ["summon", "battle", "injury", "investigate", "inform", "dialogue",
            "daily", "alliance", "betrayal", "reveal", "resolve", "leave"]

GOAL_TAGS = ["serve", "help", "leave", "find", "cover", "wait"]

SYSTEM = f"""你在做一件很具体的事：把《Fate/stay night》原作场面的情节提要，编译成**可执行的 storylet**。
storylet 是叙事系统里的一个故事块：满足条件就能被触发，触发后修改世界状态。

# 状态槽位（只能用这些）

三个角色槽：
  A = 卫宫士郎（主角）
  B = 远坂凛
  C = 间桐樱

每个槽有三个字段：
  X.pos   位置，取值 {sorted(ENUMS["pos"])}
          front=在士郎身边/公开场合，back=别处或私下，counter=主角所在处，phone=远程（电话、使魔），away=不在场
  X.goal  当前目标，取值 {sorted(ENUMS["goal"])}
  X.trust 信任/好感，整数 0..5，**每个故事块最多变动 1**

士郎的三个认知标志（只属于 A，布尔值）：
  A.knows.key      他已经知道圣杯战争的真相核心
  A.belief.lying   他怀疑有人在隐瞒
  A.knows.c        他已经得知凛或樱的隐情
全局：
  world.key        关键之物/关键情报是否到手，取值 {sorted(ENUMS["key"])}（lost / found）
  clock            时间步，只读，不要写

# 条件 DSL

requires 是一个字典，键是上面的状态键，值是：
  "front"            等于
  [">=", 2]          比较，可用 > >= < <= == !=
  ["in", ["front","back"]]
  ["not", true]
  ["exists", true]

effects 同样：
  "back"             赋值
  ["+", 1]           相对增减（整数）

# 输出

严格输出一个 JSON 对象，不要任何解释、不要 markdown 围栏：
{{"storylets": [
  {{
    "id": "小写英文短横线，唯一",
    "scene": "这条 storylet 对应的场面 id，必须一字不差地来自输入里的 id=",
    "family": "从 {FAMILIES} 里选一个",
    "motive": 0 到 3 的整数（这个块对主角的驱动力）,
    "tension": 0 到 1 的小数（戏剧强度）,
    "goal_tag": "从 {GOAL_TAGS} 里选一个，或空字符串",
    "requires": {{...}} 最多 3 条,
    "effects": {{...}} 1 到 3 条,
    "text": "一句话 beat，不超过 30 个汉字，用原作的口吻但不要照抄",
    "cooldown": 1 到 99 的整数（多少步内不重复）,
    "ends": true 或 false（是不是收束点）
  }}
]}}

# 硬性要求

1. requires 只能用上面列出的键与取值；不要发明字段。
2. effects 里 trust 的变动只能是 ±1；不要写 [">", ...] 到 effects 里。
3. 每个场面编译成**一到两个** storylet：一个主块，必要时加一个变体（语气或走向不同）。
4. text 要写得像一句舞台指示或旁白，不要写成"某某做了某事"的流水账。
5. 同一批里的 storylet 之间不要互相重复，id 不要撞。
6. **scene 字段必须回指输入里的某个 id=**，这是溯源用的，不许编。
"""


def build_user_message(scenes: list[dict]) -> str:
    lines = []
    for scene in scenes:
        lines.append(f"- id={scene.get('id')} route={scene.get('route')} day={scene.get('day')} "
                     f"scene={scene.get('scene')}\n"
                     f"  提要：{scene.get('summary', '')}\n"
                     f"  内容：{scene.get('text', '')}")
    return "把下面这些场面编译成 storylet：\n\n" + "\n".join(lines)


def check_storylet(raw: dict, sample_state: dict,
                   valid_ids: set | None = None) -> tuple[dict | None, list[str]]:
    """用我们自己的校验器过一遍 LLM 的产物，不合格就丢掉而不是硬塞。"""
    problems = []
    for key in list(raw.get("requires", {})) + list(raw.get("effects", {})):
        if not (key.startswith(("A.", "B.", "C.", "world."))):
            problems.append(f"未知键 {key}")
    tension = raw.get("tension", 0.0)
    if not isinstance(tension, (int, float)) or not 0.0 <= tension <= 1.0:
        problems.append(f"tension 越界 {tension!r}")
    if raw.get("family") not in FAMILIES:
        problems.append(f"family 不在列表 {raw.get('family')!r}")
    if raw.get("goal_tag", "") and raw["goal_tag"] not in GOAL_TAGS:
        problems.append(f"goal_tag 不在列表 {raw['goal_tag']!r}")

    effects = {}
    for key, value in raw.get("effects", {}).items():
        if isinstance(value, list) and len(value) == 2:
            op, operand = value
            if op not in ("+", "-"):
                problems.append(f"effects 用了不支持的算子 {op!r}")
                continue
            effects[key] = (op, int(operand))
        else:
            effects[key] = value

    def check_enums(key, value):
        parts = key.split(".")
        if len(parts) != 2 or parts[1] not in ENUMS or key.startswith("world."):
            return
        domain = ENUMS[parts[1]]
        if isinstance(value, list) and len(value) == 2 and value[0] == "in":
            for item in value[1]:
                if item not in domain:
                    problems.append(f"{key} 取值非法 {item!r}")
        elif isinstance(value, list):
            return  # 比较算子，不查取值域
        elif value not in domain:
            problems.append(f"{key} 取值非法 {value!r}")

    for key, value in raw.get("requires", {}).items():
        check_enums(key, value)
    for key, value in raw.get("effects", {}).items():
        if not (isinstance(value, list) and len(value) == 2 and value[0] in ("+", "-")):
            check_enums(key, value)

    if problems:
        return None, problems
    try:
        validate_transition(sample_state, apply_effects(sample_state, effects))
    except Exception as exc:
        return None, [f"效果写坏了状态：{exc}"]

    clean = dict(raw)
    clean["effects"] = effects
    clean["requires"] = raw.get("requires", {})
    clean["tension"] = float(tension)
    clean["motive"] = int(raw.get("motive", 1))
    clean["cooldown"] = max(1, int(raw.get("cooldown", 1)))
    clean["ends"] = bool(raw.get("ends", False))
    clean["goal_tag"] = raw.get("goal_tag", "")
    # 溯源：回指失败就留空，绝不编一个 id 出来
    scene_id = raw.get("scene")
    clean["scene"] = scene_id if valid_ids is None or scene_id in valid_ids else None
    return clean, []


SAMPLE_STATE = {
    "clock": 5,
    "A.pos": "front", "A.goal": "serve", "A.trust": 2,
    "B.pos": "away", "B.goal": "wait", "B.trust": 1,
    "C.pos": "away", "C.goal": "wait", "C.trust": 1,
    "A.knows.key": False, "A.belief.lying": False, "A.knows.c": False,
    "world.key": "lost",
}


def compile_scenes(client: Client, scenes: list[dict], batch_size: int = 8,
                   model: str | None = None, verbose: bool = True,
                   checkpoint_path: str | None = None):
    accepted, rejected = [], []
    for start in range(0, len(scenes), batch_size):
        chunk = scenes[start:start + batch_size]
        day_label = f"day {chunk[0].get('day')}"
        try:
            payload = client.json(SYSTEM, build_user_message(chunk), model=model,
                                  max_tokens=3000)
        except LlmError as exc:
            if verbose:
                print(f"  ! {day_label} 失败：{exc}", flush=True)
            continue
        produced = payload.get("storylets", [])
        kept = 0
        valid_ids = {s["id"] for s in chunk}
        for raw in produced:
            clean, problems = check_storylet(raw, SAMPLE_STATE, valid_ids)
            if clean is None:
                rejected.append({"raw": raw, "problems": problems,
                                 "source": [s["id"] for s in chunk]})
            else:
                clean["source"] = [s["id"] for s in chunk]
                accepted.append(clean)
                kept += 1
        if verbose:
            print(f"  {day_label}: 收到 {len(produced)}，通过 {kept}，累计 {len(accepted)}",
                  flush=True)
        if checkpoint_path and kept:
            with open(checkpoint_path, "w", encoding="utf-8") as handle:
                json.dump({"storylets": accepted}, handle, ensure_ascii=False, indent=1)
        time.sleep(0.3)
    return accepted, rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="只编译前 N 个场面")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", default="data/canon_storylets.json")
    args = parser.parse_args()

    scenes = parse_canon()
    if args.limit:
        scenes = scenes[:args.limit]
    print(f"读入 {len(scenes)} 个场面，开始编译（模型 {args.model or 'CLAUDE_MODEL'}）")

    client = Client()
    accepted, rejected = compile_scenes(client, scenes, args.batch_size, args.model,
                                        checkpoint_path=args.out)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    payload = {"model": args.model or client.model, "source": "canon.ts",
               "scenes": len(scenes), "storylets": accepted,
               "rejected": rejected[:20]}
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)

    fams = {}
    for item in accepted:
        fams[item["family"]] = fams.get(item["family"], 0) + 1
    print(f"\n通过 {len(accepted)} 条，拒绝 {len(rejected)} 条 -> {args.out}")
    print("家族分布：", dict(sorted(fams.items(), key=lambda kv: -kv[1])))
    print(f"调用 {client.calls} 次，输入 {client.prompt_tokens} / 输出 {client.completion_tokens} tokens")
    for item in accepted[:5]:
        print(f"  [{item['family']}] {item['text']}  requires={item['requires']} "
              f"effects={item['effects']}")


if __name__ == "__main__":
    main()
