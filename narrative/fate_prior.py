"""从 Fate 编译场景训练主角目标变化的先验。python -m narrative.fate_prior"""
from pathlib import Path
import json
import random
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "models/fate_goal_prior.npz"
GOALS = ["keep","help","find","wait","done","serve","cover","leave"]
LABELS = ["保持","援助","调查","等待","完成","照料","掩护","撤离"]
FAMILIES = "dialogue battle resolve daily alliance reveal injury inform investigate leave betrayal summon".split()


def features(family, current):
    return [float(family == f) for f in FAMILIES] + [float(current == g) for g in GOALS[1:]] + [1.]


def train(rows):
    x = np.array([features(r["family"], r["requires"].get("A.goal")) for r in rows])
    y = np.eye(len(GOALS))[[GOALS.index(r["effects"].get("A.goal","keep")) for r in rows]]
    rng = np.random.default_rng(31)
    a = rng.normal(0,.2,(x.shape[1],14))
    b = rng.normal(0,.2,(14,len(GOALS)))
    for _ in range(900):
        h = np.tanh(x @ a)
        z = h @ b
        p = np.exp(z-z.max(axis=1,keepdims=True))
        err = (p/p.sum(axis=1,keepdims=True)-y)/len(y)
        da = x.T @ ((err @ b.T)*(1-h*h))
        b -= .15*(h.T@err+.002*b)
        a -= .15*(da+.002*a)
    return a,b


def scores(weights,family,current):
    return np.tanh(np.array(features(family,current))@weights[0])@weights[1]


if __name__ == "__main__":
    rows=json.loads((ROOT/"data/canon_storylets.json").read_text(encoding="utf8"))["storylets"]
    scenes=sorted({r["scene"] for r in rows})
    random.Random(31).shuffle(scenes)
    held=set(scenes[:max(1,len(scenes)//5)])
    tr=[r for r in rows if r["scene"] not in held]
    te=[r for r in rows if r["scene"] in held]
    weights=train(tr)
    targets=[r["effects"].get("A.goal","keep") for r in te]
    hits=sum(GOALS[int(scores(weights,r["family"],r["requires"].get("A.goal")).argmax())]==y for r,y in zip(te,targets))
    print(f"held-out {hits}/{len(te)}, keep baseline {targets.count('keep')}/{len(te)}, full training {len(rows)}")
    a,b=train(rows)
    np.savez(PATH,a=a,b=b)
