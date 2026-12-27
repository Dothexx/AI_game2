"""训练更新网络并与恒等基线对比。"""

import argparse
import time

import numpy as np

from narrative import corpus, update


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=300)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--dim", type=int, default=32)
    parser.add_argument("--hidden", type=int, default=48)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    start = time.time()
    episodes = corpus.make_corpus(args.episodes)
    samples, tables = update.build_dataset(episodes, ["A", "B", "C"])
    print(f"{args.episodes} 集 -> {len(samples)} 个状态转移样本，"
          f"符号表 { {k: len(v) for k, v in tables.items()} }")
    changed = sum(1 for s in samples if any(op != 0 for op in s["ops"]))
    adds = sum(sum(s["add"]) for s in samples)
    cands = sum(len(s["cands"]) for s in samples)
    print(f"有变化的样本 {changed}/{len(samples)}（{changed / len(samples):.0%}），"
          f"新增事实 {adds:.0f}/{cands}（{adds / cands:.2%}），用时 {time.time() - start:.1f}s")

    train, val, test = update.split(samples, seed=args.seed)
    print(f"训练 {len(train)} / 验证 {len(val)} / 测试 {len(test)}")

    identity = update.identity_baseline(test)
    params = update.init_params(seed=args.seed, dim=args.dim, hidden=args.hidden)
    untrained = update.evaluate(params, test)
    print(f"\n训练（dim {args.dim} / hidden {args.hidden}，{args.epochs} epoch）")
    update.train_model(params, train, val, epochs=args.epochs, lr=args.lr,
                       batch_size=args.batch_size, seed=args.seed)
    trained = update.evaluate(params, test)

    print(f"\n{'策略':<12}{'改动命中':>10}{'add-F1':>10}{'事实F1':>10}{'整状态':>10}")
    for name, stats in (("恒等", identity), ("未训练", untrained), ("训练后", trained)):
        print(f"{name:<12}{stats['change_acc']:>10.3f}{stats['add_f1']:>10.3f}"
              f"{stats['fact_f1']:>10.3f}{stats['exact']:>10.3f}"
              f"{stats['fact_f1_changed']:>12.3f}{stats['exact_changed']:>12.3f}")
    print(f"（最后两列只统计有变化的样本，共 {trained['n_changed']} 个）")

    np.savez("models/updater.npz", **{k: v for k, v in params.items()
                                      if isinstance(v, np.ndarray)})
    print("\n权重已存 models/updater.npz")


if __name__ == "__main__":
    main()
