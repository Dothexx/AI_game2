"""用 fate_turns 和 movement_bind_v7 训练地点绑定，按验证集移动精确率留检查点。

留出集和探针只在训练结束后评分。没有全部通过就不写 PASS.json。
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from narrative import fate_state, update
from narrative.textvec import TextVectorizer
from narrative.updater import Updater
from narrative.eval_moves import church_rows, opus_rows, probe_exact, score_rows, select_margin
from tools.fate_movement_eval import rebuild
from tools.train_fate_updater import ALIASES

ROOT = Path(__file__).resolve().parents[1]
KEPT = ROOT / "data" / "movement_bind_v7" / "kept.jsonl"
OLD = ROOT / "data" / "movement_bind" / "kept.jsonl"
OUT = ROOT / "models" / "fate_updater_v8"


def rows_of(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    bind = rows_of(KEPT)
    rng = random.Random(0)
    train_bind = [row for row in bind if row["split"] == "train"]
    hold_bind = [row for row in bind if row["split"] == "hold"]
    skeletons = sorted({row["skeleton"] for row in train_bind})
    rng.shuffle(skeletons)
    cut = max(1, int(len(skeletons) * 0.15))
    val_keys = set(skeletons[:cut])
    val_bind = [row for row in train_bind if row["skeleton"] in val_keys]
    fit_bind = [row for row in train_bind if row["skeleton"] not in val_keys]
    chains = rebuild()
    keys = sorted(chains)
    train_keys, val_key, test_key = keys[:-2], keys[-2], keys[-1]
    fate_train = [row for key in train_keys for row in chains[key]]
    fate_val = chains[val_key]
    fate_test = chains[test_key]
    print(f"fit bind {len(fit_bind)} val bind {len(val_bind)} hold {len(hold_bind)} "
          f"fate train {len(fate_train)} val {val_key} test {test_key}", flush=True)

    def as_triple(row):
        return (fate_state.from_demo(row["before"]), fate_state.from_demo(row["after"]),
                row["text"], int(row["before"].get("tick") or 0))

    train_rows = fate_train + fit_bind
    val_rows = fate_val + val_bind
    vector = TextVectorizer(dim=48, min_df=1).fit([row["text"] for row in train_rows])
    update.use_vectorizer(vector)
    train_triples = [as_triple(row) for row in train_rows]
    val_triples = [as_triple(row) for row in val_rows]
    added = set()
    for before, after, _text, _clock in train_triples:
        known = set(before.facts)
        added |= {update.RELATIONS[fact[1]] for fact in after.facts if fact not in known}
    relations = [name for name in update.RELATIONS if name in added] or list(update.RELATIONS)
    closed = update.closed_vocab([fs for triple in train_triples for fs in triple[:2]])
    samples, tables = update.samples_from_factsets(train_triples, None, ALIASES, closed, relations)
    val_samples, _ = update.samples_from_factsets(val_triples, tables, ALIASES, closed, relations)
    params = update.init_params(seed=0)

    def rank(current):
        net = Updater(current, tables, ALIASES, vector, relations, closed)
        picked = select_margin(net, val_rows)
        current["move_margin"] = picked["margin"]
        print(f"    margin {picked['margin']} precision {picked['precision']:.3f} "
              f"correct {picked['correct']}", flush=True)
        if not picked["eligible"]:
            return (-1.0, 0.0)
        return (float(picked["correct"]), float(picked["precision"]))

    update.train_model(params, samples, val_samples, epochs=30, seed=0, verbose=True, rank=rank)
    net = Updater(params, tables, ALIASES, vector, relations, closed)
    net.save(str(OUT))
    report = {
        "margin": params.get("move_margin"),
        "hold": score_rows(net, hold_bind),
        "fate_test": score_rows(net, fate_test),
        "opus": score_rows(net, opus_rows()),
        "probes": probe_exact(net),
        "church": score_rows(net, church_rows()),
        "v6_regression": score_rows(net, rows_of(OLD)),
    }
    report["church"]["exact_people"] = report["church"]["false"] == 0 and report["church"]["missed"] == 0
    probes_ok = all(item["ok"] for item in report["probes"])
    passed = (report["hold"]["precision"] >= 0.95 and report["hold"]["recall"] >= 0.5
              and report["fate_test"]["precision"] >= 0.95
              and report["opus"]["precision"] >= 0.95
              and probes_ok and report["church"]["exact_people"])
    report["pass"] = passed
    (OUT / "movement_eval.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if passed:
        (OUT / "PASS.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("margin", "hold", "fate_test", "pass")},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
