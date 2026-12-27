"""教会章见闻动作排序。冻结事实 GNN，对当前候选的 knows 边训练共享排序头。"""
from pathlib import Path

import numpy as np

from . import fate_state, update
from .facts import REL_ID

ROOT = Path(__file__).resolve().parents[1]
HEAD = ROOT / "models" / "church_report_rank.npz"
# 每个候选块实际会新增的“听者知道事实”边。说者必须已知，听者必须未知。
REPORTS = {
    "剑士转述": ("saber", "shirou", "bell"),
    "士郎转述": ("shirou", "saber", "bell"),
    "接收枪痕报告": ("shirou", "saber", "scar"),
}
TOPICS = {"bell": ("钟", "地下室"), "scar": ("痕", "门闩", "铁屑")}


def features(net, before, text, candidates):
    facts = fate_state.from_demo(before)
    # 可变数量的物品和经历复用原关系嵌入。事件原文与完整溯源由存档保留。
    people = before["people"]
    for item in before.get("items", []):
        holder = item.get("holder", item["owner"])
        if holder in people:
            facts.add(holder, "has", "item:" + item["id"], 1, obj_kind="symbol")
    for memory in before.get("experiences", []):
        node = "experience:" + memory["id"]
        for witness in memory["witnesses"]:
            if witness in people:
                facts.add(witness, "knows", node, 1, obj_kind="symbol")
        if memory.get("speaker") in people:
            facts.add(node, "source", memory["speaker"], 1, subj_kind="symbol", obj_kind="entity")
    event = net.vectorizer.transform([text])[0]
    sample = update.sample_from_step(facts, facts, text, net.tables, net.aliases,
                                     ["knows"], net.closed, clock=before["tick"], event=event)
    edges, topic_match = [], []
    knowledge = before.get("knowledge") or {}
    for name in candidates:
        speaker, listener, atom = REPORTS[name]
        if (people[speaker]["place"] != people[listener]["place"]
                or atom not in knowledge.get(speaker, []) or atom in knowledge.get(listener, [])):
            raise ValueError("转述缺少在场或见闻条件")
        edges.append((facts.index[listener], REL_ID["knows"], facts.index[atom]))
        topic_match.append(float(any(term in text for term in TOPICS[atom])))
    # 限定候选边，同时保留原权重的词嵌入编号。新见闻也可以成为打分对象。
    sample.update(cands=edges, add=[0.] * len(edges))
    hidden = update.forward(net.params, update._pad([sample]))["h3"]
    norm = np.maximum(np.linalg.norm(hidden, axis=1, keepdims=True), 1e-9)
    return np.column_stack((hidden / norm, topic_match))


def load_head(digest):
    if not HEAD.is_file():
        return None
    with np.load(HEAD, allow_pickle=False) as data:
        if str(data["encoder_sha"]) == digest:
            return data["weights"].copy()
    return None


def scores(net, head, before, text, candidates):
    values = features(net, before, text, candidates) @ head
    return dict(zip(candidates, values.tolist()))
