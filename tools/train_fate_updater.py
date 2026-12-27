"""用采到的导演标注训练冬木专用更新网络，并量它和导演的一致率。

    python tools/train_fate_updater.py --files data/fate_turns.jsonl --holdout 0.25
"""

import argparse
import glob
import json

import numpy as np

from narrative import fate_state
from narrative.fate_beat import apply_changes
from narrative.textvec import TextVectorizer
from narrative.updater import Updater

ALIASES = {
    "shirou": ["士郎", "卫宫", "他"],
    "saber": ["Saber", "saber", "她"],
    "rin": ["凛", "远坂", "她"],
    "lancer": ["Lancer", "lancer", "枪兵", "他"],
    "kotomine": ["言峰", "绮礼", "神父"],
    # 地点槽位的名字是英文 id。不给中文别名时，候选一律走「句中没出现」那一列。
    "warehouse": ["卫宫宅仓库", "仓库"],
    "church": ["冬木教会", "教堂", "教会"],
    "night_town": ["冬木街头", "街头", "街上"],
    "school_gate": ["学校门口", "校门", "学校"],
    "shopping_street": ["商店街"],
    "riverside": ["河岸"],
    "forest": ["森林"],
    "cavern": ["地下空洞"],
    "shirou_house": ["卫宫宅"],
    "outside": ["城外"],
}


def load(files):
    records = []
    for path in files:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    row = json.loads(line)
                    row.setdefault("source", path)
                    records.append(row)
    return records


def resolved_after(record):
    """``people`` 是这一拍的增量。存盘里的 ``after`` 有时漏掉地点，按增量重放。"""
    if "people" in record:
        return apply_changes(record["before"], record.get("people") or {})
    return record["after"]


def triples_from(records):
    """保留未发生变化的样本，学习何时应该保持状态。"""
    out = []
    for record in records:
        before_state = record["before"]
        out.append((fate_state.from_demo(before_state), fate_state.from_demo(resolved_after(record)),
                    record["text"], int(before_state.get("tick", record.get("turn", 0)))))
    return out


def agreement(updater, records):
    """网络写回 vs 导演标注，逐键比较。"""
    ok = total = exact = ticks = 0
    for record in records:
        before = fate_state.from_demo(record["before"])
        gold = fate_state.from_demo(resolved_after(record))
        predicted, _ = updater.apply(before, record["text"], int(record["before"].get("tick", record.get("turn", 0))))
        left = {(predicted.slots[a], b, predicted.slots[c], d) for a,b,c,d in predicted.facts}
        right = {(gold.slots[a], b, gold.slots[c], d) for a,b,c,d in gold.facts}
        tick_ok = left == right
        exact += int(tick_ok)
        for key in left | right:
            total += 1
            ok += int((key in left) == (key in right))
        ticks += 1
    return {"keys": ok / max(total, 1), "ticks": exact / max(ticks, 1),
            "total": ticks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", nargs="+", default=["data/fate_turns*.jsonl"])
    parser.add_argument("--holdout", type=float, default=0.25)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--out", default="models/fate_updater")
    args = parser.parse_args()

    paths = [p for pattern in args.files for p in glob.glob(pattern)]
    records = load(paths)
    groups = {}
    for r in records:
        groups.setdefault((r["source"], r.get("chain", 0)), []).append(r)
    if len(groups) < 3 or not 0 < args.holdout < 1:
        parser.error("需要至少三条可追溯剧情链，且 holdout 必须在 0 与 1 之间；历史合并数据请先用 fate_movement_eval 恢复链编号")
    chains = list(groups.values())
    ntest = min(len(chains)-2, max(1, round(len(chains)*args.holdout)))
    train_rows = [r for chain in chains[:-ntest-1] for r in chain]
    val_rows = chains[-ntest-1]
    test_rows = [r for chain in chains[-ntest:] for r in chain]
    train = triples_from(train_rows)
    vector = TextVectorizer(dim=48,min_df=1).fit([r["text"] for r in train_rows])
    print(f"训练 {len(train_rows)} / 验证 {len(val_rows)} / 测试 {len(test_rows)} 拍")
    updater = Updater.train(train, aliases=ALIASES, vectorizer=vector,
                            epochs=args.epochs, lr=3e-3, seed=0, val_triples=triples_from(val_rows))
    updater.vectorizer = vector

    train_stats = agreement(updater, train_rows)
    test_stats = agreement(updater, test_rows)
    print(f"\n{'':<10}{'逐键一致':>10}{'整拍全对':>10}{'样本':>6}")
    print(f"{'训练段':<10}{train_stats['keys']:>10.1%}{train_stats['ticks']:>10.1%}"
          f"{train_stats['total']:>6}")
    print(f"{'留出段':<10}{test_stats['keys']:>10.1%}{test_stats['ticks']:>10.1%}"
          f"{test_stats['total']:>6}")

    updater.save(args.out)
    print(f"\n已存 {args.out}")


if __name__ == "__main__":
    main()
