"""读引擎落下的决策日志，转成路由器能吃的 ``(状态, 候选, 玩家选择)``。

日志格式见 ``integrations/decision-log.ts``：每拍一行，记着**系统给了什么**、
**玩家真的做了什么**、**系统把输入解析成了哪个意图**。第三项就是标签。

这一步的价值在于标签的来源变了：之前 189 个标签是 canon 的场面顺序，
现在同一份日志里的标签是"玩家真的选了它"。代价是要有人真的去玩。

没有日志时，这里的每个函数都返回空——不会假装有数据。
"""

from __future__ import annotations

import argparse
import json
import os

from .features import GAME, encode_decision
from .gamedata import _as_dsl, frame_state

DEFAULT_BLOCKS = "data/fate_blocks.json"


def load_records(path: str) -> list[dict]:
    """读 JSONL。读不懂的行丢掉并计数，不让一条坏行毁掉整局。"""
    if not os.path.exists(path):
        return []
    records = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("v") == 1:
                records.append(record)
    return records


def _normalise(identifier: str | None) -> str | None:
    """``scene:bow`` 与 ``interlude:bow`` 是同一个块，日志里两种写法都会出现。"""
    if not identifier:
        return None
    if identifier.startswith("scene:"):
        return "interlude:" + identifier[6:]
    return identifier


def state_from(record: dict) -> dict:
    state = record.get("state") or {}
    return frame_state(GAME, int(state.get("chapter", 1)),
                       state.get("place") or "",
                       list(state.get("present") or []))


def to_decisions(records: list[dict], blocks: list[dict] | None = None,
                 min_candidates: int = 2, mode: str = "offered"):
    """逐条转成决策点。返回 (decisions, stats)。

    ``mode="offered"``：候选就是这一刻**展示给玩家的**选项。这是玩家模型，
    标签是"他按了哪个"。未识别成块的选项（线程问句、自由输入）单独统计，不塞进候选。

    ``mode="availability"``：候选是这一刻**所有满足条件的块**。这是导演模型，
    标签是"系统最后放了哪一个"。目标不在候选里时会被塞进去——但会计进 ``forced``。

    两种混在一起训练，正是之前那个 bug：模型被要求在"玩家没看到的选项"里做选择。
    """
    from .world import Storylet, check

    if blocks is None:
        blocks = load_blocks()
    library = [Storylet(id=b["id"], family=b["family"], text=b["text"],
                        requires=_as_dsl(b["requires"]), effects={},
                        motive=b["motive"], tension=b["tension"],
                        cooldown=b["cooldown"], scene="") for b in blocks]
    by_id = {s.id: s for s in library}

    stats = {"records": len(records), "mode": mode, "used": 0, "no_label": 0,
             "label_missing": 0, "inconsistent": 0, "free_input": 0, "forced": 0,
             "too_few": 0, "offered_total": 0, "unknown_offered": 0,
             "labels": {}, "candidate_sizes": [], "all_sizes": []}
    history, decisions = [], []

    for record in records:
        state = state_from(record)
        # 按了按钮 与 自己打字 是两种任务，不能混在一个候选集里评估。
        button = bool(record.get("choiceId"))
        normalised = [_normalise(item) for item in (record.get("offered") or [])]
        offered_blocks = [by_id[item] for item in normalised if item in by_id]
        stats["offered_total"] += len(normalised)
        stats["unknown_offered"] += sum(1 for item in normalised if item not in by_id)

        if mode == "offered":
            # 去重保序。Storylet 带 dict 字段，不可哈希，只能按 id 去重。
            seen, cands = set(), []
            for block in offered_blocks:
                if block.id not in seen:
                    seen.add(block.id)
                    cands.append(block)
        else:
            cands = [s for s in library if check(state, s.requires)[0]]
            known = {s.id for s in cands}
            for block in offered_blocks:
                if block.id not in known:
                    cands.append(block)
                    known.add(block.id)

        label = _normalise(record.get("resolved"))
        if not label:
            stats["no_label"] += 1
            history.append(None)
            continue
        if mode == "offered" and not button:
            # 自由输入的意图解析是另一个任务：没有展示集可比，单独统计
            stats["free_input"] += 1
            history.append(None)
            continue
        target = by_id.get(label)
        if target is None:
            stats["label_missing"] += 1
            history.append(None)
            continue
        if mode == "offered" and target.id not in {s.id for s in cands}:
            # 解析出的意图不在展示过的选项里——日志自相矛盾，不能拿来训练
            stats["inconsistent"] += 1
            history.append(None)
            continue
        if target.id not in {s.id for s in cands}:
            cands.append(target)          # canon 那套的同一策略，但这次计数
            stats["forced"] += 1
        stats["all_sizes"].append(len(cands))
        if len(cands) < min_candidates:
            stats["too_few"] += 1
            history.append(target)
            continue

        pick = cands.index(target)
        decision = encode_decision(state, cands, {}, [h for h in history if h], GAME)
        decision["y"] = pick
        decision["label"] = target.id
        decisions.append(decision)

        stats["used"] += 1
        stats["candidate_sizes"].append(len(cands))
        stats["labels"][target.id] = stats["labels"].get(target.id, 0) + 1
        history.append(target)

    return decisions, stats


def load_blocks(path: str = DEFAULT_BLOCKS) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["blocks"]


def report(stats: dict) -> str:
    sizes = stats["candidate_sizes"]
    coverage = (stats["offered_total"] - stats["unknown_offered"]) / stats["offered_total"] \
        if stats["offered_total"] else 0.0
    lines = [f"[{stats['mode']}] 日志 {stats['records']} 拍：可用 {stats['used']}，"
             f"无标签 {stats['no_label']}，标签不在库里 {stats['label_missing']}，"
             f"意图不在展示集 {stats['inconsistent']}，自由输入 {stats['free_input']}，"
             f"候选太少 {stats['too_few']}"
             + (f"，硬塞 {stats['forced']}" if stats["mode"] != "offered" else "")]
    if stats["offered_total"]:
        lines.append(f"选项可识别率 {coverage:.0%}"
                     f"（{stats['offered_total']} 个选项里 {stats['unknown_offered']} 个不在库里，"
                     f"多是线程问句或自由输入）")
    every = stats.get("all_sizes") or []
    if every:
        hist = {}
        for size in every:
            hist[size] = hist.get(size, 0) + 1
        spread = "，".join(f"{k} 个候选×{v}" for k, v in sorted(hist.items()))
        lines.append(f"候选分布：{spread}")
    if sizes:
        lines.append(f"平均候选 {sum(sizes) / len(sizes):.2f}，最大 {max(sizes)}")
        top = sorted(stats["labels"].items(), key=lambda kv: -kv[1])[:5]
        lines.append("最常被选：" + "、".join(f"{k}×{v}" for k, v in top))
    else:
        lines.append("没有可用的决策点——要么没有日志，要么候选太稀。")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", help="决策日志 jsonl（不填则只做格式说明）")
    parser.add_argument("--blocks", default=DEFAULT_BLOCKS)
    parser.add_argument("--mode", default="both",
                        choices=["offered", "availability", "both"],
                        help="offered=玩家模型；availability=导演模型；both=各出一份")
    parser.add_argument("--out", help="把决策点写成 jsonl 供训练使用（文件名会带 mode）")
    args = parser.parse_args()

    if not args.path:
        print("用法：python -m narrative.gamelog --path runtime/decisions/<session>.jsonl")
        print("日志由 integrations/decision-log.ts 产生；没有日志时没有标签，也就没有决策点。")
        return

    records = load_records(args.path)
    modes = ["offered", "availability"] if args.mode == "both" else [args.mode]
    for mode in modes:
        decisions, stats = to_decisions(records, load_blocks(args.blocks), mode=mode)
        print(report(stats))
        if args.out and decisions:
            target = args.out.replace(".jsonl", f".{mode}.jsonl")
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            with open(target, "w", encoding="utf-8") as handle:
                for decision in decisions:
                    handle.write(json.dumps(decision, ensure_ascii=False) + "\n")
            print(f"已写出 {len(decisions)} 个决策点 -> {target}")
        print()


if __name__ == "__main__":
    main()
