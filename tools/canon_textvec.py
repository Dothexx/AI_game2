"""决定性实验：文本**有信息量**时，TF-IDF+SVD 到底有没有用。

前面所有跨世界实验都被一件事污染了：便利店世界的 2805 段文本只有 **16 种**，
任何文本编码器在那里都无事可做。这里改用 canon（161 种文本）内部切分。
"""

import random

import numpy as np

from narrative import canon_data, corpus, textvec, update


def main():
    library = corpus.load_library("data/canon_storylets.json")
    tracks = canon_data.build_tracks(library)
    triples = [t for track in tracks for t in track["triples"]]
    texts = [t for _, _, t in triples]
    print(f"canon {len(triples)} 个转移，{len(set(texts))} 种文本")

    order = list(range(len(triples)))
    results = {}
    for tag in ("哈希", "TF-IDF"):
        rng = random.Random(0)
        idx = list(order)
        rng.shuffle(idx)
        train_idx, hold_idx = idx[:150], idx[150:]

        vector = None
        if tag == "TF-IDF":
            # 只在训练段拟合，避免把留出文本的词表泄漏进来
            vector = textvec.TextVectorizer(dim=48, min_df=1).fit(
                [texts[i] for i in train_idx])
            print(f"训练段词表 {len(vector.vocab)} 个 bigram，投影 "
                  f"{vector.components.shape[0]} 维")
        update.use_vectorizer(vector)

        samples, _ = update.samples_from_triples(triples, ["A", "B", "C"])
        train = [samples[i] for i in train_idx]
        hold = [samples[i] for i in hold_idx]

        scores = []
        for seed in range(3):
            params = update.init_params(seed=seed)
            update.train_model(params, train, hold[:40], epochs=25, lr=3e-3,
                               batch_size=16, seed=seed, verbose=False)
            stats = update.evaluate(params, hold)
            scores.append((stats["change_acc"], stats["fact_f1"],
                           stats["fact_f1_changed"]))
        mean = np.mean(scores, axis=0)
        results[tag] = mean
        print(f"[{tag}] 维度 {update.event_dim():3d}  "
              f"改动命中 {mean[0]:.3f}  事实F1 {mean[1]:.3f}  变化样本F1 {mean[2]:.3f}")

    update.use_vectorizer(None)
    gain = results["TF-IDF"][0] - results["哈希"][0]
    print(f"\n文本特征带来的改动命中增益：{gain:+.3f}"
          f"（哈希 {results['哈希'][0]:.3f} → TF-IDF {results['TF-IDF'][0]:.3f}）")


if __name__ == "__main__":
    main()
