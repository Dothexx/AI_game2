"""可学习路由网络：集合编码器 + 双线性打分 + 列表式 softmax。

为什么是这个小网络（全零依赖 numpy，约 5k 参数）:

* **集合编码器**：把状态里三个实体各自的特征过注意力池化（query 可学习），
  再拼上全局特征。这就是我们之前讨论的"自我 = readout query"的最小实现，
  也是把实体数从 3 个扩到 30 个时唯一不用改结构的部分。
* **候选打分**：``relu([h; c] W2) @ W3``，h 与 c 在隐藏层相遇。
  必须让它们相遇得够早，否则学不出 clock 与 tension 的交互——
  而那个交互正是手工规则表达不了的东西。
* **列表式 softmax**：一次决策里所有候选一起归一化。
  这就是路由器的真实形态（不是逐条二分类），负样本来自同一决策点的其他候选。
"""

from __future__ import annotations

import json

import numpy as np


def _segment_softmax(u: np.ndarray, starts: np.ndarray, counts: np.ndarray) -> np.ndarray:
    peak = np.maximum.reduceat(u, starts)
    exp = np.exp(u - np.repeat(peak, counts))
    total = np.add.reduceat(exp, starts)
    return exp / np.repeat(total, counts)


class Adam:
    def __init__(self, params: dict, lr: float = 3e-3, beta1: float = 0.9,
                 beta2: float = 0.999, eps: float = 1e-8, weight_decay: float = 1e-4):
        self.params = params
        self.lr, self.b1, self.b2, self.eps = lr, beta1, beta2, eps
        self.wd = weight_decay
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}
        self.t = 0

    def step(self, grads: dict) -> None:
        self.t += 1
        for key, grad in grads.items():
            if self.wd and grad.ndim > 1:
                grad = grad + self.wd * self.params[key]
            self.m[key] = self.b1 * self.m[key] + (1 - self.b1) * grad
            self.v[key] = self.b2 * self.v[key] + (1 - self.b2) * grad * grad
            m_hat = self.m[key] / (1 - self.b1 ** self.t)
            v_hat = self.v[key] / (1 - self.b2 ** self.t)
            self.params[key] -= self.lr * m_hat / (np.sqrt(v_hat) + self.eps)


class Router:
    """storylet 路由器：给候选打分，按 softmax 归一化。"""

    def __init__(self, d_ent: int, d_global: int, d_cand: int,
                 hidden: int = 64, score_hidden: int = 32, seed: int = 0,
                 schema_name: str = "lab"):
        self.dims = dict(d_ent=d_ent, d_global=d_global, d_cand=d_cand,
                         hidden=hidden, score_hidden=score_hidden)
        # 特征 schema 必须跟着权重一起走：换成 GAME 维度的模型配上 DEFAULT 编码器，
        # 不会报错，只会静默地按错的字段打分。
        self.schema_name = schema_name
        rng = np.random.default_rng(seed)
        d_state = d_ent + d_global
        d_pair = hidden + d_cand
        scale = lambda a, b: np.sqrt(2.0 / a)
        self.params = {
            "q": rng.normal(0, 0.5, d_ent),
            "W1": rng.normal(0, scale(d_state, hidden), (d_state, hidden)),
            "b1": np.zeros(hidden),
            "W2": rng.normal(0, scale(d_pair, score_hidden), (d_pair, score_hidden)),
            "b2": np.zeros(score_hidden),
            "W3": rng.normal(0, scale(score_hidden, 1), score_hidden),
            "b3": np.zeros(1),
        }

    # ---------------------------------------------------------------- forward
    def _encode(self, E, G):
        p = self.params
        logits = E @ p["q"]                       # (n, ent)
        att = np.exp(logits - logits.max(1, keepdims=True))
        att /= att.sum(1, keepdims=True)
        pooled = np.einsum("ni,nif->nf", att, E)  # (n, d_ent)
        x = np.concatenate([pooled, G], axis=1)   # (n, d_state)
        h = np.tanh(x @ p["W1"] + p["b1"])        # (n, hidden)
        return att, x, h

    def forward(self, batch: dict) -> dict:
        p = self.params
        E, G, C = batch["E"], batch["G"], batch["C"]
        starts, counts = batch["starts"], batch["counts"]
        att, x, h = self._encode(E, G)

        hp = np.repeat(h, counts, axis=0)
        pair = np.concatenate([hp, C], axis=1)
        a2 = np.maximum(pair @ p["W2"] + p["b2"], 0.0)
        u = a2 @ p["W3"] + p["b3"][0]

        prob = _segment_softmax(u, starts, counts)
        return dict(att=att, x=x, h=h, pair=pair, a2=a2, u=u, prob=prob)

    # ----------------------------------------------------------- loss & grad
    def loss_and_grads(self, batch: dict) -> tuple[float, dict]:
        p = self.params
        out = self.forward(batch)
        prob, target = out["prob"], batch["target"]
        loss = float(-np.mean(np.log(prob[target] + 1e-12)))

        du = prob.copy()
        du[target] -= 1.0
        du /= len(target)

        a2, pair, h, x, att = out["a2"], out["pair"], out["h"], out["x"], out["att"]
        E = batch["E"]
        gW3 = a2.T @ du
        gb3 = np.array([du.sum()])
        da2 = du[:, None] * p["W3"][None, :]
        dpre2 = da2 * (a2 > 0)
        gW2 = pair.T @ dpre2
        gb2 = dpre2.sum(0)
        dpair = dpre2 @ p["W2"].T

        hidden = p["W1"].shape[1]
        dhp = dpair[:, :hidden]
        idx = np.repeat(np.arange(len(batch["starts"])), batch["counts"])
        dh = np.zeros_like(h)
        np.add.at(dh, idx, dhp)

        dpre1 = dh * (1.0 - h * h)
        gW1 = x.T @ dpre1
        gb1 = dpre1.sum(0)
        dx = dpre1 @ p["W1"].T

        d_ent = self.dims["d_ent"]
        dpooled = dx[:, :d_ent]
        datt = np.einsum("nf,nif->ni", dpooled, E)
        dlog = att * (datt - (datt * att).sum(1, keepdims=True))
        gq = np.einsum("ni,nif->f", dlog, E)

        grads = dict(q=gq, W1=gW1, b1=gb1, W2=gW2, b2=gb2, W3=gW3, b3=gb3)
        return loss, grads

    # --------------------------------------------------------------- predict
    def scores(self, batch: dict) -> np.ndarray:
        return self.forward(batch)["u"]

    def probs(self, batch: dict) -> np.ndarray:
        return self.forward(batch)["prob"]

    # ------------------------------------------------------------ save/load
    def save(self, path: str, extra: dict | None = None) -> None:
        meta = dict(self.dims, schema=self.schema_name)
        meta.update(extra or {})
        np.savez(path, meta=np.array(json.dumps(meta)), **self.params)

    @classmethod
    def load(cls, path: str) -> "Router":
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            dims = {k: meta[k] for k in
                    ("d_ent", "d_global", "d_cand", "hidden", "score_hidden")}
            net = cls(**dims, schema_name=meta.get("schema", "lab"))
            for key in net.params:
                net.params[key] = np.array(data[key], dtype=np.float64)
        return net


class LinearRouter:
    """线性消融：同样的特征、同样的列表式损失，只是把 [h; c] 的非线性去掉。

    它的存在意义只有一个——证明增益来自 clock×tension 的交互，
    而不是"学习权重"这件事本身。
    """

    def __init__(self, d_ent: int, d_global: int, d_cand: int, seed: int = 0):
        self.dims = dict(d_ent=d_ent, d_global=d_global, d_cand=d_cand)
        rng = np.random.default_rng(seed)
        d_state = d_ent + d_global
        self.params = {
            "w_state": rng.normal(0, 0.01, d_state),
            "w_cand": rng.normal(0, 0.01, d_cand),
            "b": np.zeros(1),
        }

    def forward(self, batch: dict) -> dict:
        p = self.params
        x = np.concatenate([batch["E"].mean(axis=1), batch["G"]], axis=1)
        xs = np.repeat(x, batch["counts"], axis=0)
        u = xs @ p["w_state"] + batch["C"] @ p["w_cand"] + p["b"][0]
        prob = _segment_softmax(u, batch["starts"], batch["counts"])
        return dict(u=u, prob=prob, x=x, xs=xs)

    def loss_and_grads(self, batch: dict) -> tuple[float, dict]:
        out = self.forward(batch)
        prob, target = out["prob"], batch["target"]
        loss = float(-np.mean(np.log(prob[target] + 1e-12)))
        du = prob.copy()
        du[target] -= 1.0
        du /= len(target)
        grads = {
            "w_state": out["xs"].T @ du,
            "w_cand": batch["C"].T @ du,
            "b": np.array([du.sum()]),
        }
        return loss, grads

    def scores(self, batch: dict) -> np.ndarray:
        return self.forward(batch)["u"]

    def probs(self, batch: dict) -> np.ndarray:
        return self.forward(batch)["prob"]

    def save(self, path: str, extra: dict | None = None) -> None:
        meta = dict(self.dims, kind="linear")
        meta.update(extra or {})
        np.savez(path, meta=np.array(json.dumps(meta)), **self.params)


def batch_from_decisions(decisions: list[dict]) -> dict:
    """把一串决策点打包成矩阵批次，并让目标落在拼接后的候选下标上。"""
    E = np.array([d["ents"] for d in decisions], dtype=np.float64)
    G = np.array([d["glob"] for d in decisions], dtype=np.float64)
    flat, starts, counts, target = [], [], [], []
    offset = 0
    for decision in decisions:
        cands = decision["cands"]
        starts.append(offset)
        counts.append(len(cands))
        target.append(offset + decision.get("y", 0))  # 推理时没有标签，占位 0
        flat.extend(cands)
        offset += len(cands)
    return dict(E=E, G=G, C=np.array(flat, dtype=np.float64),
                starts=np.array(starts, dtype=np.int64),
                counts=np.array(counts, dtype=np.int64),
                target=np.array(target, dtype=np.int64))
