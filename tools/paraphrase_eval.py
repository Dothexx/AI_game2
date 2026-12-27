"""干净的文本实验：训练用 0-2 号说法，测试用**没见过**的 3-4 号说法。

三个条件 × 有/无实体链接：
* 零向量（对照：把文本完全拿掉，衡量措辞本身的信息量）
* 哈希 32 维（旧）
* TF-IDF+SVD（新，只在训练段拟合）

实体链接是每剧本一份别名表（`update.SHOP_ALIASES`），出现次数归一化后
作为每个槽位的存在感，喂给事实头与候选头。
"""

import random

import numpy as np

from narrative import corpus, textvec, update


class ZeroText:
    """把文本整个拿掉，用来量化"措辞本身值多少"。"""

    def transform(self, texts):
        return np.zeros((len(texts), 16))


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
            out.append((before, after, event["text"], event.get("variant", 0)))
    return out


def main():
    episodes = corpus.make_corpus(400)
    triples = collect(episodes)
    texts = [t for _, _, t, _ in triples]
    print(f"{len(triples)} 个转移，{len(set(texts))} 种不同说法")

    rng = random.Random(0)
    order = list(range(len(triples)))
    rng.shuffle(order)
    triples = [triples[i] for i in order]

    train_idx = [i for i, t in enumerate(triples) if t[3] <= 2]
    test_idx = [i for i, t in enumerate(triples) if t[3] >= 3]
    train_texts = {triples[i][2] for i in train_idx}
    test_texts = {triples[i][2] for i in test_idx}
    print(f"训练 {len(train_idx)} 条（{len(train_texts)} 种说法）"
          f" / 测试 {len(test_idx)} 条（{len(test_texts)} 种说法）")
    print(f"测试集里训练没见过的说法：{len(test_texts - train_texts)} / {len(test_texts)}\n")

    vectors = {
        "零文本": ZeroText(),
        "哈希": None,
        "TF-IDF": textvec.TextVectorizer(dim=48, min_df=1).fit(
            [triples[i][2] for i in train_idx]),
    }

    print(f"{'特征':<9}{'链接':<6}{'改动命中':>10}{'add-F1':>9}{'事实F1':>9}{'变化样本F1':>11}")
    for tag, vector in vectors.items():
        for linked in (False, True):
            update.use_vectorizer(vector)
            aliases = update.SHOP_ALIASES if linked else None
            samples, _ = update.samples_from_triples(
                [(b, a, t) for b, a, t, _ in triples], ["A", "B", "C"],
                aliases=aliases)
            train = [samples[i] for i in train_idx]
            test = [samples[i] for i in test_idx]

            scores = []
            for seed in range(3):
                params = update.init_params(seed=seed)
                update.train_model(params, train, train[:150], epochs=12, lr=3e-3,
                                   batch_size=64, seed=seed, verbose=False)
                stats = update.evaluate(params, test)
                scores.append((stats["change_acc"], stats["add_f1"],
                               stats["fact_f1"], stats["fact_f1_changed"]))
            mean = np.mean(scores, axis=0)
            print(f"{tag:<9}{'有' if linked else '无':<6}{mean[0]:>10.3f}"
                  f"{mean[1]:>9.3f}{mean[2]:>9.3f}{mean[3]:>11.3f}")

    update.use_vectorizer(None)


if __name__ == "__main__":
    main()
