"""教会章第二版。只读 train_v2.jsonl，不读任何留出集。"""

import json
import random
from pathlib import Path

import numpy as np

from narrative.textvec import TextVectorizer
from narrative.updater import Updater
from train_church_delta import (
    LR, SEED, edge_scores, functional_logits, load_rows, pick_margin,
    pick_threshold, predict_after, sha256, story_mismatch, strip_choice,
    triples_from,
)
from train_fate_updater import ALIASES

ROOT = Path(__file__).resolve().parents[1]
TRAIN_PATH = ROOT / "data" / "church_delta" / "train_v2.jsonl"
OUT = ROOT / "models" / "church_delta_v2"
EPOCHS = 2000


def main():
    random.seed(SEED)
    np.random.seed(SEED)
    rows = load_rows(TRAIN_PATH)
    triples = triples_from(rows)
    vector = TextVectorizer(dim=48, min_df=1).fit([row["text"] for row in rows])
    aliases = {name: list(words) for name, words in ALIASES.items()}
    aliases["shirou"] = aliases["shirou"] + ["我"]
    aliases["saber"] = aliases["saber"] + ["剑士"]
    step = {"n": 0}

    def last_epoch(_params):
        step["n"] += 1
        return (step["n"],)

    updater = Updater.train(
        triples, aliases=aliases, vectorizer=vector, epochs=EPOCHS, lr=LR,
        seed=SEED, verbose=False, rank=last_epoch, full_event=True)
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
        "train_miss": misses,
    }
    (OUT / "train_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"train_exact {meta['train_exact']} threshold {meta['add_threshold']:.4f} "
          f"margin {meta['move_margin']:.4f}")


if __name__ == "__main__":
    main()
