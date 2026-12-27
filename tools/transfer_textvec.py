"""把更新网络的事件向量从 bigram 哈希换成 TF-IDF+SVD，并重跑迁移实验。

对照组：
1. 哈希（32 维，饱和，两两余弦 ~0.67）
2. TF-IDF+SVD（64 维，只在**源世界**拟合）

三处评测：
* 源世界内（A 留出）
* 跨世界零样本（A → canon）
* 向量本身的区分度（两两余弦均值）
"""

import argparse
import random

import numpy as np

from narrative import canon_data, corpus, textvec, update
from narrative.features import text_signature
from tools.transfer_update import shop_triples


def hash_matrix(texts):
    return np.array([text_signature(text, 32) for text in texts])


def report(name, params, samples):
    stats = update.evaluate(params, samples)
    print(f"  {name:<22}改动命中 {stats['change_acc']:.3f}  add-F1 {stats['add_f1']:.3f}  "
          f"事实F1 {stats['fact_f1']:.3f}  变化样本F1 {stats['fact_f1_changed']:.3f}")
    return stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=300)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--dim", type=int, default=64)
    args = parser.parse_args()

    library = corpus.load_library("data/canon_storylets.json")
    tracks = canon_data.build_tracks(library)
    a_triples = shop_triples(corpus.make_corpus(args.episodes))
    b_triples = [triple for track in tracks for triple in track["triples"]]

    a_texts = [text for _, _, text in a_triples]
    b_texts = [text for _, _, text in b_triples]
    print(f"A {len(a_texts)} 段文本，B {len(b_texts)} 段文本")

    # 只在 A 上拟合：迁移实验里编码器不该见过 B 的文本
    vector = textvec.TextVectorizer(dim=args.dim, min_df=2).fit(a_texts)
    print(f"词表 {len(vector.vocab)} 个 bigram，投影到 {vector.components.shape[0]} 维")

    a_vec, b_vec = vector.transform(a_texts), vector.transform(b_texts)
    print(f"两两余弦均值：哈希 {textvec.mean_pairwise_cosine(hash_matrix(a_texts)):.3f} → "
          f"TF-IDF+SVD {textvec.mean_pairwise_cosine(a_vec):.3f}")

    rng = random.Random(0)
    order = list(range(len(b_triples)))
    rng.shuffle(order)
    b_hold = [b_triples[i] for i in order[20:]]

    for tag, matrix in (("哈希", None), ("TF-IDF+SVD", vector)):
        update.use_vectorizer(matrix)
        a_samples, _ = update.samples_from_triples(a_triples, ["A", "B", "C"])
        b_samples, b_tables = update.samples_from_triples(b_triples, ["A", "B", "C"])
        hold = [b_samples[i] for i in order[20:]]

        params = update.init_params(seed=0)
        update.train_model(params, a_samples, a_samples[:200], epochs=args.epochs,
                           lr=3e-3, batch_size=64, seed=0, verbose=False)
        print(f"\n[{tag}] 事件维度 {params['We'].shape[0]}")
        report("A 留出", params, a_samples[:400])
        report("A→B 零样本", params, hold)
        tuned = {k: (v.copy() if isinstance(v, np.ndarray) else v)
                 for k, v in params.items()}
        update.train_model(tuned, b_samples[:50], hold, epochs=20, lr=2e-3,
                           batch_size=16, seed=0, verbose=False)
        report("A→B 微调 50", tuned, hold)

    update.use_vectorizer(None)
    vector.save("models/textvec.npz")
    print("\n向量模型已存 models/textvec.npz")


if __name__ == "__main__":
    main()
