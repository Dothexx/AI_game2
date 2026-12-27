"""酒馆行动编码、网络推荐与可复现训练。python -m narrative.tavern_router"""
from pathlib import Path
import random

import numpy as np

from .model import Adam, Router, batch_from_decisions
from .tavern import DAYS, KINDS, Tavern

WEIGHTS = Path(__file__).resolve().parents[1] / "models" / "router_tavern.npz"
SCHEMA = "tavern-v1"


def decision(game, actions):
    entities = [[*(s / 12 for s in h.stats()), h.level / 10,
                 float(bool(h.mission)), float(bool(h.owed)), *map(float, h.gear)]
                for h in game.heroes]
    glob = [game.tick / (3 * DAYS), game.tick % 3 / 2, game.wall / 10,
            game.gold / 20, game.material / 10, *(x / 10 for x in game.threat),
            *(x / 5 for x in game.stock), float(game.read_day == game.day)]
    candidates = []
    for a in actions:
        features = [float(a.kind == kind) for kind in KINDS]
        r = a.target
        h = game.heroes[a.hero] if a.hero >= 0 else None
        sending = a.kind == "send"
        candidates.append(features + [
            game.threat[r] / 10 if sending else 0,
            (h.stats()[r] - game.difficulty(r)) / 6 if sending else 0,
            float(sending and game.priority(r)), h.level / 10 if h else 0,
            float(a.kind == "equip" and r == 0),
            float(sending and h.stats()[r] >= game.difficulty(r)),
        ])
    return dict(ents=entities, glob=glob, cands=candidates)


def rank(net, game, actions):
    if net.schema_name != SCHEMA:
        raise ValueError("此权重与酒馆状态编码不匹配")
    if not actions:
        return []
    scores = net.scores(batch_from_decisions([decision(game, actions)]))
    return [actions[i] for i in np.argsort(-scores, kind="stable")]


def teacher(game, a):
    """值班范例，提供合成训练标签。运行游戏只使用训练好的网络。"""
    if a.kind == "send":
        r = a.target
        margin = game.heroes[a.hero].stats()[r] - game.difficulty(r)
        if margin < 0:
            return -5
        return 2 + game.threat[r] * 0.9 + game.priority(r) * 0.5 + min(3, margin) * 0.1
    if a.kind == "repair":
        return (10 - game.wall) * 1.45
    if a.kind == "pay":
        return 4 + sum(bool(h.owed) for h in game.heroes)
    if a.kind == "report":
        return 3.4
    if a.kind == "equip":
        return 3.3 if a.target == 0 else 2.8
    if a.kind == "buy":
        return 3 if game.material < 2 else 0
    if a.kind == "barter":
        return 2 if sum(game.stock) == 0 else 0
    return 0.5


def train():
    rng = random.Random(401)
    samples = []
    for seed in range(144):
        game = Tavern(seed)
        while not game.result:
            actions = game.actions()
            sample = decision(game, actions)
            sample["y"] = max(range(len(actions)), key=lambda i: teacher(game, actions[i]))
            samples.append(sample)
            move = rng.choice(actions) if rng.random() < 0.35 else actions[sample["y"]]
            game.step(move.id)
    dims = [len(sample["ents"][0]), len(sample["glob"]), len(sample["cands"][0])]
    net = Router(*dims, hidden=32, score_hidden=24, seed=13, schema_name=SCHEMA)
    optimizer = Adam(net.params)
    for _ in range(14):
        rng.shuffle(samples)
        for start in range(0, len(samples), 48):
            _, grads = net.loss_and_grads(batch_from_decisions(samples[start:start + 48]))
            optimizer.step(grads)
    net.save(WEIGHTS)
    print(f"{len(samples)} decisions -> {WEIGHTS}")


if __name__ == "__main__":
    train()
