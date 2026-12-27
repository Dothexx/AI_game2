"""决定性的切分：**按故事块分组**，测试集里的整块事件训练时一个都没见过。

上一轮是"没见过的措辞"（同一块的 3–4 号说法），这一轮是"没见过的事件"。
这两件事的难度完全不同，而且后者才是"能不能用在新剧本上"的真正定义：

* 没见过的措辞 → 认得出是哪一拍就行；
* 没见过的事件 → 必须从文本推断"它会改变什么"，而不是认出它、然后背下效果。

如果分组切分崩了，说明现在学到的是后者里的"认+背"，不是"推"。
"""

import random

import numpy as np

from narrative import corpus, textvec, update


def collect(episodes):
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
            out.append((before, after, event["text"], event["chosen"],
                        event.get("variant", 0)))
    return out


def run_split(triples, train_idx, test_idx, tag, dim=48, seeds=3):
    train_texts = [triples[i][2] for i in train_idx]
    vector = textvec.TextVectorizer(dim=dim, min_df=1).fit(train_texts)
    update.use_vectorizer(vector)
    samples, _ = update.samples_from_triples(
        [(b, a, t) for b, a, t, _, _ in triples], ["A", "B", "C"],
        aliases=update.SHOP_ALIASES)
    train = [samples[i] for i in train_idx]
    test = [samples[i] for i in test_idx]

    train_beats = {triples[i][3] for i in train_idx}
    test_beats = {triples[i][3] for i in test_idx}
    unseen = test_beats - train_beats

    scores = []
    for seed in range(seeds):
        params = update.init_params(seed=seed)
        update.train_model(params, train, train[:150], epochs=12, lr=3e-3,
                           batch_size=64, seed=seed, verbose=False)
        stats = update.evaluate(params, test)
        scores.append((stats["change_acc"], stats["add_f1"],
                       stats["fact_f1"], stats["fact_f1_changed"]))
    mean = np.mean(scores, axis=0)
    print(f"{tag:<14}{len(train):>6}{len(test):>7}{len(unseen):>7}"
          f"{mean[0]:>10.3f}{mean[1]:>9.3f}{mean[2]:>9.3f}{mean[3]:>12.3f}")
    update.use_vectorizer(None)
    return mean


def main():
    triples = collect(corpus.make_corpus(400))
    beats = sorted({t[3] for t in triples})
    print(f"{len(triples)} 个转移，{len(beats)} 个故事块，"
          f"{len({t[2] for t in triples})} 种说法\n")

    print(f"{'切分':<14}{'训练':>6}{'测试':>7}{'未见块':>7}"
          f"{'改动命中':>10}{'add-F1':>9}{'事实F1':>9}{'变化样本F1':>12}")

    rng = random.Random(0)

    # A. 见过全部故事块，只留出新措辞（上一轮的口径）
    order = list(range(len(triples)))
    rng.shuffle(order)
    by_variant_train = [i for i in order if triples[i][4] <= 2]
    by_variant_test = [i for i in order if triples[i][4] >= 3]
    run_split(triples, by_variant_train, by_variant_test, "留出新措辞")

    # B. 整块留出：随机挑 20% 的故事块，它们的样本全进测试
    rng2 = random.Random(1)
    held = set(rng2.sample(beats, max(1, len(beats) // 5)))
    group_train = [i for i, t in enumerate(triples) if t[3] not in held]
    group_test = [i for i, t in enumerate(triples) if t[3] in held]
    run_split(triples, group_train, group_test, "整块留出")

    print(f"\n被整块留出的故事块：{'、'.join(sorted(held))}")

    # 天花板参照：如果测试块全在训练里（只是换措辞），上表第一行就是它。
    print("对照：第一行的测试块全部见过，第二行整块没见过。")


if __name__ == "__main__":
    main()
