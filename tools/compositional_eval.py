"""组合式世界上的三种切分：同分布 / 新组合 / 新动词。

* 同分布：随机切分，动词和组合都见过
* **新组合**：某些 (施事, 受事) 组合整体留出——动词见过，但这对人没见过
* 新动词：整个动作留出——理论上做不到，用来当反例

"新组合能用"就是"换一个剧本还能用"的最小形式：新的角色搭配、同样的动作词汇。
"""

import random

import numpy as np

from narrative import compositional, textvec, update

ALIASES = {key: list(value) for key, value in compositional.NAMES.items()}
ALIASES["A"] += ["他"]
ALIASES["B"] += ["她"]


def evaluate_split(triples, train_idx, test_idx, tag, seeds=2):
    train_texts = [triples[i][2] for i in train_idx]
    vector = textvec.TextVectorizer(dim=48, min_df=1).fit(train_texts)
    update.use_vectorizer(vector)

    pairs = [(b, a, t, clock) for b, a, t, _, _, _, clock in triples]
    samples, _ = update.samples_from_factsets(pairs, aliases=ALIASES)
    train = [samples[i] for i in train_idx]
    test = [samples[i] for i in test_idx]

    scores = []
    for seed in range(seeds):
        params = update.init_params(seed=seed)
        update.train_model(params, train, train[:200], epochs=10, lr=3e-3,
                           batch_size=64, seed=seed, verbose=False)
        stats = update.evaluate(params, test)
        scores.append((stats["change_acc"], stats["add_f1"],
                       stats["fact_f1"], stats["fact_f1_changed"]))
    mean = np.mean(scores, axis=0)
    print(f"{tag:<12}{len(train):>6}{len(test):>7}{mean[0]:>10.3f}{mean[1]:>9.3f}"
          f"{mean[2]:>9.3f}{mean[3]:>12.3f}")
    update.use_vectorizer(None)
    return mean


def main():
    triples = compositional.episodes(300, seed=0)
    print(f"{len(triples)} 个事件样本，{len(compositional.VERBS)} 个动作，"
          f"{len(set(t[2] for t in triples))} 种措辞\n")
    print(f"{'切分':<12}{'训练':>6}{'测试':>7}{'改动命中':>10}{'add-F1':>9}"
          f"{'事实F1':>9}{'变化样本F1':>12}")

    rng = random.Random(0)
    order = list(range(len(triples)))
    rng.shuffle(order)
    cut = int(len(order) * 0.8)

    evaluate_split(triples, order[:cut], order[cut:], "同分布")

    # 新组合：把 (A,C) 与 (C,A) 这两种搭配整体留出
    held_pairs = {("A", "C"), ("C", "A")}
    combo_train = [i for i, t in enumerate(triples) if (t[4], t[5]) not in held_pairs]
    combo_test = [i for i, t in enumerate(triples) if (t[4], t[5]) in held_pairs]
    print(f"  （留出的搭配：A→C、C→A，占 {len(combo_test)}/{len(triples)}）")
    evaluate_split(triples, combo_train, combo_test, "新组合")

    # 新动词：整个 betray 留出
    verb_train = [i for i, t in enumerate(triples) if t[3] != "betray"]
    verb_test = [i for i, t in enumerate(triples) if t[3] == "betray"]
    print(f"  （留出的动作：betray，占 {len(verb_test)}/{len(triples)}）")
    evaluate_split(triples, verb_train, verb_test, "新动词")


if __name__ == "__main__":
    main()
