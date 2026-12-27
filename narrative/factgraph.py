"""事实集合上的**等变**编码器。

等变性是"能迁移"的结构保证：槽位编号不携带含义，因此把实体重新编号后，
输出必须按同一次重新编号变化。只要模型里不存在"第 k 号槽"的参数，这一点就自动成立。

所以这里**没有任何按槽位索引的参数**：
* 关系与取值各有共享嵌入表；
* 事实的初表示只看 (rel, value)；
* 槽位表示由"作用在它身上的事实"池化得到；
* 事实的终表示再由两端槽位更新。

这一轮只实现前向。反向传播与三个输出头（keep/set、value、add）留到下一轮。
"""

from __future__ import annotations

import numpy as np

from .facts import RELATIONS, V, FactSet


def init_params(seed: int = 0, dim: int = 32, hidden: int = 48) -> dict:
    rng = np.random.default_rng(seed)
    d_in = dim * 2
    return {
        "rel_emb": rng.normal(0, 0.1, (len(RELATIONS), dim)),
        "val_emb": rng.normal(0, 0.1, (V, dim)),
        "W1": rng.normal(0, np.sqrt(2.0 / d_in), (d_in, dim)),
        "b1": np.zeros(dim),
        "W2": rng.normal(0, np.sqrt(2.0 / (dim * 3)), (dim * 3, hidden)),
        "b2": np.zeros(hidden),
        "dim": dim,
        "hidden": hidden,
    }


def encode(fs: FactSet, params: dict, max_slots: int = 16,
           max_facts: int = 96) -> dict:
    """返回事实表示、槽位表示与掩码。置换槽位编号时三者同步置换。"""
    idx, value, mask, n_slots = fs.tensor(max_slots, max_facts)

    rel = params["rel_emb"][idx[:, 1]]        # (F, d)
    val = params["val_emb"][value]            # (F, d)
    h_fact = np.maximum(np.concatenate([rel, val], axis=1) @ params["W1"]
                        + params["b1"], 0.0)  # (F, dim)

    # 槽位表示：只由作用在它身上的事实决定，与槽位编号无关。
    # 填充行必须一起屏蔽——否则它们会把质量恒定地加到 0 号槽上，
    # 置换一次就换了人，等变性当场破掉。
    slot = np.zeros((max_slots, params["dim"]))
    count = np.zeros(max_slots)
    weighted = h_fact * mask[:, None]
    for column in (0, 2):
        np.add.at(slot, idx[:, column], weighted)
        np.add.at(count, idx[:, column], mask)
    slot = slot / np.maximum(count, 1.0)[:, None]

    sub = slot[idx[:, 0]]
    obj = slot[idx[:, 2]]
    out = np.maximum(np.concatenate([h_fact, sub, obj], axis=1) @ params["W2"]
                     + params["b2"], 0.0)
    out = out * mask[:, None]                 # 填充位恒为 0，置换后仍然恒为 0
    return {"fact": out, "slot": slot, "mask": mask, "n_slots": n_slots}


def random_permutation(n: int, seed: int = 0) -> dict:
    """槽位随机置换。训练时每个样本换一次，模型就学不到"第几号槽"的含义。"""
    rng = np.random.default_rng(seed)
    order = rng.permutation(n)
    return {old: int(order[old]) for old in range(n)}
