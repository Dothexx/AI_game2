"""留一条线做测试：合成数据预训练 → 真标签微调 → 在没见过的线上评测。

为什么是这个协议，而不是直接拿 canon 训练：
canon 三条线加起来只有约 170 个决策点。拿它从零训练等于背答案；
留一条线出去，才看得出模型学到的是"叙事推进的一般规律"还是"这条线的时间表"。
"""

from __future__ import annotations

import argparse
import random

import numpy as np

from . import corpus, train as train_mod
from .canon_data import ROUTES, build_tracks
from .features import D_CAND, D_ENT, D_GLOBAL
from .model import Adam, LinearRouter, Router, batch_from_decisions


def train_epochs(net: Router, decisions: list, epochs: int, lr: float,
                 batch_size: int = 64, seed: int = 0) -> Router:
    opt = Adam(net.params, lr=lr)
    rng = random.Random(seed)
    for epoch in range(epochs):
        rng.shuffle(decisions)
        for start in range(0, len(decisions), batch_size):
            batch = batch_from_decisions(decisions[start:start + batch_size])
            _, grads = net.loss_and_grads(batch)
            opt.step(grads)
    return net


def copy_params(net: Router) -> dict:
    return {key: value.copy() for key, value in net.params.items()}


def ambiguity(decisions: list) -> float:
    """特征完全相同的候选有多少？它给出这套特征下的 top-1 上限。

    如果一步里有 3 个候选的特征向量一模一样，任何模型最多只能猜中 1/3。
    """
    total = 0.0
    for decision in decisions:
        keys = [tuple(vec) for vec in decision["cands"]]
        twins = sum(1 for key in keys if key == keys[decision["y"]])
        total += 1.0 / max(twins, 1)
    return total / max(len(decisions), 1)


def run(library_path: str, episodes: int, epochs: int, finetune_epochs: int,
        lr: float, finetune_lr: float, seed: int = 0, seed_runs: int = 1):
    library = corpus.load_library(library_path)
    tracks = build_tracks(library)
    by_route = {track["route"]: track for track in tracks}

    print("真标签分布：")
    for route in ROUTES:
        sizes = [len(d["cands"]) for d in by_route[route]["decisions"]]
        print(f"  {route}: {len(sizes)} 步，平均候选 {np.mean(sizes):.2f}"
              f"，强制入候选 {by_route[route]['forced']} 次"
              f"，跳过 {len(by_route[route]['skipped'])} 场"
              f"，特征上限 {ambiguity(by_route[route]['decisions']):.3f}")

    synthetic = corpus.make_corpus(episodes, base_seed=7000, world=library,
                                   initial=corpus.fate_initial)
    syn_dp = [d for ep in synthetic for d in ep["decisions"]]
    base = Router(D_ENT, D_GLOBAL, D_CAND, hidden=64, seed=seed)
    print(f"\n用合成数据预训练 {len(syn_dp)} 个决策点 × {epochs} epoch")
    train_epochs(base, syn_dp, epochs, lr, batch_size=256, seed=seed)
    base_params = copy_params(base)

    # 同协议下的线性基线。之前只在合成测试集上量过线性，
    # 从没在真标签上量过——于是"网络输给线性"这个说法一直没有依据。
    linear = LinearRouter(D_ENT, D_GLOBAL, D_CAND, seed=seed)
    train_epochs(linear, syn_dp, epochs, lr, batch_size=256, seed=seed)
    linear_params = dict(linear.params)

    print(f"\n{'fold':<6}{'策略':<10}{'top-1':>9}{'MRR':>9}{'n':>6}")
    rows = []
    for held_out in ROUTES:
        test = by_route[held_out]["decisions"]
        canon_train = [d for route in ROUTES if route != held_out
                       for d in by_route[route]["decisions"]]

        rule = train_mod.evaluate_policy(test, train_mod.scores_rule)
        tuned_top1, tuned_mrr, zero_top1, zero_mrr = [], [], [], []
        lin_top1, lin_mrr = [], []
        last_tuned = last_zero = None
        for run_seed in range(seed_runs):
            tuned = Router(D_ENT, D_GLOBAL, D_CAND, hidden=64, seed=seed)
            tuned.params = {k: v.copy() for k, v in base_params.items()}
            train_epochs(tuned, canon_train, finetune_epochs, finetune_lr,
                         batch_size=16, seed=run_seed)
            res = train_mod.evaluate(test, tuned.scores)
            tuned_top1.append(res["top1"])
            tuned_mrr.append(res["mrr"])
            last_tuned = tuned

            lin = LinearRouter(D_ENT, D_GLOBAL, D_CAND, seed=seed)
            lin.params = {k: v.copy() for k, v in linear_params.items()}
            train_epochs(lin, canon_train, finetune_epochs, finetune_lr,
                         batch_size=16, seed=run_seed)
            res = train_mod.evaluate(test, lin.scores)
            lin_top1.append(res["top1"])
            lin_mrr.append(res["mrr"])

            zero = Router(D_ENT, D_GLOBAL, D_CAND, hidden=64, seed=seed)
            zero.params = {k: v.copy() for k, v in base_params.items()}
            res = train_mod.evaluate(test, zero.scores)
            zero_top1.append(res["top1"])
            zero_mrr.append(res["mrr"])
            last_zero = zero

        def line(name, top1, mrr, n):
            return (f"{held_out:<6}{name:<8}{np.mean(top1):>9.4f}{np.mean(mrr):>9.4f}{n:>6}"
                    f"   ±{np.std(top1):.4f}")

        print(line("规则", [rule["top1"]], [rule["mrr"]], rule["n"]))
        print(line("合成", zero_top1, zero_mrr, len(test)))
        print(line("合成+微调", tuned_top1, tuned_mrr, len(test)))
        print(line("线性+微调", lin_top1, lin_mrr, len(test)))

        clean = [d for d in test if not d.get("forced")]
        if clean:
            rule_c = train_mod.evaluate_policy(clean, train_mod.scores_rule)
            zero_c = train_mod.evaluate(clean, last_zero.scores)
            tuned_c = train_mod.evaluate(clean, last_tuned.scores)
            print(f"{'':<6}{'（条件自洽子集）':<8}")
            for name, res in (("规则", rule_c), ("合成", zero_c), ("合成+微调", tuned_c)):
                print(f"{held_out:<6}{name:<8}{res['top1']:>9.4f}{res['mrr']:>9.4f}{res['n']:>6}")
        rows.append((held_out, rule["top1"], float(np.mean(zero_top1)),
                     float(np.mean(tuned_top1)), float(np.mean(lin_top1))))
        print()

    print("汇总（top-1）")
    print(f"  {'规则':<10}{np.mean([r[1] for r in rows]):.4f}")
    print(f"  {'合成':<10}{np.mean([r[2] for r in rows]):.4f}")
    print(f"  {'合成+微调':<10}{np.mean([r[3] for r in rows]):.4f}")
    print(f"  {'线性+微调':<10}{np.mean([r[4] for r in rows]):.4f}")
    print(f"  {'chance':<10}"
          f"{np.mean([1 / np.mean([len(d['cands']) for d in by_route[r]['decisions']]) for r in ROUTES]):.4f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", default="data/canon_storylets.json")
    parser.add_argument("--episodes", type=int, default=400)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--finetune-epochs", type=int, default=40)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--finetune-lr", type=float, default=1e-3)
    parser.add_argument("--seed-runs", type=int, default=1,
                        help="重复微调几次，用均值±标准差判断差异是否在噪声里")
    args = parser.parse_args()
    run(args.library, args.episodes, args.epochs, args.finetune_epochs,
        args.lr, args.finetune_lr, seed_runs=args.seed_runs)


if __name__ == "__main__":
    main()
