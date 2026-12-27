"""离散人物图与 Storylet 路由实验。运行 python narrative_lab.py --help。"""

import argparse
import json
import random
from pathlib import Path


def rule(key, stage, conditions, effects, text, motive=1, family=None):
    return dict(id=key, stage=stage, conditions=conditions, effects=effects,
                text=text, motive=motive, family=family or key)


# 每条键都是已绑定实体的关系或属性。belief 属于角色，world 只供执行器读取。
RULES = [
    rule("ask", "choose", {"A.goal": "drink", "A.belief.location": "B",
         "A.near.B": True}, {"stage": "reply", "B.pending": True},
         "甲：能给我点水吗？", 3),
    rule("search", "choose", {"A.goal": "drink"}, {"stage": "inspect"},
         "甲决定先看看柜子。", 1),
    rule("go", "choose", {"A.belief.location": "cabinet"}, {"stage": "inspect"},
         "甲记得水在柜子里，走了过去。", 3),
    rule("tell", "reply", {"B.pending": True, "B.promise.C": False,
         "B.belief.location": "cabinet"}, {"B.pending": False,
         "A.belief.location": "cabinet", "stage": "inspect"},
         "乙：我把水放在柜子里了。", family="inform"),
    rule("point", "reply", {"B.pending": True, "B.promise.C": False,
         "B.belief.location": "cabinet"}, {"B.pending": False,
         "A.belief.location": "cabinet", "stage": "inspect"},
         "乙指了指柜门：水在里面。", family="inform"),
    rule("reserve", "reply", {"B.pending": True, "B.promise.C": True},
         {"B.pending": False, "A.knows.reserved": True, "stage": "done"},
         "乙：这瓶水我答应留给丙了。甲收回了请求。"),
    rule("inspect", "inspect", {}, {"stage": "take", "A.belief.location": "cabinet"},
         "甲打开柜子，亲眼看到了水瓶。"),
    rule("take", "take", {}, {"world.water.location": "A", "A.belief.location": "A",
         "stage": "drink"}, "甲拿起了水瓶。"),
    rule("drink", "drink", {}, {"A.thirst": "low", "A.goal": "fulfilled",
         "stage": "done"}, "甲喝下水，口渴缓解了。"),
]


def simulate(seen=False, promised=False, recent=None, seed=0):
    rng = random.Random(seed)
    state = {"stage": "choose", "A.goal": "drink", "A.thirst": "high",
             "A.near.B": True, "A.belief.location": "cabinet" if seen else "B",
             "B.belief.location": "cabinet", "B.promise.C": promised,
             "B.pending": False, "world.water.location": "cabinet"}
    history = {recent: 0} if recent else {}
    events = []
    while state["stage"] != "done":
        if len(events) >= 20:
            raise RuntimeError("事件数超限，请检查规则循环")
        candidates = []
        for item in RULES:
            if item["stage"] != state["stage"]:
                continue
            if all(state.get(k) == v for k, v in item["conditions"].items()):
                candidates.append(item)
        if not candidates:
            raise RuntimeError(f"无可用规则：{state}")
        # 人物动机优先。导演只在同一行动的表达方式之间使用播放历史。
        best = max(r["motive"] for r in candidates)
        families = sorted({r["family"] for r in candidates if r["motive"] == best})
        family = rng.choice(families)
        variants = [r for r in candidates if r["family"] == family and r["motive"] == best]
        oldest = min(history.get(r["id"], -1) for r in variants)
        chosen = rng.choice([r for r in variants if history.get(r["id"], -1) == oldest])
        effects = chosen["effects"].copy()
        line = chosen["text"]
        # 查验物品与取用物品需要世界事实。执行失败也生成可回放的事件。
        required = {"inspect": "cabinet", "take": "cabinet", "drink": "A"}
        key = chosen["id"]
        if key in required and state["world.water.location"] != required[key]:
            effects = {"stage": "done", "A.belief.location": "unknown"}
            line = "甲没找到水瓶，仍然口渴。"
        events.append(dict(before=state.copy(), candidates=[
            dict(id=r["id"], actor_inputs={k: state[k] for k in r["conditions"]},
                 motive=r["motive"], last_played=history.get(r["id"]))
            for r in candidates], selected=key, effects=effects, text=line))
        state.update(effects)
        history[key] = len(events)
    return dict(config=dict(seen=seen, promised=promised, recent=recent, seed=seed),
                events=events, final=state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seen", action="store_true", help="甲看见乙把水放进柜子")
    parser.add_argument("--promised", action="store_true", help="乙已答应把水留给丙")
    parser.add_argument("--recent", choices=["tell", "point"], help="最近播放的告知方式")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--log", type=Path, help="保存完整决策轨迹 JSON")
    parser.add_argument("--replay", type=Path, help="按记录参数重跑并核对轨迹")
    args = parser.parse_args()
    if args.replay:
        saved = json.loads(args.replay.read_text(encoding="utf-8"))
        run = simulate(**saved["config"])
        if run != saved:
            parser.exit(1, "回放与原轨迹不一致\n")
        print("回放一致")
    else:
        run = simulate(args.seen, args.promised, args.recent, args.seed)
    for event in run["events"]:
        choices = ", ".join(r["id"] for r in event["candidates"])
        print(f"[{choices}] → {event['selected']}  {event['text']}")
    if args.log:
        args.log.write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
