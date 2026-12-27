"""教会章留出集只评一次。eval.json 已在就不读留出集。"""

import hashlib
import json
import sys
from pathlib import Path

from narrative.updater import Updater
from train_church_delta import predict_after, story_mismatch, strip_choice

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "church_delta_v1"
HOLDOUT = ROOT / "data" / "church_delta" / "holdout.jsonl"
EVAL_PATH = MODEL / "eval.json"
PASS_PATH = MODEL / "PASS"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def main():
    if EVAL_PATH.exists():
        print("eval.json exists, exit")
        return
    weights = MODEL / "params.npz"
    meta = json.loads((MODEL / "train_meta.json").read_text(encoding="utf-8"))
    digest = sha256(weights)
    if digest != meta.get("weights_sha256"):
        print("weights sha mismatch, exit")
        return
    updater = Updater.load(str(MODEL))
    rows = []
    with HOLDOUT.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    exact = 0
    report = []
    for row in rows:
        pred = predict_after(updater, row["before"], row["text"])
        bad = story_mismatch(pred, strip_choice(row["after"]))
        ok = not bad
        exact += int(ok)
        report.append({"text": row["text"], "ok": ok, "mismatch": bad})
    result = {
        "rows": report,
        "exact": f"{exact}/{len(rows)}",
        "weights_sha256": digest,
    }
    EVAL_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if exact == len(rows) == 11:
        PASS_PATH.write_text(digest + "\n", encoding="utf-8")
        print("PASS 11/11")
    else:
        print(f"fail {exact}/{len(rows)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
