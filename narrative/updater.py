"""把一个训练好的更新网络包成可以直接用的对象。

对外只有三个动作：``fit`` / ``apply`` / ``save``+``load``。

    updater = Updater.train(triples, aliases=...)
    new_state, clock = updater.apply(state, "客人把水瓶递给了小林", clock)
    new_state, clock = updater.read(state, "他把东西塞给她", client, clock)
    print(updater.explain(state, text, clock))   # 逐条说明改了什么

``state`` 是 ``facts.FactSet``：一堆 (主体槽位, 关系, 对象槽位, 取值)。
槽位编号在样本内匿名，模型里没有任何按槽位索引的参数，所以换剧本只需换别名表。
"""

from __future__ import annotations

import json
import os

import numpy as np

from . import update
from .facts import RELATIONS, V, FactSet

DEFAULT_TABLES = {"entity": ["A", "B", "C"], "place": [], "symbol": []}


class Updater:
    def __init__(self, params: dict, tables: dict, aliases: dict | None = None,
                 vectorizer=None, relations: list | None = None,
                 closed: dict | None = None):
        self.params = params
        self.tables = tables
        self.aliases = aliases
        self.vectorizer = vectorizer
        # 推理时必须用同一份"可新增关系"列表，否则候选空间会悄悄变大
        self.relations = relations
        # 地点和目标的封闭词表。跟 tables 一样是数据，不是参数。
        self.closed = closed or {"goal": [], "at": []}

    # ---------------------------------------------------------------- 训练
    @classmethod
    def train(cls, triples, aliases: dict | None = None, tables: dict | None = None,
              vectorizer=None, epochs: int = 10, lr: float = 3e-3, seed: int = 0,
              val_triples=None, rank=None, verbose: bool = False,
              full_event: bool = False):
        """``triples`` 是 [(状态, 下一个状态, 文本, clock)]，状态是 FactSet。

        ``val_triples`` 给定时，写入阈值只在这批上标定，不拿训练样本充数。
        """
        update.use_vectorizer(vectorizer)
        from .facts import RELATIONS

        added = set()
        for triple in triples:
            before, after = triple[0], triple[1]
            known = set(before.facts)
            added |= {RELATIONS[f[1]] for f in after.facts if f not in known}
        relations = [name for name in RELATIONS if name in added] or list(RELATIONS)
        closed = update.closed_vocab(
            [fs for triple in triples for fs in (triple[0], triple[1])])

        samples, tables = update.samples_from_factsets(
            triples, tables, aliases, closed, relations)
        if val_triples:
            val_samples, _ = update.samples_from_factsets(
                val_triples, tables, aliases, closed, relations)
        else:
            val_samples = samples[:200]
        if full_event:
            for sample in samples:
                sample["full_event"] = True
            for sample in val_samples:
                sample["full_event"] = True
        params = update.init_params(seed=seed)
        update.train_model(params, samples, val_samples, epochs=epochs, lr=lr,
                           batch_size=64, seed=seed, verbose=verbose, rank=rank)
        return cls(params, tables, aliases, vectorizer, relations, closed)

    # ---------------------------------------------------------------- 推理
    def apply(self, state: FactSet, text: str, clock: int) -> tuple[FactSet, int]:
        """读入一段外部输入和这一拍的时刻，返回新事实和下一拍的时刻。

        每个输入占一拍：时刻进网络，返回的 clock 是入参加一。
        多值关系的写入阈值在训练结束时按验证集精确率 0.95 标定，存在参数里。
        """
        if isinstance(clock, bool) or not isinstance(clock, int) or clock < 0:
            raise ValueError(f"clock 必须是非负整数，收到 {clock!r}")
        update.use_vectorizer(self.vectorizer)
        # sample_from_step 会按文本登记新槽位，复制一份，避免改到调用方的状态。
        before = state.copy()
        sample = update.sample_from_step(before, before, text, self.tables, self.aliases,
                                         self.relations, self.closed, clock=clock)
        if self.params.get("full_event"):
            sample["full_event"] = True
        predicted = update.apply_prediction(
            sample, self.params, multi_scope=self.params.get("multi_scope"))
        facts = FactSet(slots=list(before.slots), index=dict(before.index),
                        kind=dict(before.kind),
                        facts=sorted(predicted)).canonical()
        return facts, clock + 1

    def read(self, state: FactSet, text: str, client, clock: int, context=()) -> tuple[FactSet, int]:
        """先把原句收成训练模板里的事件，再按顺序 apply。每条事件占一拍。

        渲染在前、写入在后：任何一条渲染失败都不会改状态。
        模型返回空事件时只交回副本，不调用 apply，时刻也不动。
        client 由调用方传入，这里不读环境变量。
        """
        from .preprocess import SYSTEM, build_prompt, parse_events, render

        raw = client.complete(SYSTEM, build_prompt(
            state, text, self.tables, self.aliases, context))
        events = parse_events(raw, state, self.tables)
        sentences = [render(event, state, self) for event in events]
        current = state.copy()
        now = clock
        for sentence in sentences:
            current, now = self.apply(current, sentence, now)
        return current, now

    def explain(self, state: FactSet, text: str, clock: int) -> list:
        """逐条列出增删改，给调试与人工复核用。"""
        after, _ = self.apply(state, text, clock)
        before_set = set(state.facts)
        after_set = set(after.facts)
        lines = []
        names = list(after.slots)
        for fact in sorted(before_set - after_set):
            lines.append(f"删除 {self._name(fact, names)}")
        for fact in sorted(after_set - before_set):
            old = [f for f in before_set
                   if f[0] == fact[0] and f[1] == fact[1] and f[2] == fact[2]]
            if old:
                lines.append(f"改值 {self._name(old[0], names)} → {fact[3]}")
            else:
                lines.append(f"新增 {self._name(fact, names)}")
        return lines or ["（状态没有变化）"]

    def _name(self, fact, names) -> str:
        sub, rel, obj, value = fact
        return (f"{names[sub] if sub < len(names) else sub} "
                f"{RELATIONS[rel]} "
                f"{names[obj] if obj < len(names) else obj} = {value}")

    # ---------------------------------------------------------------- 存取
    def save(self, directory: str) -> None:
        os.makedirs(directory, exist_ok=True)
        np.savez(os.path.join(directory, "params.npz"),
                 **{k: v for k, v in self.params.items() if isinstance(v, np.ndarray)})
        with open(os.path.join(directory, "meta.json"), "w", encoding="utf-8") as handle:
            json.dump({"tables": self.tables, "aliases": self.aliases,
                       "relations": self.relations, "closed": self.closed,
                       "dims": {k: v for k, v in self.params.items()
                                if not isinstance(v, np.ndarray)}}, handle,
                      ensure_ascii=False)
        if self.vectorizer is not None and hasattr(self.vectorizer, "save"):
            self.vectorizer.save(os.path.join(directory, "textvec.npz"))

    @classmethod
    def load(cls, directory: str):
        from .textvec import TextVectorizer

        with open(os.path.join(directory, "meta.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
        params = dict(meta["dims"])
        with np.load(os.path.join(directory, "params.npz"), allow_pickle=False) as data:
            for key in data.files:
                params[key] = np.array(data[key], dtype=np.float64)
        vectorizer = None
        path = os.path.join(directory, "textvec.npz")
        if os.path.exists(path):
            vectorizer = TextVectorizer.load(path)
        return cls(params, meta["tables"], meta.get("aliases"), vectorizer,
                   meta.get("relations"), meta.get("closed"))


def names_of(state: FactSet) -> list:
    return list(state.slots)
