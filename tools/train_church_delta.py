"""训练教会章整回合更新网络。只读训练集。

权重是现有 Updater 的 params.npz。这个仓库没有 torch，也不写 weights.pt。
"""

import hashlib
import json
import random
from pathlib import Path

import numpy as np

from narrative import fate_state, update
from narrative.facts import KINDS, RELATIONS
from narrative.textvec import TextVectorizer
from narrative.updater import Updater
from train_fate_updater import ALIASES

ROOT = Path(__file__).resolve().parents[1]
TRAIN_PATH = ROOT / "data" / "church_delta" / "train.jsonl"
OUT = ROOT / "models" / "church_delta_v1"

# 写死。不接受命令行覆盖，也不拿留出集来改。
SEED = 20250
# 80 轮损失还在直线下降。400 轮记住了 5/11，损失仍在降。加长到能记住这 11 句，仍不看留出集。
EPOCHS = 1200
LR = 3e-4


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def load_rows(path: Path) -> list:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def strip_choice(state: dict) -> dict:
    state = dict(state)
    state.pop("choice", None)
    return state


def triples_from(rows: list) -> list:
    out = []
    for row in rows:
        before = strip_choice(row["before"])
        after = strip_choice(row["after"])
        out.append((fate_state.from_demo(before), fate_state.from_demo(after),
                    row["text"], int(before["tick"])))
    return out


def predict_after(updater, before: dict, text: str) -> dict:
    before = strip_choice(before)
    tick = int(before["tick"])
    after, _ = updater.apply(fate_state.from_demo(before), text, tick)
    return fate_state.to_demo(after, before)


def story_mismatch(pred: dict, gold: dict) -> list:
    """地点、好感、见闻、约定、契约、结束、事件。事件按输出顺序比，不排序。"""
    bad = []
    pred_people = pred.get("people") or {}
    gold_people = gold.get("people") or {}
    for who in sorted(set(pred_people) | set(gold_people)):
        for key in ("place", "affinity"):
            left = (pred_people.get(who) or {}).get(key)
            right = (gold_people.get(who) or {}).get(key)
            if key == "affinity":
                left = 0 if left is None else left
                right = 0 if right is None else right
            if left != right:
                bad.append({"path": f"people.{who}.{key}", "pred": left, "gold": right})
    pred_know = pred.get("knowledge") or {}
    gold_know = gold.get("knowledge") or {}
    for who in sorted(set(pred_know) | set(gold_know)):
        left = list(pred_know.get(who) or [])
        right = list(gold_know.get(who) or [])
        if left != right:
            bad.append({"path": f"knowledge.{who}", "pred": left, "gold": right})
    for key in ("promise", "contract", "ended"):
        left, right = pred.get(key), gold.get(key)
        if key in ("contract", "ended"):
            left, right = bool(left), bool(right)
        if left != right:
            bad.append({"path": key, "pred": left, "gold": right})
    left_events = list(pred.get("events") or [])
    right_events = list(gold.get("events") or [])
    if left_events != right_events:
        bad.append({"path": "events", "pred": left_events, "gold": right_events})
    return bad


def _samples(updater, triples: list) -> list:
    samples, _ = update.samples_from_factsets(
        triples, updater.tables, updater.aliases, updater.closed, updater.relations)
    if updater.params.get("full_event"):
        for sample in samples:
            sample["full_event"] = True
    update.use_vectorizer(updater.vectorizer)
    return samples


def edge_scores(updater, triples: list) -> tuple:
    """每个 (关系, 对象) 上分数最高的那条，记下它是不是金标。只用于训练集标定。"""
    samples = _samples(updater, triples)
    positive, negative = [], []
    for sample in samples:
        batch = update._pad([sample])
        out = update.forward(updater.params, batch)
        logits = out["logits_add"]
        probs = 1.0 / (1.0 + np.exp(-logits)) if len(logits) else logits
        buckets = {}
        for row, triple in enumerate(sample["cands"]):
            if KINDS[RELATIONS[triple[1]]][2]:
                continue
            buckets.setdefault((triple[1], triple[2]), []).append(row)
        for rows in buckets.values():
            best = max(rows, key=lambda row: float(probs[row]))
            bucket = positive if sample["add"][best] > 0 else negative
            bucket.append(float(probs[best]))
    return positive, negative


def pick_threshold(positive: list, negative: list) -> float:
    """11 条样本撑不起 0.95 的置信下界，那条规则会把阈值冻成 1，事件一条也写不出。

    这里只在训练集上取正负例的中点。分不开就放在最低正例上，保证该写的边写得出来。
    """
    if not positive:
        return 1.0
    floor = min(positive)
    if not negative or max(negative) < floor:
        ceiling = max(negative) if negative else 0.0
        return float(ceiling + floor) / 2.0
    return float(floor)


def functional_logits(updater, triples: list) -> tuple:
    """函数性关系上，每组最高分以及它是不是该写的对象。只用于训练集上的 move_margin。"""
    samples = _samples(updater, triples)
    true_logits, false_logits = [], []
    for sample in samples:
        batch = update._pad([sample])
        logits = update.forward(updater.params, batch)["logits_add"]
        groups = {}
        for row, triple in enumerate(sample["cands"]):
            if not KINDS[RELATIONS[triple[1]]][2]:
                continue
            groups.setdefault((triple[0], triple[1]), []).append(row)
        for rows in groups.values():
            best = max(rows, key=lambda row: float(logits[row]))
            bucket = true_logits if sample["add"][best] > 0 else false_logits
            bucket.append(float(logits[best]))
    return true_logits, false_logits


def pick_margin(true_logits: list, false_logits: list) -> float:
    """不变项的分数是 0。分得开时取中点；分不开就留 0，避免把真移动一并掐掉。"""
    if not true_logits:
        return 0.0
    floor = min(true_logits)
    ceiling = max(false_logits) if false_logits else 0.0
    if ceiling < floor:
        return float(ceiling + floor) / 2.0
    return 0.0


def main():
    # 网络是 numpy。种子进 random、numpy，以及 Updater.train 里的 Generator。没有 torch。
    random.seed(SEED)
    np.random.seed(SEED)
    rows = load_rows(TRAIN_PATH)
    triples = triples_from(rows)
    # 与既有训练相同的字符编码器，只在这 11 句上拟合。哈希 bigram 分不开这些短指令。
    vector = TextVectorizer(dim=48, min_df=1).fit([row["text"] for row in rows])
    # 玩家指令是第一人称。别名表本身不改，只在这份教会模型里把「我」指到士郎。
    aliases = {name: list(words) for name, words in ALIASES.items()}
    aliases["shirou"] = aliases["shirou"] + ["我"]
    # train_model 会把验证集上最好的一轮写回去。分数严格递增，留下的就是最后一轮。
    step = {"n": 0}

    def last_epoch(_params):
        step["n"] += 1
        return (step["n"],)

    updater = Updater.train(
        triples, aliases=aliases, vectorizer=vector, epochs=EPOCHS, lr=LR,
        seed=SEED, verbose=True, rank=last_epoch, full_event=True)
    updater.params["multi_scope"] = "edge"
    updater.params["full_event"] = True
    positive, negative = edge_scores(updater, triples)
    updater.params["add_threshold"] = pick_threshold(positive, negative)
    true_logits, false_logits = functional_logits(updater, triples)
    updater.params["move_margin"] = pick_margin(true_logits, false_logits)
    misses = []
    exact = 0
    for row in rows:
        pred = predict_after(updater, row["before"], row["text"])
        bad = story_mismatch(pred, strip_choice(row["after"]))
        if bad:
            misses.append({"id": row["id"], "text": row["text"], "mismatch": bad})
        else:
            exact += 1
    updater.save(str(OUT))
    weights = OUT / "params.npz"
    meta = {
        "seed": SEED,
        "epochs": EPOCHS,
        "lr": LR,
        "weights": "params.npz",
        "train_sha256": sha256(TRAIN_PATH),
        "weights_sha256": sha256(weights),
        "train_exact": f"{exact}/{len(rows)}",
        "multi_scope": "edge",
        "add_threshold": updater.params["add_threshold"],
        "move_margin": updater.params["move_margin"],
        "full_event": True,
        "edge_positive": len(positive),
        "edge_negative": len(negative),
        "move_true": len(true_logits),
        "move_false": len(false_logits),
        "train_miss": misses,
    }
    (OUT / "train_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"train_exact {meta['train_exact']} threshold {meta['add_threshold']:.4f} "
          f"margin {meta['move_margin']:.4f}")


if __name__ == "__main__":
    main()
