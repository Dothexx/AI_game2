"""阈值扫描：add 头在不同阈值下的精确率/召回率。

端到端演示里出现"一句话加了七八条事实"的毛病，根因是阈值 0.5 偏低 +
链接特征把"提到谁"放得太重。这里把 P/R 曲线打出来，选一个能用的工作点。
"""

import numpy as np

from narrative import compositional, textvec, update

ALIASES = {key: list(value) for key, value in compositional.NAMES.items()}


def main():
    triples = compositional.episodes(300, seed=0)
    texts = [t for _, _, t, _, _, _, _ in triples]
    vector = textvec.TextVectorizer(dim=48, min_df=1).fit(texts)
    update.use_vectorizer(vector)

    samples, _ = update.samples_from_factsets(
        [(b, a, t, clock) for b, a, t, _, _, _, clock in triples], aliases=ALIASES)
    cut = int(len(samples) * 0.8)
    train, test = samples[:cut], samples[cut:]

    params = update.init_params(seed=0)
    update.train_model(params, train, train[:200], epochs=10, lr=3e-3,
                       batch_size=64, seed=0, verbose=False)

    batch = update._pad(test)
    out = update.forward(params, batch)
    prob = 1.0 / (1.0 + np.exp(-out["logits_add"]))
    label = batch["cand_label"] > 0
    print(f"测试候选 {len(prob)}，正例 {label.sum()}（{label.mean():.3%}）")
    print(f"{'阈值':>6}{'精确率':>9}{'召回率':>9}{'F1':>7}{'预测为真':>10}")
    best = (0.0, 0.5)
    for threshold in (0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9):
        pred = prob >= threshold
        tp = float((pred & label).sum())
        precision = tp / max(pred.sum(), 1)
        recall = tp / max(label.sum(), 1)
        f1 = 2 * precision * recall / max(precision + recall, 1e-9)
        print(f"{threshold:>6.2f}{precision:>9.3f}{recall:>9.3f}{f1:>7.3f}{pred.sum():>10d}")
        if f1 > best[0]:
            best = (f1, threshold)
    print(f"\n最佳工作点：阈值 {best[1]:.2f}，F1 {best[0]:.3f}")
    update.use_vectorizer(None)


if __name__ == "__main__":
    main()
