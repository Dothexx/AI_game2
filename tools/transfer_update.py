"""把「更新网络」从教学世界迁移到项目实盘数据上。

这是 Opus 提的第 2 条建议的验收实验，也是用户目标的直接问题：
**在 A 剧本上训练的网络，到 B 剧本还能用吗？**

两个世界：
* A = 便利店模拟器（300 集，约 2800 个状态转移）
* B = Fate/stay night canon（三条线，约 189 个状态转移）

两边的实体、地点、符号完全不同；事实层不发符号名，模型只看得到关系类型与取值，
所以"换名字"对它是不可见的——这是结构上的保证。真正要测的是**动态不同**能不能迁。
"""

import argparse
import random

import numpy as np

from narrative import canon_data, corpus, update


RENAME = {"A": "甲", "B": "乙", "C": "丙", "counter": "柜台", "front": "门口",
          "back": "后间", "phone": "电话", "away": "外", "serve": "招待",
          "help": "帮忙", "leave": "离开", "find": "寻找", "cover": "掩护",
          "wait": "等", "done": "完", "lost": "丢", "found": "找到"}


def rename_state(state, mapping=RENAME):
    """把状态里的角色名、地点名、目标名全换掉，结构完全不变。"""
    out = {}
    for key, value in state.items():
        head, _, tail = key.partition(".")
        head = mapping.get(head, head)
        tail = ".".join(mapping.get(part, part) for part in tail.split(".")) if tail else tail
        new_key = f"{head}.{tail}" if tail else head
        if isinstance(value, str):
            value = mapping.get(value, value)
        elif isinstance(value, list):
            value = [mapping.get(item, item) for item in value]
        out[new_key] = value
    return out


def shop_triples(episodes):
    out = []
    for episode in episodes:
        events = episode["events"]
        for index, event in enumerate(events):
            before = dict(event["state"], clock=event["clock"])
            if index + 1 < len(events):
                nxt = events[index + 1]
                after = dict(nxt["state"], clock=nxt["clock"])
            else:
                final = dict(episode.get("final") or {})
                after = dict(final, clock=final.get("clock", 0))
            out.append((before, after, event["text"]))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=300)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--shots", default="0,10,50")
    args = parser.parse_args()

    library = corpus.load_library("data/canon_storylets.json")
    tracks = canon_data.build_tracks(library)

    shop, _ = update.samples_from_triples(
        shop_triples(corpus.make_corpus(args.episodes)), ["A", "B", "C"])
    canon_triples = [triple for track in tracks for triple in track["triples"]]
    canon, canon_tables = update.samples_from_triples(canon_triples, ["A", "B", "C"])

    print(f"A 便利店：{len(shop)} 个转移样本")
    print(f"B canon ：{len(canon)} 个转移样本，符号表 "
          f"{ {k: len(v) for k, v in canon_tables.items()} }")
    changed_b = sum(1 for s in canon if any(op != 0 for op in s["ops"]))
    print(f"B 里有变化的样本 {changed_b}/{len(canon)}")

    rng = random.Random(0)
    order = list(range(len(canon)))
    rng.shuffle(order)
    n_shot_max = max(int(x) for x in args.shots.split(","))
    holdout = [canon[i] for i in order[n_shot_max:]]
    print(f"B 留出 {len(holdout)} 个用于评测\n")

    identity = update.identity_baseline(holdout)
    print(f"{'配置':<16}{'改动命中':>10}{'add-F1':>10}{'事实F1':>10}{'变化样本F1':>12}")

    def line(name, stats):
        print(f"{name:<16}{stats['change_acc']:>10.3f}{stats['add_f1']:>10.3f}"
              f"{stats['fact_f1']:>10.3f}{stats['fact_f1_changed']:>12.3f}")

    line("恒等基线", identity)

    # 对照实验：把 A 世界的角色、地点、目标全部改名，结构一点不动。
    # 事实层不发符号名，所以这一份对模型应当完全等价——如果不等价，说明泄漏了名字。
    renamed, _ = update.samples_from_triples(
        [(rename_state(b), rename_state(a), t) for b, a, t in
         shop_triples(corpus.make_corpus(args.episodes))],
        [RENAME["A"], RENAME["B"], RENAME["C"]])
    rng2 = random.Random(1)
    order2 = list(range(len(renamed)))
    rng2.shuffle(order2)
    renamed_hold = [renamed[i] for i in order2[:400]]

    params = update.init_params(seed=0)
    update.train_model(params, shop, shop[:200], epochs=args.epochs, lr=3e-3,
                       batch_size=64, seed=0, verbose=False)
    same_world = update.evaluate(params, shop[:400])
    renamed_eval = update.evaluate(params, renamed_hold)
    line("A 同世界", same_world)
    line("A→改名后的A", renamed_eval)
    print(f"{'':16}（改名后与同世界的差距："
          f"{same_world['change_acc'] - renamed_eval['change_acc']:+.3f}）\n")
    zero_shot = update.evaluate(params, holdout)
    line("A 训练·零样本", zero_shot)

    base = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in params.items()}
    for shots in (int(x) for x in args.shots.split(",")):
        if shots == 0:
            continue
        tuned = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in base.items()}
        update.train_model(tuned, [canon[i] for i in order[:shots]], holdout,
                           epochs=20, lr=2e-3, batch_size=min(16, shots), seed=0,
                           verbose=False)
        line(f"B 微调 {shots} 条", update.evaluate(tuned, holdout))

    ceiling = update.init_params(seed=0)
    update.train_model(ceiling, canon[: int(len(canon) * 0.8)]
                       if len(canon) > 20 else canon, holdout,
                       epochs=20, lr=3e-3, batch_size=16, seed=0, verbose=False)
    line("B 从头训练", update.evaluate(ceiling, holdout))


if __name__ == "__main__":
    main()
