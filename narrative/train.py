"""训练与评测命令行。

    python -m narrative.train --episodes 800 --epochs 40 --out models/router.npz
    python -m narrative.train --demo

报告口径：只在**候选 ≥ 2** 的决策点上算准确率。候选唯一的点谁都能猜对，
算进去会把所有方法抬到 90% 以上，那种数字没有信息量。
另分出一档更硬的口径——**非 idle 候选 ≥ 2**，那才是真正要分辨的时刻。
"""

from __future__ import annotations

import argparse
import os
import random

import numpy as np

from . import corpus
from .features import D_CAND, D_ENT, D_GLOBAL
from .model import Adam, LinearRouter, Router, batch_from_decisions


# --------------------------------------------------------------- 基线策略

def scores_motive(d):
    """只看人物动机。"""
    return [c[0] for c in d["cands"]]


def scores_rule(d):
    """动机优先，同动机取最久未选（新颖度最大）。"""
    return [c[0] * 100.0 + c[3] for c in d["cands"]]


POLICIES = {"motive": scores_motive, "rule": scores_rule}


# ------------------------------------------------------------------ 评测

def group_rank(scores, starts, counts, target):
    preds, ranks = [], []
    for row, (start, count) in enumerate(zip(starts, counts)):
        seg = scores[start:start + count]
        order = np.argsort(-seg, kind="stable")
        preds.append(int(order[0]))
        ranks.append(int(np.where(order == target[row] - start)[0][0]) + 1)
    return np.array(preds), np.array(ranks)


def subset(decisions, hard: bool):
    out = []
    for d in decisions:
        n_real = sum(1 for c in d["meta"] if c["family"] != "idle")
        if not hard and len(d["cands"]) >= 2:
            out.append(d)
        elif hard and n_real >= 2:
            out.append(d)
    return out


def evaluate(decisions, scorer) -> dict:
    if not decisions:
        return {"n": 0, "top1": float("nan"), "mrr": float("nan")}
    batch = batch_from_decisions(decisions)
    preds, ranks = group_rank(scorer(batch), batch["starts"], batch["counts"], batch["target"])
    return {"n": len(decisions), "top1": float((ranks == 1).mean()),
            "mrr": float((1.0 / ranks).mean()),
            "chance": float(np.mean([1.0 / len(d["cands"]) for d in decisions]))}


def evaluate_policy(decisions, score_fn) -> dict:
    if not decisions:
        return {"n": 0, "top1": float("nan"), "mrr": float("nan")}
    ranks = []
    for d in decisions:
        order = np.argsort(-np.array(score_fn(d)), kind="stable")
        ranks.append(int(np.where(order == d["y"])[0][0]) + 1)
    ranks = np.array(ranks)
    return {"n": len(decisions), "top1": float((ranks == 1).mean()),
            "mrr": float((1.0 / ranks).mean())}


def evaluate_random(decisions, seed=7) -> float:
    rng = random.Random(seed)
    hits = sum(1 for d in decisions if rng.randrange(len(d["cands"])) == d["y"])
    return hits / max(len(decisions), 1)


# ------------------------------------------------------------------ 训练

def train_model(model, train_dp, val_dp, epochs, lr, batch_size, patience, seed, verbose):
    opt = Adam(model.params, lr=lr)
    rng = random.Random(seed)
    best = {"top1": -1.0, "epoch": -1, "params": None}

    for epoch in range(1, epochs + 1):
        rng.shuffle(train_dp)
        losses = []
        for i in range(0, len(train_dp), batch_size):
            batch = batch_from_decisions(train_dp[i:i + batch_size])
            loss, grads = model.loss_and_grads(batch)
            opt.step(grads)
            losses.append(loss)
        val = evaluate(val_dp, model.scores)
        if verbose:
            print(f"  epoch {epoch:3d}  loss {np.mean(losses):.4f}  "
                  f"val top1 {val['top1']:.4f}  val mrr {val['mrr']:.4f}")
        if val["top1"] > best["top1"]:
            best = {"top1": val["top1"], "epoch": epoch,
                    "params": {k: v.copy() for k, v in model.params.items()}}
        elif epoch - best["epoch"] >= patience:
            if verbose:
                print(f"  早停于 epoch {epoch}，最佳 epoch {best['epoch']}")
            break

    if best["params"] is not None:
        model.params = best["params"]
    return model, best


def build_splits(n_episodes: int, seed: int = 0, transcript_path: str | None = None,
                 library_path: str | None = None):
    world, initial = corpus.WORLD, None
    if library_path:
        world = corpus.load_library(library_path)
        initial = corpus.fate_initial
        print(f"使用编译库 {library_path}：{len(world)} 个 storylet（含兜底）")
    episodes = corpus.make_corpus(n_episodes, base_seed=seed * 100000 + 1000,
                                  world=world, initial=initial)

    # 先切分，再追加。之前是先追加再切分，于是编译出来的剧本总是落进测试集：
    # 改剧本会改测试成绩，却一个训练样本都没多。
    n = len(episodes)
    n_train, n_val = int(n * 0.7), int(n * 0.15)
    train, val, test = (episodes[:n_train], episodes[n_train:n_train + n_val],
                        episodes[n_train + n_val:])

    if transcript_path:
        with open(transcript_path, encoding="utf-8") as handle:
            text = handle.read()
        compiled = corpus.compile_transcript(text, world=world)
        print(f"剧本编译：{compiled['hits']} 命中 / {compiled['misses']} 未匹配")
        if compiled["decisions"]:
            compiled["id"] = f"transcript:{os.path.basename(transcript_path)}"
            train = train + [compiled]
            print(f"  并入训练集（{len(compiled['decisions'])} 个决策点），"
                  f"测试集不受影响")

    return train, val, test, world, initial


def _fmt(value, dash="—"):
    return dash if value is None or (isinstance(value, float) and np.isnan(value)) else f"{value:.4f}"


def report(net, linear, test_all, label):
    print(f"\n== {label} ==")
    for hard in (False, True):
        rows = subset(test_all, hard)
        if not rows:
            continue
        tag = "非 idle 候选 ≥ 2" if hard else "候选 ≥ 2"
        print(f"\n  [{tag}]  {len(rows)} 个决策点"
              f"，平均候选 {np.mean([len(d['cands']) for d in rows]):.2f}")
        print(f"  {'策略':<10}{'top-1':>9}{'MRR':>9}")
        up = evaluate_random(rows)
        print(f"  {'random':<10}{up:>9.4f}{'—':>9}")
        for name, fn in POLICIES.items():
            res = evaluate_policy(rows, fn)
            print(f"  {name:<10}{res['top1']:>9.4f}{res['mrr']:>9.4f}")
        if linear is not None:
            res = evaluate(rows, linear.scores)
            print(f"  {'linear':<10}{res['top1']:>9.4f}{res['mrr']:>9.4f}")
        res = evaluate(rows, net.scores)
        print(f"  {'network':<10}{res['top1']:>9.4f}{res['mrr']:>9.4f}")
        # 随机基线是「每个决策点 1/候选数」的均值，不是「1/平均候选数」。
        # 两者在候选规模参差时会差好几个点，而这个数字一直在被用来判断"模型有没有用"。
        chance = float(np.mean([1.0 / len(d["cands"]) for d in rows]))
        print(f"  {'chance':<10}{chance:>9.4f}")
    return rows


def demo(net, seed: int = 1, world=None, initial=None):
    episode = corpus.simulate_episode(seed, world=world or corpus.WORLD, initial=initial)
    print(f"\n=== 演示 ep{seed}：真值 / 规则 / 网络 ===")
    hits = {"rule": 0, "net": 0}
    total = 0
    for event, decision in zip(episode["events"], episode["decisions"]):
        if len(decision["cands"]) < 2:
            continue
        total += 1
        rule_pick = int(np.argmax(scores_rule(decision)))
        net_pick = int(np.argmax(net.probs(batch_from_decisions([decision]))[:len(decision["cands"])]))
        hits["rule"] += rule_pick == decision["y"]
        hits["net"] += net_pick == decision["y"]
        mark = "✓" if net_pick == decision["y"] else "·"
        print(f"  t={event['clock']:2d} 真值={decision['meta'][decision['y']]['id']:<11}"
              f" 规则={decision['meta'][rule_pick]['id']:<11}"
              f" 网络={decision['meta'][net_pick]['id']:<11}{mark}")
        print(f"        「{event['text']}」")
    print(f"  共 {total} 步：规则 {hits['rule']}/{total}，网络 {hits['net']}/{total}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=800)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--patience", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="models/router.npz")
    parser.add_argument("--transcript", help="额外的剧本文本，编译后并入训练")
    parser.add_argument("--library", help="编译器产出的 storylet 库 JSON（用原作场面训练）")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--model", default="models/router.npz")
    parser.add_argument("--no-linear", action="store_true", help="跳过线性消融")
    args = parser.parse_args()

    if args.demo:
        world, initial = corpus.WORLD, None
        if args.library:
            world, initial = corpus.load_library(args.library), corpus.fate_initial
            print(f"库：{args.library}，{len(world)} 个 storylet")
        demo(Router.load(args.model), world=world, initial=initial)
        return

    train_eps, val_eps, test_eps, world, initial = build_splits(
        args.episodes, args.seed, args.transcript, args.library)
    train_dp = [d for ep in train_eps for d in ep["decisions"]]
    val_dp = subset([d for ep in val_eps for d in ep["decisions"]], hard=False)
    test_all = [d for ep in test_eps for d in ep["decisions"]]
    print(f"训练 {len(train_dp)} 个决策点 / 验证 {len(val_dp)} / 测试 {len(test_all)}")

    print("\n[1/2] 训练线性消融")
    linear = None
    if not args.no_linear:
        linear = LinearRouter(D_ENT, D_GLOBAL, D_CAND, seed=args.seed)
        linear, _ = train_model(linear, train_dp, val_dp, args.epochs, args.lr,
                                args.batch_size, args.patience, args.seed, verbose=False)

    print("\n[2/2] 训练路由网络")
    net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=args.hidden, seed=args.seed)
    net, best = train_model(net, train_dp, val_dp, args.epochs, args.lr,
                            args.batch_size, args.patience, args.seed, verbose=True)
    print(f"\n最佳 val top1 {best['top1']:.4f} @ epoch {best['epoch']}")

    report(net, linear, test_all, "测试集")

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    net.save(args.out, extra={"episodes": args.episodes, "seed": args.seed,
                              "val_top1": best["top1"], "library": args.library or ""})
    print(f"\n模型已保存到 {args.out}")
    demo(net, world=world, initial=initial)


if __name__ == "__main__":
    main()
