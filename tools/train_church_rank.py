"""训练见闻排序头。python -m tools.train_church_rank"""
import hashlib
import json

import numpy as np

from narrative.church_rank import HEAD, ROOT, features
from narrative.updater import Updater


def main():
    directory = ROOT / "models/church_delta_v2"
    encoder = Updater.load(str(directory))
    rows = (ROOT / "data/church_delta/train_v2.jsonl").read_text(encoding="utf8").splitlines()
    base = json.loads(rows[0])["before"]
    # 每种起点同时提供两个合法转述，交换话题就交换正确标签。
    # 默认应让持有钟声见闻的角色先说；明确指定的话题优先。
    prompts = [("告诉 Saber 门闩上有划痕", 1), ("分享刚才找到的铁屑", 1),
               ("转述听到的钟声", 0), ("分享地下室的消息", 0), ("分享见闻", 0)]
    margins = []
    for location in ("warehouse", "church"):
        for bell_owner in ("shirou", "saber"):
            bell_action = "士郎转述" if bell_owner == "shirou" else "剑士转述"
            for tick in (2, 9, 18):
                before = {**base, "tick": tick, "knowledge": {"shirou": ["scar"], "saber": []},
                          "people": {who: dict(p) for who, p in base["people"].items()}}
                before["knowledge"][bell_owner].append("bell")
                for who in ("shirou", "saber"):
                    before["people"][who]["place"] = location
                before["place"] = location
                before["present"] = [who for who, p in before["people"].items() if p["place"] == location]
                for text, target in prompts:
                    x = features(encoder, before, text, [bell_action, "接收枪痕报告"])
                    margins.append(x[target] - x[1-target])
    x = np.array(margins)
    weights = np.zeros(x.shape[1])
    for _ in range(1800):
        weights += .3 * ((x / (1 + np.exp(x @ weights))[:, None]).mean(axis=0) - .001 * weights)
    if not np.all(x @ weights > 0):
        raise RuntimeError("训练对照未通过")
    digest = hashlib.sha256((directory / "params.npz").read_bytes()).hexdigest()
    np.savez(HEAD, weights=weights, encoder_sha=digest)
    print(f"{len(x)} contrastive decisions -> {HEAD.name}")


if __name__ == "__main__":
    main()
