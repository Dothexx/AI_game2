"""把更新网络真的放进循环里跑，量它离"能当引擎用"还有多远。

做法：用 `play_server.Game`（状态由网络写回），同时并行跑一份"剧本写回"的参考状态。
每一拍比对两件事：

1. 网络这一拍写的结果，和剧本效果逐键是否一致；
2. 网络驱动到现在，整个状态已经和剧本差了几条。

第 2 条是关键：状态是喂给下一拍的，一次错会滚下去。
"""

import copy

import play_server as ps
from narrative import corpus
from narrative.world import apply_effects


def run(seed: int, ticks: int, updater):
    game = ps.Game(seed, updater)
    gold = copy.deepcopy(game.state)
    rows_ok = rows_all = 0
    exact_ticks = tick_count = 0
    drift = []
    missed = extra = 0          # 剧本改了但网络没改 / 网络改了但剧本没改
    while tick_count < ticks and not game.ended:
        try:
            game.step(None, auto=True)
        except ValueError:
            break
        entry = game.log[-1]
        gold = apply_effects(gold, corpus.BY_ID[entry["id"]].effects)
        rows = entry["rows"]
        rows_ok += sum(1 for row in rows if row["ok"])
        rows_all += len(rows)
        exact_ticks += int(bool(rows) and all(row["ok"] for row in rows))
        for row in rows:
            if not row["ok"]:
                if row["script"] != row["before"] and row["after"] == row["before"]:
                    missed += 1
                elif row["script"] == row["before"] and row["after"] != row["before"]:
                    extra += 1
        keys = (set(gold) | set(game.state)) - {"clock"}
        drift.append(sum(1 for key in keys if gold.get(key) != game.state.get(key)))
        tick_count += 1
    return {"ticks": tick_count, "rows_ok": rows_ok, "rows_all": rows_all,
            "exact": exact_ticks, "drift": drift, "missed": missed, "extra": extra}


def main():
    updater = ps.Updater.load(ps.MODEL)
    print(f"模型 {ps.MODEL}\n")
    print(f"{'种子':>4}{'拍数':>5}{'逐键一致':>10}{'整拍全对':>10}{'漏改':>6}{'多改':>6}"
          f"{'末拍状态差异':>13}")
    totals = {"rows_ok": 0, "rows_all": 0, "exact": 0, "ticks": 0, "drift": []}
    for seed in (0, 1, 2, 3, 4):
        stats = run(seed, 40, updater)
        rate = stats["rows_ok"] / max(stats["rows_all"], 1)
        exact = stats["exact"] / max(stats["ticks"], 1)
        last = stats["drift"][-1] if stats["drift"] else 0
        print(f"{seed:>4}{stats['ticks']:>5}{rate:>10.1%}{exact:>10.1%}"
              f"{stats['missed']:>6}{stats['extra']:>6}{last:>13}")
        totals["rows_ok"] += stats["rows_ok"]
        totals["rows_all"] += stats["rows_all"]
        totals["exact"] += stats["exact"]
        totals["ticks"] += stats["ticks"]
        totals["drift"].extend(stats["drift"])

    print(f"\n合计：逐键一致 {totals['rows_ok'] / max(totals['rows_all'], 1):.1%}"
          f"（{totals['rows_ok']}/{totals['rows_all']}），"
          f"整拍全对 {totals['exact'] / max(totals['ticks'], 1):.1%}"
          f"（{totals['exact']}/{totals['ticks']}）")
    drift = totals["drift"]
    if drift:
        head = sum(drift[:10]) / 10
        tail = sum(drift[-10:]) / 10
        print(f"状态漂移：前 10 拍平均 {head:.1f} 条，后 10 拍平均 {tail:.1f} 条（条数越大越跑偏）")


if __name__ == "__main__":
    main()
