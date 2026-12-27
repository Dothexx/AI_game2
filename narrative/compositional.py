"""组合式事件世界：用少量动词 × 角色 × 物件生成大量事件。

前一轮的结论是"模型背效果、不推效果"，但那批数据里每个故事块都是**原子符号**——
16 个块彼此无关，任何模型都学不出组合规律，这不是架构的错，是数据的形状决定的。

这里换一种数据形状：事件由 (动作, 施事, 受事, 物件) 组合而成，效果由动作决定。
于是能问一个有意义的问题：

* 训练见过某几个 (施事, 受事) 组合，**新的组合**能不能推对？（这是"新剧本"的常态）
* 整块动词没见过呢？（理论上做不到，用来当反例）

文本里带角色名，所以实体链接能定位到是谁。
"""

from __future__ import annotations

import random

from .facts import REL_ID, FactSet

NAMES = {"A": ["小林", "店员"], "B": ["客人", "那位客"], "C": ["店长", "值班的"]}
ITEMS = ["水瓶", "钥匙", "雨伞"]

TEMPLATES = {
    "give": ["{a}把手里的{item}递给{b}", "{a}把{item}交给{b}，{b}接了过去",
             "{a}把{item}塞到{b}手里"],
    "take": ["{a}从{b}那儿拿走了{item}", "{a}伸手把{item}从{b}手里抽走",
             "{a}没打招呼就拿走了{b}的{item}"],
    "meet": ["{a}和{b}在门口撞上了", "{a}遇见了{b}，两个人都愣了一下",
             "{a}看见{b}站在灯下"],
    "betray": ["{a}把{b}的话转手卖给了别人", "{a}在关键时刻改了说辞，{b}愣在原地",
               "{a}把责任推给了{b}"],
    "heal": ["{a}替{b}包扎了手上的口子", "{a}给{b}上药，{b}没吭声",
             "{a}把药塞给{b}，说别再硬撑"],
    "promise": ["{a}答应{b}，这件事由自己担着", "{a}对{b}许下了一句承诺",
                "{a}说自己不会丢下{b}"],
}

VERBS = tuple(TEMPLATES)
TRUST = REL_ID["trust"]


def _trust(fs: FactSet, sub: int, obj: int) -> int:
    for fact in fs.facts:
        if fact[0] == sub and fact[1] == TRUST and fact[2] == obj:
            return fact[3]
    return 0


def apply_event(state: FactSet, verb: str, agent: str, patient: str,
                item: str) -> FactSet:
    out = FactSet(slots=list(state.slots), index=dict(state.index),
                  kind=dict(state.kind), facts=list(state.facts))
    a, b = out.slot(agent), out.slot(patient)
    if verb == "give":
        out.add(agent, "has", item, 1, obj_kind="symbol")
        out.add(patient, "met", agent, 1)
        out.add(agent, "trust", patient, min(_trust(out, a, b) + 1, 5))
    elif verb == "take":
        out.add(agent, "has", item, 1, obj_kind="symbol")
        out.add(patient, "seeks", item, 1, obj_kind="symbol")
    elif verb == "meet":
        out.add(agent, "met", patient, 1)
        out.add(patient, "met", agent, 1)
    elif verb == "betray":
        out.add(agent, "hostile", patient, 1)
        out.add(agent, "trust", patient, max(_trust(out, a, b) - 2, 0))
    elif verb == "heal":
        out.add(patient, "wounded", value=0)
        out.add(patient, "trust", agent, min(_trust(out, b, a) + 1, 5))
    elif verb == "promise":
        out.add(agent, "promise", patient, 1)
        out.add(agent, "trust", patient, min(_trust(out, a, b) + 1, 5))
    return out.canonical()


def initial(rng: random.Random, entities=("A", "B", "C")) -> FactSet:
    fs = FactSet()
    for who in entities:
        fs.slot(who, "entity")
        fs.add(who, "trust", entities[0], rng.randint(0, 2))
    fs.add(entities[0], "at", "柜台", 1, obj_kind="place")
    fs.add(entities[0], "has", ITEMS[0], 1, obj_kind="symbol")
    return fs.canonical()


def render(verb: str, agent: str, patient: str, item: str, rng: random.Random) -> str:
    template = rng.choice(TEMPLATES[verb])
    return template.format(a=rng.choice(NAMES[agent]), b=rng.choice(NAMES[patient]),
                           item=item)


def episodes(count: int, seed: int = 0, verbs=VERBS, length: int = 8):
    """返回 [(before, after, 文本, verb, agent, patient, clock)]。

    clock 是这一集里的拍号。每个事件占一拍。

    直接给 FactSet，不走扁平字典——那层转换会把 has / seeks / hostile
    这些关系丢掉，而那正是这个任务要学的东西。
    """
    rng = random.Random(seed)
    entities = ("A", "B", "C")
    out = []
    for _ in range(count):
        state = initial(rng, entities)
        for step in range(length):
            # 空事件（比如两个人已经见过了）对更新网络没有信息量，重抽几次
            for attempt in range(4):
                agent, patient = rng.sample(entities, 2)
                verb = rng.choice(verbs)
                item = rng.choice(ITEMS)
                after = apply_event(state, verb, agent, patient, item)
                if set(after.facts) != set(state.facts) or attempt == 3:
                    break
            out.append((state, after, render(verb, agent, patient, item, rng),
                        verb, agent, patient, step))
            state = after
    return out
