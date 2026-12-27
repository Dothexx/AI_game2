"""Opus 提的三个对照实验，一次跑完。

1. **角色互换**：同一状态下只把施事和受事对调，看预测的 diff 翻不翻。
   不翻就说明"谁对谁"根本不是从文本读出来的，"新组合 0.923"要重写。
2. **无文本下限**：每个切分都跑一遍"不给文本"，看多少分是白拿的。
3. **方向可辨性**：直接看 TF-IDF 向量本身，"A→C"与"C→A"两句有多像。
"""

import random

import numpy as np

from narrative import compositional, textvec, update


class ZeroText:
    def transform(self, texts):
        return np.zeros((len(texts), 16))


ALIASES = {key: list(value) for key, value in compositional.NAMES.items()}


def build(seed=0):
    triples = compositional.episodes(300, seed=seed)
    texts = [t for _, _, t, _, _, _, _ in triples]
    return triples, textvec.TextVectorizer(dim=48, min_df=1).fit(texts)


def train_on(triples, vector, aliases=ALIASES, epochs=10):
    update.use_vectorizer(vector)
    samples, _ = update.samples_from_factsets(
        [(b, a, t, clock) for b, a, t, _, _, _, clock in triples], aliases=aliases)
    params = update.init_params(seed=0)
    update.train_model(params, samples, samples[:200], epochs=epochs, lr=3e-3,
                       batch_size=64, seed=0, verbose=False)
    return params, samples


def direction_probe(params, vector, count=200):
    """同一状态，施事受事对调，看预测出的"新事实属于谁"跟不跟着翻。"""
    rng = random.Random(3)
    flips = stays = neither = 0
    for _ in range(count):
        state = compositional.initial(rng)
        verb = rng.choice(compositional.VERBS)
        item = rng.choice(compositional.ITEMS)
        text_forward = compositional.render(verb, "A", "B", item, rng)
        text_backward = compositional.render(verb, "B", "A", item, rng)

        update.use_vectorizer(vector)
        sample_a = update.sample_from_step(state, state, text_forward,
                                           {"entity": [], "place": [], "symbol": []},
                                           ALIASES)
        # 用同样的候选空间重建两次，保证可比
        sample_b = update.sample_from_step(state, state, text_backward,
                                           {"entity": [], "place": [], "symbol": []},
                                           ALIASES)
        add_a = np.array(sample_a["add"], dtype=float)
        pred_a = update.apply_prediction(sample_a, params)
        pred_b = update.apply_prediction(sample_b, params)

        subjects_a = {fact[0] for fact in pred_a}
        subjects_b = {fact[0] for fact in pred_b}
        a_slot, b_slot = state.slot("A"), state.slot("B")
        moved = (a_slot in subjects_a and b_slot in subjects_a
                 and a_slot in subjects_b and b_slot in subjects_b)
        if not moved:
            neither += 1
            continue
        # 比较"A 身上的事实"在两份预测里的占比变化
        share_a = sum(1 for f in pred_a if f[0] == a_slot) / max(len(pred_a), 1)
        share_b = sum(1 for f in pred_b if f[0] == a_slot) / max(len(pred_b), 1)
        if abs(share_a - share_b) > 0.15:
            flips += 1
        else:
            stays += 1
    return flips, stays, neither


def text_similarity(vector, count=50):
    rng = random.Random(4)
    cosines = []
    for _ in range(count):
        verb = rng.choice(compositional.VERBS)
        item = rng.choice(compositional.ITEMS)
        forward = compositional.render(verb, "A", "B", item, rng)
        backward = compositional.render(verb, "B", "A", item, rng)
        va, vb = vector.transform([forward, backward])
        cosines.append(float(va @ vb))
    return float(np.mean(cosines)), float(np.min(cosines))


def main():
    triples, vector = build()
    print(f"数据 {len(triples)} 条，词表 {len(vector.vocab)}\n")

    mean_cos, min_cos = text_similarity(vector)
    print(f"『A→B』与『B→A』文本向量余弦：均值 {mean_cos:.3f}，最小 {min_cos:.3f}")
    print("（如果接近 1，说明词袋看不出方向，模型只能靠别的通道猜）\n")

    print("=== 对照组 1：角色互换 ===")
    params, _ = train_on(triples, vector)
    flips, stays, neither = direction_probe(params, vector)
    total = flips + stays + neither
    print(f"预测跟着翻：{flips}/{total}（{flips / max(total, 1):.1%}）")
    print(f"预测不翻：  {stays}/{total}（{stays / max(total, 1):.1%}）")
    print(f"两次预测都不涉及这两个人：{neither}\n")

    print("=== 对照组 2：每个切分的无文本下限 ===")
    rng = random.Random(0)
    order = list(range(len(triples)))
    rng.shuffle(order)
    cut = int(len(order) * 0.8)
    held_pairs = {("A", "C"), ("C", "A")}
    combo_train = [i for i, t in enumerate(triples) if (t[4], t[5]) not in held_pairs]
    combo_test = [i for i, t in enumerate(triples) if (t[4], t[5]) in held_pairs]
    verb_train = [i for i, t in enumerate(triples) if t[3] != "betray"]
    verb_test = [i for i, t in enumerate(triples) if t[3] == "betray"]

    print(f"{'切分':<10}{'特征':<10}{'改动命中':>10}{'add-F1':>9}{'事实F1':>9}")
    for tag, train_idx, test_idx in (
            ("同分布", order[:cut], order[cut:]),
            ("新组合", combo_train, combo_test),
            ("新动词", verb_train, verb_test)):
        for name, vec in (("有文本", vector), ("无文本", ZeroText())):
            update.use_vectorizer(vec)
            samples, _ = update.samples_from_factsets(
                [(b, a, t, clock) for b, a, t, _, _, _, clock in triples], aliases=ALIASES)
            params = update.init_params(seed=0)
            update.train_model(params, [samples[i] for i in train_idx],
                               [samples[i] for i in train_idx][:200],
                               epochs=10, lr=3e-3, batch_size=64, seed=0,
                               verbose=False)
            stats = update.evaluate(params, [samples[i] for i in test_idx])
            print(f"{tag:<10}{name:<10}{stats['change_acc']:>10.3f}"
                  f"{stats['add_f1']:>9.3f}{stats['fact_f1']:>9.3f}")
    update.use_vectorizer(None)


if __name__ == "__main__":
    main()
