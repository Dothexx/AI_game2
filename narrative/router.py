"""运行时接口：把路由器接进任意 storylet 循环。

典型用法::

    router = NetRouter("models/router.npz")
    cands = [s for s in LIBRARY if s.applicable(state, last_played, clock)[0]]
    chosen = router.choose(state, cands, last_played)      # 或 router.sample(..., rng)
    state = apply_effects(state, chosen.effects)

约束：``cands`` 必须是**已经过硬约束筛选**的集合。网络只负责在这个集合里排序，
不做合法性判断——合法性属于规则层，这一点不要混。
"""

from __future__ import annotations

import random

from .features import DEFAULT, SCHEMAS, encode_decision
from .model import Router, batch_from_decisions


class RuleRouter:
    """手工基线：动机优先，同动机取最久未选。"""

    def scores(self, state, cands, last_played):
        clock = int(state.get("clock", 0))
        out = []
        for storylet in cands:
            last = last_played.get(storylet.id)
            gap = clock - last if last is not None else clock + 4
            out.append(storylet.motive * 100.0 + gap)
        return out

    def choose(self, state, cands, last_played, rng=None):
        scores = self.scores(state, cands, last_played)
        return cands[max(range(len(cands)), key=lambda i: scores[i])]


class NetRouter:
    """学习到的显著性打分器。"""

    def __init__(self, path: str | None = None, net: Router | None = None):
        if net is None:
            if path is None:
                raise ValueError("需要 path 或 net")
            net = Router.load(path)
        self.net = net
        # 编码器必须跟训练时一致。之前这里固定走 DEFAULT，
        # 拿 GAME 模型打分不会报错——只会漏掉地点、章节和在场的人。
        name = getattr(net, "schema_name", "lab")
        self.schema = SCHEMAS.get(name)
        if self.schema is None:
            raise ValueError(f"模型要求的 schema {name!r} 不在 SCHEMAS 里")
        self.schema_name = name

    def _check(self, decision: dict) -> None:
        expect = self.net.dims
        got = (len(decision["ents"][0]) if decision["ents"] else 0,
               len(decision["glob"]),
               len(decision["cands"][0]) if decision["cands"] else 0)
        want = (expect["d_ent"], expect["d_global"], expect["d_cand"])
        if got != want:
            raise ValueError(
                f"特征维度 {got} 与模型 {want} 不一致（schema={self.schema_name}）")

    def _scores(self, state, cands, last_played, history=None):
        decision = encode_decision(state, cands, last_played, history, self.schema)
        self._check(decision)
        batch = batch_from_decisions([decision])
        return list(self.net.scores(batch)[:len(cands)])

    def scores(self, state, cands, last_played, history=None):
        return self._scores(state, cands, last_played, history)

    def choose(self, state, cands, last_played, history=None, rng=None):
        scores = self._scores(state, cands, last_played, history)
        return cands[max(range(len(cands)), key=lambda i: scores[i])]

    def sample(self, state, cands, last_played, history=None, rng=None,
               temperature: float = 1.0):
        """按 softmax 采样——这才是"显著性采样"，argmax 只是它的退火极限。"""
        import math

        rng = rng or random.Random()
        scores = self._scores(state, cands, last_played, history)
        top = max(scores)
        weights = [math.exp((s - top) / max(temperature, 1e-6)) for s in scores]
        total = sum(weights)
        pick = rng.random() * total
        acc = 0.0
        for storylet, weight in zip(cands, weights):
            acc += weight
            if pick <= acc:
                return storylet
        return cands[-1]
