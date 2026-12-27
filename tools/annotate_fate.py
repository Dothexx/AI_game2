"""用 LLM 给 interlude 场景标状态变化，并用双标注量它靠不靠得住。

    python tools/annotate_fate.py --limit 10 --model claude-sonnet-5-5
"""

import argparse
import json
import time

from narrative import annotate
from narrative.llm import Client, LlmError

SCENES = "data/interludes_draft_all.json"
OUT = "data/fate_labels.jsonl"

PLACES = {
    "warehouse": "卫宫宅仓库", "church": "冬木教会", "night_town": "冬木街头",
    "cavern": "地下空洞", "outside": "城外", "school_gate": "学校门口",
    "shirou_house": "卫宫宅", "shopping_street": "商店街", "riverside": "河岸",
    "forest": "森林",
}

TERMS = {
    "status": ["待命", "行动", "交谈", "观察", "战斗", "休息", "离场"],
    "motive": ["援助", "调查", "等待", "完成", "照料", "掩护", "撤离", "守护", "求胜", "试探"],
    "emotion": ["平静", "警惕", "焦虑", "愤怒", "悲伤", "安心", "惊讶", "坚定"],
    "health": ["正常", "轻伤", "重伤", "失能"],
    "energy": ["充沛", "一般", "疲惫", "耗尽"],
    "places": list(PLACES),
}


def starting_state(interlude: dict) -> dict:
    """按场景的 place/companion 拼一个规范起始状态。"""
    place = interlude.get("place") or "shirou_house"
    companion = interlude.get("companion") or "saber"
    people = {
        "shirou": {"place": place, "status": "观察", "motive": "调查",
                   "emotion": "平静", "health": "正常", "energy": "一般"},
        companion: {"place": place, "status": "交谈", "motive": "等待",
                    "emotion": "平静", "health": "正常", "energy": "一般"},
    }
    for other in ("saber", "rin", "lancer", "kotomine"):
        if other not in people:
            people[other] = {"place": "night_town" if other == "lancer" else "church",
                             "status": "待命", "motive": "等待",
                             "emotion": "平静", "health": "正常", "energy": "充沛"}
    return {"tick": 0, "people": people, "place": place, "present": ["shirou", companion],
            "chapter": 2, "terms": list(TERMS)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--out", default=OUT)
    parser.add_argument("--annotators", default="a,b,c",
                        help="要跑哪几个标注者，例如 a 或 a,c")
    parser.add_argument("--third", default="claude-opus-5-5",
                        help="第三个标注者用的模型，用来做三取二")
    args = parser.parse_args()

    client = Client(timeout=120)
    scenes = json.load(open(SCENES, encoding="utf-8"))["interludes"][: args.limit]
    print(f"{len(scenes)} 段场景，模型 {args.model}，双标注对照\n")

    rows = []
    start = time.time()
    for index, interlude in enumerate(scenes, 1):
        state = starting_state(interlude)
        text = interlude.get("scene", "")
        got = {}
        plan = [("a", args.model, "a"), ("b", args.model, "b"),
                ("c", args.third, "a")]
        wanted = {name.strip() for name in args.annotators.split(",") if name.strip()}
        for variant, model, prompt_variant in plan:
            if variant not in wanted:
                continue
            prompt = annotate.build_prompt(state, text, TERMS, prompt_variant)
            try:
                raw = client.complete(prompt, "", model=model, max_tokens=700,
                                      retries=1)
                parsed = annotate.parse(raw)
                got[variant] = annotate.validate(parsed.get("changes") or {},
                                                 state, TERMS)
            except (LlmError, ValueError, KeyError) as error:
                got[variant] = None
                print(f"  [{variant}] {interlude['id']} 失败：{error}")
        pairs = [("a", "b"), ("a", "c"), ("b", "c")]
        safe = {key: value for key, value in got.items() if value is not None}
        pair_scores = {f"{x}{y}": (annotate.agreement(got[x], got[y])
                                    if x in safe and y in safe
                                    else float("nan")) for x, y in pairs}
        agree = pair_scores.get("ab", float("nan"))
        a_count = sum(len(v) for v in (got.get("a") or {}).values())
        b_count = sum(len(v) for v in (got.get("b") or {}).values())
        c_count = sum(len(v) for v in (got.get("c") or {}).values())
        print(f"{index:>2}. {interlude['id']:<26} A{a_count}/B{b_count}/C{c_count}  "
              + " ".join(f"{k} {v:.0%}" for k, v in pair_scores.items() if v == v))
        rows.append({"id": interlude["id"], "place": interlude.get("place"),
                     "companion": interlude.get("companion"), "scene": text,
                     "state": state, "label_a": got.get("a"), "label_b": got.get("b"),
                     "label_c": got.get("c"), "agreement": agree,
                     "pairs": pair_scores})

    with open(args.out, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    valid = [row["agreement"] for row in rows if row["agreement"] == row["agreement"]]
    full = sum(1 for value in valid if value == 1.0)
    print(f"\n用时 {time.time() - start:.0f}s，成功双标 {len(valid)}/{len(rows)}")
    if valid:
        print(f"平均一致率 {sum(valid) / len(valid):.1%}，完全一致 {full}/{len(valid)}")
        for name in ("ab", "ac", "bc"):
            values = [r["pairs"][name] for r in rows if r["pairs"][name] == r["pairs"][name]]
            if values:
                print(f"  标注者 {name} 平均一致 {sum(values) / len(values):.1%}")
        print(f"有变化的场景 {sum(1 for r in rows if r['label_a'])}/{len(rows)}")
    print(f"→ {args.out}")


if __name__ == "__main__":
    main()
