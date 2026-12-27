"""诊断：文本表示到底卡在哪——是词表没覆盖，还是模型用不上。"""

import random

import numpy as np

from narrative import canon_data, corpus, textvec, update
from tools.transfer_update import shop_triples


def main():
    library = corpus.load_library("data/canon_storylets.json")
    tracks = canon_data.build_tracks(library)
    a_triples = shop_triples(corpus.make_corpus(300))
    b_triples = [t for track in tracks for t in track["triples"]]
    a_texts = [t for _, _, t in a_triples]
    b_texts = [t for _, _, t in b_triples]

    print(f"A 文本 {len(a_texts)} 段（去重 {len(set(a_texts))}）")
    print(f"B 文本 {len(b_texts)} 段（去重 {len(set(b_texts))}）")

    fitted_a = textvec.TextVectorizer(dim=64, min_df=2).fit(a_texts)
    print(f"只在 A 上拟合：词表 {len(fitted_a.vocab)} 个 bigram")

    def oov(texts, vector):
        hit = miss = 0
        for text in texts:
            for key in textvec._grams(text):
                if key in vector.vocab:
                    hit += 1
                else:
                    miss += 1
        return miss / max(hit + miss, 1)

    print(f"B 的 bigram 在 A 词表里的未登录率：{oov(b_texts, fitted_a):.1%}")
    vec_b = fitted_a.transform(b_texts)
    print(f"B 向量非零行占比：{(np.abs(vec_b).sum(1) > 0).mean():.1%}")

    union = textvec.TextVectorizer(dim=64, min_df=2).fit(a_texts + b_texts)
    print(f"在 A+B 上拟合：词表 {len(union.vocab)} 个 bigram，"
          f"未登录率 {oov(b_texts, union):.1%}")

    rng = random.Random(0)
    order = list(range(len(b_triples)))
    rng.shuffle(order)

    for tag, vector in (("只用A拟合", fitted_a), ("A+B 一起拟合", union)):
        update.use_vectorizer(vector)
        a_samples, _ = update.samples_from_triples(a_triples, ["A", "B", "C"])
        b_samples, _ = update.samples_from_triples(b_triples, ["A", "B", "C"])
        hold = [b_samples[i] for i in order[20:]]

        params = update.init_params(seed=0)
        update.train_model(params, a_samples, a_samples[:200], epochs=10, lr=3e-3,
                           batch_size=64, seed=0, verbose=False)
        stats = update.evaluate(params, hold)
        print(f"\n[{tag}] 维度 {params['We'].shape[0]}")
        print(f"  A→B 零样本：改动命中 {stats['change_acc']:.3f}  "
              f"事实F1 {stats['fact_f1']:.3f}")
        tuned = {k: (v.copy() if isinstance(v, np.ndarray) else v)
                 for k, v in params.items()}
        update.train_model(tuned, b_samples[:50], hold, epochs=20, lr=2e-3,
                           batch_size=16, seed=0, verbose=False)
        stats = update.evaluate(tuned, hold)
        print(f"  A→B 微调50：改动命中 {stats['change_acc']:.3f}  "
              f"事实F1 {stats['fact_f1']:.3f}")

    update.use_vectorizer(None)


if __name__ == "__main__":
    main()
