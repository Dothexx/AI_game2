"""更新网络：读入「当前事实集合 + 外部输入」，输出状态增量。

这是整条链路里唯一真正对应用户目标的部分：
**不是挑一个块，而是把一段外部输入变成状态变化。**

形状（沿用 Opus 建议的最小形态，但纯 numpy）：

    h_f   = relu([rel_emb, val_emb, lex(obj)] W1 + b1)  每条已有事实，对象词分开
    slot  = 按 subj/obj 池化 h_f                         匿名槽位表示
    地点/知情槽再被「事实 + 主体槽」重写一次，地点才看得见是谁在那里
    e     = 句子 @ We + 时间 @ Wt                     句子和这一拍的时刻
    h_s   = relu([h_f, slot[subj], slot[obj], e] W2+b2)  两者一起条件化
    op    = softmax(h_s Wop)   ∈ {keep, set, delete}
    val   = softmax(h_s Wv)    新取值
    add   = 三个方向头之一(slot[s], rel, slot[o], e)
            函数性关系再在同一 (主体, 关系) 上 softmax，含「不变」

候选的主体是状态里的全体实体，不要求名字出现在句里。地点和目标是封闭词表，
人和人之间的关系也是。物件仍要在句里被点到。方向头：主体更早、主体更晚
各走一列；句里没出现的那一端走第 0 列。

槽位编号不参与任何参数，所以「同一张网换个剧本」在结构上成立（等变性由
``test_facts.py`` 钉住）。非法取值在 softmax 之前屏蔽，违规率必须为 0。
"""

from __future__ import annotations

import math
import random
import zlib

import numpy as np

from .facts import KINDS, RELATIONS, REL_ID, V, FactSet, from_slots_state
from .features import text_signature

OPS = ("keep", "set", "delete")
D_EVENT = 32
# 地名紧前面的字数。训练规格里最长的抵达词、留下词是四个字，宽度按这个定。
LOCAL_WIDTH = 4
LOCAL_BUCKETS = 512
LOCAL_DIM = 16
# 时刻用 clock/30，和路由特征同一把尺子。后两维让相邻拍的方向不同。
TIME_DIM = 4
TIME_SCALE = 30.0


def time_features(clock: int) -> np.ndarray:
    """这一拍的时刻，以及「这一拍把时间向前推一格」。

    第 0 维是时刻，第 1 维恒为 1，表示每个输入都占一拍。
    没有「只看句子、不看时间」的输入。
    """
    if isinstance(clock, bool) or not isinstance(clock, (int, np.integer)):
        raise TypeError(f"clock 必须是整数，收到 {clock!r}")
    if int(clock) < 0:
        raise ValueError(f"clock 不能为负：{clock}")
    c = float(clock)
    turn = 2.0 * math.pi * c / TIME_SCALE
    return np.array([c / TIME_SCALE, 1.0, math.sin(turn), math.cos(turn)],
                    dtype=np.float64)


# ------------------------------------------------------------------ 数据

def symbol_tables(factsets: list) -> dict:
    """从训练集里收集每类对象的符号表。这是**数据**，不是模型参数。"""
    tables = {"entity": set(), "place": set(), "symbol": set()}
    for fs in factsets:
        for slot, kind in fs.kind.items():
            if kind in tables:
                tables[kind].add(fs.slots[slot])
    return {key: sorted(value) for key, value in tables.items()}


def _name_in_text(text: str, name: str, aliases: dict | None) -> bool:
    for alias in ((aliases or {}).get(name) or [name]):
        if alias and str(alias) in str(text):
            return True
    return False


def register_mentioned(fs: FactSet, tables: dict, text: str,
                       aliases: dict | None) -> None:
    """文本里点到的地点和物件才登记成槽位。没点到的名字不进候选。"""
    for kind in ("entity", "place", "symbol"):
        for name in tables.get(kind, []):
            if _name_in_text(text, name, aliases):
                fs.slot(name, kind)


_LEX_KEYS = ("goal", "at", "named", "knows", "phase", "event", "ended")
_CLOSED_REL = {"goal": "goal", "at": "at", "toward": "at", "named": "named",
               "knows": "knows", "phase": "phase", "occurred": "event",
               "ended": "ended"}


def closed_vocab(factsets: list) -> dict:
    """地点、目标、名字、知情、阶段、事件的封闭词表。

    对象不必出现在句子里，所以词表来自数据而不是本句。
    """
    buckets = {key: set() for key in _LEX_KEYS}
    for fs in factsets:
        for _sub, rel, obj, _val in fs.facts:
            key = _CLOSED_REL.get(RELATIONS[rel])
            if key:
                buckets[key].add(fs.slots[obj])
    return {key: sorted(values) for key, values in buckets.items()}


def lexicon(closed: dict | None) -> list:
    """封闭词表的固定顺序。嵌入按下标取，不按槽位号取。"""
    names = []
    seen = set()
    for key in _LEX_KEYS:
        for name in (closed or {}).get(key) or []:
            if name in seen:
                continue
            seen.add(name)
            names.append(str(name))
    return names


def register_closed(fs: FactSet, closed: dict | None) -> None:
    """把封闭词表里的地点和目标登记成槽位，候选才列得出它们。"""
    if not closed:
        return
    for name in closed.get("at") or ():
        fs.slot(str(name), "place")
    for key in ("goal", "named", "knows", "phase", "event", "ended"):
        for name in closed.get(key) or ():
            fs.slot(str(name), "symbol")


def candidate_space(fs: FactSet, relations, pos, closed: dict | None = None) -> list:
    """从全体实体长候选。物件仍要被这句话点到。

    主体不看有没有出现在句里：故事句经常只点出说话的那一个。
    ``at`` / ``toward`` 的对象是全部地点，``goal`` 的对象是目标词表。
    约定和行程的主体是 affair 槽，不是人物。
    对象类型是 entity 的关系，对象是其他实体。
    believes / has / seeks 的对象必须 ``pos >= 0``。knows 用封闭词表。
    ``has`` 的主体再加上世界，这样「钥匙找到了」不用先把世界写进句子。

    `relations` 只留训练里真的出现过新增的关系。不筛的话候选里有一半
    是永远不会发生的（debt / ally / fear ...）。
    """
    if relations is None:
        relations = RELATIONS
    closed = closed or {}
    goals = set(closed.get("goal") or ())
    mentioned = {index for index, position in enumerate(pos) if position >= 0}
    entities = [slot for slot, kind in fs.kind.items() if kind == "entity"]
    worlds = [slot for slot, kind in fs.kind.items() if kind == "world"]
    affairs = [slot for slot, kind in fs.kind.items() if kind == "affair"]
    out = []
    for rel_name in relations:
        expected, _, _ = KINDS[rel_name]
        rel = REL_ID[rel_name]
        # ended 的主体是世界。漏掉的话结束回合没有候选，事实写不出来。
        if rel_name in ("chapter", "bound", "occurred", "ended"):
            subjects = worlds
        elif rel_name == "has":
            subjects = entities + worlds
        elif rel_name in ("source", "target", "who", "toward", "phase"):
            subjects = affairs
        elif rel_name == "at":
            subjects = entities + [slot for slot in affairs
                                   if str(fs.slots[slot]).startswith("promise")]
        else:
            subjects = entities
        for sub in subjects:
            if expected == "self":
                objs = [fs.index["<self>"]] if "<self>" in fs.index else []
            elif rel_name == "goal":
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == "symbol" and fs.slots[slot] in goals and slot != sub]
            elif rel_name in ("at", "toward"):
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == "place" and slot != sub]
            elif rel_name == "knows":
                allowed = set(closed.get("knows") or ())
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == "symbol" and slot != sub
                        and (slot in mentioned or fs.slots[slot] in allowed)]
            elif rel_name in ("phase", "occurred", "named", "ended"):
                allowed = set(closed.get({"named": "named", "phase": "phase",
                                          "occurred": "event", "ended": "ended"}[rel_name]) or ())
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == "symbol" and fs.slots[slot] in allowed and slot != sub]
            elif expected == "entity":
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == "entity" and slot != sub]
            else:
                objs = [slot for slot, kind in fs.kind.items()
                        if kind == expected and slot in mentioned and slot != sub]
            for obj in objs:
                if any(f[0] == sub and f[1] == rel and f[2] == obj for f in fs.facts):
                    continue
                out.append((sub, rel, obj))
    return out


def event_vector(text: str, dim: int = D_EVENT) -> list:
    return text_signature(text, dim)


_VECTORIZER = None
_EVENT_CACHE: dict = {}


def use_vectorizer(vector) -> None:
    """换掉默认的 bigram 哈希。传 None 退回哈希。缓存按文本去重，重复句不重算。"""
    global _VECTORIZER, _EVENT_CACHE
    _VECTORIZER = vector
    _EVENT_CACHE = {}


def encode_event(text: str):
    cached = _EVENT_CACHE.get(text)
    if cached is not None:
        return cached
    if _VECTORIZER is not None:
        value = _VECTORIZER.transform([text])[0]
    else:
        value = np.array(event_vector(text))
    _EVENT_CACHE[text] = value
    return value


def event_dim() -> int:
    if _VECTORIZER is not None:
        return int(_VECTORIZER.transform([""]).shape[1])
    return D_EVENT


# ------------------------------------------------------------------ 实体链接
#
# 文本里说的是"小林""客人""她"，事实里存的是槽位号。不把这两边接起来，
# add 头就永远在猜"这条新事实属于谁"。链接本身不需要神经网络：
# 每个剧本给一份别名表（数据，不是参数），出现次数归一化就是链接强度。

SHOP_ALIASES = {
    "A": ["小林", "店员", "甲"],
    "B": ["客人", "乙", "她"],
    "C": ["店长", "丙"],
    "counter": ["柜台"],
    "front": ["门口"],
    "back": ["货架"],
    "phone": ["电话"],
    "A.key": ["钥匙"],
    "A.c": ["店长"],
    "key": ["钥匙"],
}

FATE_ALIASES = {
    "A": ["士郎", "卫宫"],
    "B": ["凛", "远坂"],
    "C": ["樱", "间桐"],
}


def link_vector(text: str, slots: list, aliases: dict | None) -> np.ndarray:
    """每个槽位在这段文本里的存在感，归一化到 0..1。没给别名表就全零。"""
    out = np.zeros(len(slots))
    if not aliases:
        return out
    # 没有别名表的槽位（物件、地点）就用它自己的名字去匹配——
    # 文本里写的"钥匙"本来就该连到那个槽位。
    counts = [float(sum(str(text).count(alias)
                        for alias in (aliases.get(name) or [name])))
              for name in slots]
    peak = max(counts) if counts else 0.0
    if peak <= 0:
        return out
    return np.array(counts) / peak


def mention_offsets(text: str, slots: list, aliases: dict | None) -> list:
    """被点到的槽位及其首次出现的字符位置。没点到的不返回。

    预处理渲染完要回读这句话，必须走这里，不能另写一套子串匹配。
    """
    found = []
    raw = str(text)
    for index, name in enumerate(slots):
        best = None
        for alias in ((aliases or {}).get(name) or [name]):
            position = raw.find(str(alias))
            if position >= 0 and (best is None or position < best):
                best = position
        if best is not None:
            found.append((index, best))
    return found


def local_window(text: str, names: list, aliases: dict | None, obj: int) -> np.ndarray:
    """地名首次出现之前的四个字。靠地名的字放在最后一列，没提到就是 -1。

    整句向量会把句式骨架记下来。地点分只看这四个字，离开、抵达、留在才分得开。
    """
    ids = np.full(LOCAL_WIDTH, -1, dtype=np.int64)
    found = {index: position for index, position in mention_offsets(text, names, aliases)}
    position = found.get(obj)
    if position is None:
        return ids
    start = max(0, position - LOCAL_WIDTH)
    chars = list(str(text)[start:position])
    for offset, char in enumerate(chars):
        ids[LOCAL_WIDTH - len(chars) + offset] = zlib.crc32(char.encode("utf-8")) % LOCAL_BUCKETS
    return ids


def first_mention(text: str, slots: list, aliases: dict | None) -> np.ndarray:
    """每个槽位在文本里第一次出现的位置（归一化）。没出现记 -1。

    词袋看不出方向。这里的位置不进特征，只决定候选走哪个输出头：
    主体更早走前向头，主体更晚走后向头。
    """
    out = np.full(len(slots), -1.0)
    if not text:
        return out
    scale = max(len(str(text)), 1)
    for index, position in mention_offsets(text, slots, aliases):
        out[index] = position / scale
    return out


def sample_from_step(before: FactSet, after: FactSet, text: str,
                     tables: dict, aliases: dict | None = None,
                     relations=None, closed: dict | None = None,
                     *, clock: int, event=None) -> dict:
    """一步的状态增量样本。

    两个 FactSet 的槽位编号是各自分配的，**必须先按名字对齐**，
    否则 after 里的 (A, at, back) 会被当成一个全新的槽位组合，
    增量就全错成 delete、几乎有没 add。
    """
    after_map = {}
    for sub, rel, obj, val in after.facts:
        key = (before.slot(after.slots[sub], after.kind[sub]), rel,
               before.slot(after.slots[obj], after.kind[obj]))
        after_map[key] = val

    # 函数性关系换对象时，旧事实仍标成 keep。删旧对象是 softmax 选中新对象时
    # 的事。若这里标成 delete，操作头会先把地点删掉，softmax 又还没学会补上。
    existing = {(sub, rel, obj) for sub, rel, obj, _val in before.facts}
    replaced = set()
    for sub, rel, obj in after_map:
        if KINDS[RELATIONS[rel]][2] and (sub, rel, obj) not in existing:
            replaced.add((sub, rel))

    ops, values = [], []
    for sub, rel, obj, val in before.facts:
        target = after_map.get((sub, rel, obj))
        if target is None and (sub, rel) in replaced:
            ops.append(0)
            values.append(val)
        elif target is None:
            ops.append(2)                       # delete
            values.append(val)
        elif target != val:
            ops.append(1)                       # set
            values.append(min(target, V - 1))
        else:
            ops.append(0)                       # keep
            values.append(val)

    register_closed(before, closed)
    register_mentioned(before, tables, text, aliases)
    names = list(before.slots)
    pos = first_mention(text, names, aliases)
    cands = candidate_space(before, relations, pos, closed)
    known = {c: 0.0 for c in cands}
    for triple in after_map:
        if triple in known:
            known[triple] = 1.0
    return {
        "facts": list(before.facts),
        "slots": len(before.slots),
        "kind": dict(before.kind),
        "names": list(before.slots),
        "event": encode_event(text) if event is None else event,
        "ops": ops,
        "values": values,
        "cands": cands,
        "add": [known[c] for c in cands],
        "link": link_vector(text, names, aliases),
        "pos": pos,
        "text": text,
        "aliases": aliases,
        "lex": {name: index for index, name in enumerate(lexicon(closed))},
        "clock": int(clock),
        "time": time_features(clock),
        "gold": sorted((k[0], k[1], k[2], v) for k, v in after_map.items()),
    }


def _clock_of(triple) -> int:
    """事实三元组的第 4 项是这一拍开始时的 clock。缺了就不是一步完整输入。"""
    if len(triple) < 4:
        raise ValueError("每一步都要带 clock")
    clock = triple[3]
    if isinstance(clock, bool) or not isinstance(clock, (int, np.integer)):
        raise TypeError(f"clock 必须是整数，收到 {clock!r}")
    return int(clock)


def samples_from_triples(triples: list, entities: list, tables: dict | None = None,
                         aliases: dict | None = None):
    """(状态, 下一个状态, 文本) 三元组 → 更新样本。两个世界共用同一条路径。"""
    if tables is None:
        tables = symbol_tables([from_slots_state(before, entities)
                                for before, _, _ in triples])
    samples = []
    for before, after, text in triples:
        if "clock" not in before:
            raise KeyError("状态缺少 clock")
        samples.append(sample_from_step(from_slots_state(before, entities),
                                        from_slots_state(after, entities), text, tables,
                                        aliases, clock=int(before["clock"])))
    return samples, tables


def samples_from_factsets(triples: list, tables: dict | None = None,
                          aliases: dict | None = None, closed: dict | None = None,
                          relations=None):
    """(FactSet, FactSet, 文本, clock) → 更新样本。绕开扁平字典那层有损转换。"""
    if tables is None:
        tables = symbol_tables([triple[0] for triple in triples])
    if closed is None:
        closed = closed_vocab([fs for triple in triples for fs in (triple[0], triple[1])])
    # 新增关系只统计训练里真出现过的。验证集必须沿用训练集的这份列表。
    if relations is None:
        added = set()
        for triple in triples:
            before, after = triple[0], triple[1]
            added |= {RELATIONS[f[1]] for f in after.facts if f not in set(before.facts)}
        relations = [name for name in RELATIONS if name in added] or list(RELATIONS)
    samples = []
    for triple in triples:
        before, after, text = triple[0], triple[1], triple[2]
        samples.append(sample_from_step(before, after, text, tables, aliases, relations,
                                        closed, clock=_clock_of(triple)))
    return samples, tables


def build_dataset(episodes: list, entities: list) -> list:
    """从模拟轨迹造 (状态, 文本, 下一个状态) 三元组。

    每个 event 记的是**这一拍开始前**的状态；下一拍开始前的状态就是这一步之后的状态，
    最后一拍用 episode 的 final。
    """
    states = []
    for episode in episodes:
        for event in episode["events"]:
            states.append(from_slots_state(dict(event["state"], clock=event["clock"]),
                                           entities))
    tables = symbol_tables(states)
    closed = closed_vocab(states)

    samples = []
    for episode in episodes:
        events = episode["events"]
        for index, event in enumerate(events):
            before_state = dict(event["state"], clock=event["clock"])
            if index + 1 < len(events):
                nxt = events[index + 1]
                after_state = dict(nxt["state"], clock=nxt["clock"])
            else:
                final = dict(episode.get("final") or {})
                after_state = dict(final, clock=final.get("clock", 0))
            before = from_slots_state(before_state, entities)
            after = from_slots_state(after_state, entities)
            samples.append(sample_from_step(before, after, event["text"], tables,
                                            SHOP_ALIASES, closed=closed,
                                            clock=int(event["clock"])))
    return samples, tables


# ------------------------------------------------------------------ 模型

def init_params(seed: int = 0, dim: int = 32, hidden: int = 48,
                event_dim_override: int | None = None) -> dict:
    rng = np.random.default_rng(seed)
    d_event = event_dim_override or event_dim()
    return {
        "rel_emb": rng.normal(0, 0.1, (len(RELATIONS), dim)),
        "val_emb": rng.normal(0, 0.1, (V, dim)),
        # 第三段是对象词嵌入。没有词表时这一段是 0，地点仍然靠关系名分不开。
        "W1": rng.normal(0, math.sqrt(2 / (3 * dim)), (3 * dim, hidden)),
        "b1": np.zeros(hidden),
        # 第二跳：at / knows 用「事实向量 + 主体槽」重写后，池化到地点或信息槽。
        "Wh": rng.normal(0, math.sqrt(2 / (2 * hidden)), (2 * hidden, hidden)),
        "bh": np.zeros(hidden),
        "We": rng.normal(0, math.sqrt(2 / d_event), (d_event, hidden)),
        "W2": rng.normal(0, math.sqrt(2 / (hidden * 4)), (hidden * 4, hidden)),
        "b2": np.zeros(hidden),
        "Wop": rng.normal(0, math.sqrt(2 / hidden), (hidden, 3)),
        "bop": np.zeros(3),
        "Wv": rng.normal(0, math.sqrt(2 / hidden), (hidden, V)),
        "bv": np.zeros(V),
        # 对象槽位向量后面再接一个 dim：封闭词表里的目标/地点有自己的嵌入。
        # 没人指向的目标槽位池化出来都是 0，不接这列的话 help 和 leave 是同一个候选。
        # 末尾两维是「人和地点是否同句、两者在句中的距离」。方向头只有三档，分不开两个地点。
        "W3": rng.normal(0, math.sqrt(2 / (hidden * 3 + dim * 2 + 2)),
                        (hidden * 3 + dim * 2 + 2, hidden)),
        "b3": np.zeros(hidden),
        # 三列分别是自反、主体在前、主体在后。方向由候选结构选定，不跟整句向量混在一起学。
        "Wad": rng.normal(0, math.sqrt(2 / hidden), (hidden, 3)),
        "bad": np.zeros(3),
        # at 的地点分不看整句，只看地名前面四个字的嵌入。
        "local_emb": rng.normal(0, 0.1, (LOCAL_BUCKETS, LOCAL_DIM)),
        "W_local": rng.normal(0, math.sqrt(2 / (LOCAL_WIDTH * LOCAL_DIM)),
                              (LOCAL_WIDTH * LOCAL_DIM, hidden)),
        "b_local": np.zeros(hidden),
        # 时间加在句子向量上，从 0 开始。随机初始化会把同一句在不同拍拆成不同输入，
        # 招呼只在第 0 拍见过「见过面」，后面的拍就写不出来。
        "Wt": np.zeros((TIME_DIM, hidden)),
        "dim": dim,
        "hidden": hidden,
        "add_threshold": 0.9,
    }


def _pad(samples: list, max_slots: int | None = None):
    """把一批样本打成 (F, C) 矩阵。事实与候选各自拼接，用分段起点标记归属。"""
    if max_slots is None:
        max_slots = max(sample["slots"] for sample in samples)
    fact_idx, fact_val, fact_mask, fact_lex = [], [], [], []
    fact_starts = []
    fact_link = []
    cand_dir, cand_func, cand_lex, cand_gap = [], [], [], []
    cand_local, cand_use_local = [], []
    cand_idx, cand_mask, cand_starts = [], [], []
    events, times = [], []
    ops, values = [], []
    f_off = c_off = 0
    for sample in samples:
        fact_starts.append(f_off)
        lex = sample.get("lex") or {}
        names = sample.get("names") or []
        for sub, rel, obj, val in sample["facts"]:
            fact_idx.append((sub, rel, obj))
            fact_val.append(val)
            fact_mask.append(1.0)
            fact_lex.append(lex.get(names[obj], -1) if obj < len(names) else -1)
        ops.extend(sample["ops"])
        values.extend(sample["values"])
        link = sample.get("link")
        if link is None:
            link = np.zeros(sample["slots"])
        for sub, _, obj, _ in sample["facts"]:
            fact_link.append((float(link[sub]), float(link[obj])))
        f_off += len(sample["facts"])

        cand_starts.append(c_off)
        pos = sample["pos"]
        for (sub, rel, obj), hit in zip(sample["cands"], sample["add"]):
            cand_idx.append((sub, rel, obj))
            cand_mask.append(hit)
            cand_lex.append(lex.get(names[obj], -1) if obj < len(names) else -1)
            expected, _, functional = KINDS[RELATIONS[rel]]
            cand_func.append(1 if functional else 0)
            if expected == "self" or pos[sub] < 0 or pos[obj] < 0:
                cand_dir.append(0)
                cand_gap.append((0.0, 0.0))
            elif pos[sub] <= pos[obj]:
                cand_dir.append(1)
                cand_gap.append((1.0, float(pos[obj] - pos[sub])))
            else:
                cand_dir.append(2)
                cand_gap.append((1.0, float(pos[obj] - pos[sub])))
            # 地点模型默认只看地名前面的字。full_event 让这一拍的地点候选读整句，
            # 教会章的指令要靠整句区分「谁去」。不设这个标记时地点头与原来一致。
            use_local = (RELATIONS[rel] == "at"
                         and (sample.get("kind") or {}).get(sub) == "entity"
                         and not sample.get("full_event"))
            cand_use_local.append(1.0 if use_local else 0.0)
            if use_local:
                cand_local.append(local_window(sample.get("text") or "", names, sample.get("aliases"), obj))
            else:
                cand_local.append(np.full(LOCAL_WIDTH, -1, dtype=np.int64))
        c_off += len(sample["cands"])
        events.append(sample["event"])
        times.append(sample["time"])

    return {
        "fact_idx": np.array(fact_idx, dtype=np.int64).reshape(-1, 3),
        "fact_val": np.array(fact_val, dtype=np.int64),
        "fact_mask": np.array(fact_mask),
        "fact_lex": np.array(fact_lex, dtype=np.int64),
        "fact_starts": np.array(fact_starts, dtype=np.int64),
        "cand_idx": np.array(cand_idx, dtype=np.int64).reshape(-1, 3),
        "cand_label": np.array(cand_mask),
        "fact_link": np.array(fact_link).reshape(-1, 2),
        "cand_dir": np.array(cand_dir, dtype=np.int64),
        "cand_func": np.array(cand_func, dtype=np.int64),
        "cand_lex": np.array(cand_lex, dtype=np.int64),
        "cand_gap": np.array(cand_gap, dtype=np.float64).reshape(-1, 2),
        "cand_local": np.array(cand_local, dtype=np.int64).reshape(-1, LOCAL_WIDTH),
        "cand_use_local": np.array(cand_use_local, dtype=np.float64),
        "cand_starts": np.array(cand_starts, dtype=np.int64),
        "event": np.array(events),
        "time": np.array(times),
        "ops": np.array(ops, dtype=np.int64),
        "values": np.array(values, dtype=np.int64),
        "max_slots": max_slots,
        "n_samples": len(samples),
    }


def _lex_rows(ids, params):
    """词表下标 → 嵌入行。-1 或没有词表时是 0，不另造一个「未知」向量。"""
    dim = int(params["dim"])
    rows = np.zeros((len(ids), dim))
    table = params.get("lex_emb")
    if table is None or len(ids) == 0:
        return rows
    known = ids >= 0
    if np.any(known):
        rows[known] = table[ids[known]]
    return rows


def _local_hidden(params, ids):
    """四个字的嵌入拼起来，投到和句子向量一样的宽度。没提到的字是 0。"""
    width, dim = ids.shape[1], params["local_emb"].shape[1]
    gathered = np.zeros(ids.shape + (dim,))
    known = ids >= 0
    if np.any(known):
        gathered[known] = params["local_emb"][ids[known]]
    flat = gathered.reshape(len(ids), width * dim)
    return flat @ params["W_local"] + params["b_local"], flat


def forward(params, batch):
    fi, fv = batch["fact_idx"], batch["fact_val"]
    ci = batch["cand_idx"]
    # 句子是输入本身，时间是这一拍的时刻和「向前一格」。两条都进 e。
    e = batch["event"] @ params["We"] + batch["time"] @ params["Wt"]
    width = batch["max_slots"]

    rel, val = params["rel_emb"][fi[:, 1]], params["val_emb"][fv]
    fact_lex = _lex_rows(batch["fact_lex"], params)
    h1 = np.maximum(np.concatenate([rel, val, fact_lex], axis=1) @ params["W1"] + params["b1"], 0)

    # 槽位编号只在样本内有意义。不按样本错开的话，一个批次里所有人的 0 号槽会加到同一行。
    owner = (np.repeat(np.arange(batch["n_samples"]), np.diff(
        np.append(batch["fact_starts"], len(fi))))
             if len(fi) else np.zeros(0, dtype=np.int64))
    c_owner = (np.repeat(np.arange(batch["n_samples"]), np.diff(
        np.append(batch["cand_starts"], len(ci))))
               if len(ci) else np.zeros(0, dtype=np.int64))
    slot = np.zeros((batch["n_samples"] * width, params["hidden"]))
    count = np.zeros(batch["n_samples"] * width)
    if len(fi):
        for col in (0, 2):
            rows = fi[:, col] + owner * width
            np.add.at(slot, rows, h1)
            np.add.at(count, rows, 1.0)
    slot = slot / np.maximum(count, 1.0)[:, None]

    # 第二跳只改写 at / knows 的对象槽。人物槽仍是自己事实的平均，不被地点盖掉。
    hop_ids = [REL_ID[name] for name in ("at", "knows") if name in REL_ID]
    hop_mask = np.isin(fi[:, 1], hop_ids) if len(fi) else np.zeros(0, dtype=bool)
    if len(fi):
        x_hop = np.concatenate([h1, slot[fi[:, 0] + owner * width]], axis=1)
    else:
        x_hop = np.zeros((0, params["hidden"] * 2))
    h_edge = np.maximum(x_hop @ params["Wh"] + params["bh"], 0)
    hop_count = np.zeros(batch["n_samples"] * width)
    slot_obj = slot.copy()
    if len(fi) and np.any(hop_mask):
        pooled = np.zeros_like(slot)
        rows = fi[hop_mask, 2] + owner[hop_mask] * width
        np.add.at(pooled, rows, h_edge[hop_mask])
        np.add.at(hop_count, rows, 1.0)
        got = hop_count > 0
        slot_obj[got] = pooled[got] / hop_count[got, None]

    e_fact = e[owner] if len(fi) else np.zeros((0, params["hidden"]))
    if len(fi):
        x2 = np.concatenate([h1, slot[fi[:, 0] + owner * width],
                             slot_obj[fi[:, 2] + owner * width], e_fact], axis=1)
    else:
        x2 = np.zeros((0, params["hidden"] * 4))
    h2 = np.maximum(x2 @ params["W2"] + params["b2"], 0)
    logits_op = h2 @ params["Wop"] + params["bop"]
    logits_val = h2 @ params["Wv"] + params["bv"]

    if len(ci):
        e_cand = e[c_owner]
        use_local = batch["cand_use_local"] > 0
        local_h, local_flat = _local_hidden(params, batch["cand_local"])
        e_at = e_cand.copy()
        e_at[use_local] = local_h[use_local]
        lex = np.zeros((len(ci), params["dim"]))
        lex_ids = batch["cand_lex"]
        known = lex_ids >= 0
        if "lex_emb" in params and np.any(known):
            lex[known] = params["lex_emb"][lex_ids[known]]
        x3 = np.concatenate([slot[ci[:, 0] + c_owner * width], params["rel_emb"][ci[:, 1]],
                             slot_obj[ci[:, 2] + c_owner * width], lex, e_at,
                             batch["cand_gap"]], axis=1)
        h3 = np.maximum(x3 @ params["W3"] + params["b3"], 0)
        dirs = batch["cand_dir"]
        logits_add = np.sum(h3 * params["Wad"][:, dirs].T, axis=1) + params["bad"][dirs]
        lex_h = lex @ params["Blex"].T if "Blex" in params else np.zeros_like(e_cand)
        # 人物地点不再加整句和地点词的那一项，避免句式骨架盖过地名前面的字。
        pair_e = e_cand.copy()
        pair_e[use_local] = 0.0
        logits_add = logits_add + np.sum(pair_e * lex_h, axis=1)
    else:
        x3 = np.zeros((0, params["W3"].shape[0]))
        h3 = np.zeros((0, params["hidden"]))
        logits_add = np.zeros(0)

    return {"slot": slot, "h1": h1, "h2": h2, "h3": h3, "x2": x2, "x3": x3,
            "logits_op": logits_op, "logits_val": logits_val, "logits_add": logits_add,
            "e": e, "count": count, "x_hop": x_hop, "h_edge": h_edge,
            "hop_mask": hop_mask, "hop_count": hop_count,
            "lex": lex if len(ci) else np.zeros((0, params["dim"])),
            "lex_h": lex_h if len(ci) else np.zeros((0, params["hidden"])),
            "local_flat": local_flat if len(ci) else np.zeros((0, LOCAL_WIDTH * LOCAL_DIM)),
            "local_use": use_local if len(ci) else np.zeros(0, dtype=bool)}


def _softmax(x, axis=-1):
    x = x - x.max(axis=axis, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=axis, keepdims=True)


def dataset_pos_weight(samples) -> float:
    """多值关系的负正比。在整个训练集上算一次，训练过程中不再按批次改。

    按批次重算会让每个批次的分数尺度不一样，排序被批次组成带着走。
    函数性关系走 softmax，不进这个权重。
    """
    positive = negative = 0
    for sample in samples:
        for label, cand in zip(sample["add"], sample["cands"]):
            if KINDS[RELATIONS[cand[1]]][2]:
                continue
            if label > 0:
                positive += 1
            else:
                negative += 1
    return negative / max(positive, 1)


def dataset_func_weight(samples) -> float:
    """函数性组里「有变化」相对「不变」的倍数。全训练集算一次。

    一拍里几十个 (角色, 字段) 组里通常只有一两组合法地改了。组与组等权时，
    「不变」的梯度把所有候选 logit 压到 0 以下，网络于是一拍都不写。
    有变化的组按这个倍数加权，两组的总梯度才回到同一量级。
    """
    positive = negative = 0
    for sample in samples:
        groups: dict = {}
        for label, cand in zip(sample["add"], sample["cands"]):
            if not KINDS[RELATIONS[cand[1]]][2]:
                continue
            key = (cand[0], cand[1])
            groups[key] = groups.get(key, False) or label > 0
        for changed in groups.values():
            if changed:
                positive += 1
            else:
                negative += 1
    return negative / max(positive, 1)


def _add_loss(logit_add, add_label, cand_func, ci, c_owner, pos_weight=None,
              func_weight=None):
    """多值关系逐条 sigmoid；函数性关系在同一 (样本, 主体, 关系) 上 softmax。

    softmax 的第 0 项是「不变」，logit 固定为 0，没有参数。选中某个对象的梯度
    只回到那一条候选。多值关系的正例权重、函数性组里「有变化」的权重，
    都由调用方给定，是训练集上的固定值。
    """
    d_add = np.zeros(len(logit_add))
    if len(logit_add) == 0:
        return 0.0, d_add

    loss_multi = 0.0
    multi = cand_func == 0
    if np.any(multi):
        label = add_label[multi]
        logit = logit_add[multi]
        prob = 1.0 / (1.0 + np.exp(-logit))
        if pos_weight is None:
            positives = float((label > 0).sum())
            negatives = float((label <= 0).sum())
            pos_w = negatives / max(positives, 1.0)
        else:
            pos_w = float(pos_weight)
        weights = np.where(label > 0, pos_w, 1.0)
        wsum = float(weights.sum())
        loss_multi = float((-(label * np.log(prob + 1e-12)
                              + (1.0 - label) * np.log(1.0 - prob + 1e-12)) * weights).sum() / wsum)
        d_add[multi] = (prob - label) * weights / wsum

    groups: dict = {}
    for row in np.flatnonzero(cand_func == 1):
        key = (int(c_owner[row]), int(ci[row, 0]), int(ci[row, 1]))
        groups.setdefault(key, []).append(int(row))
    loss_func = 0.0
    if groups:
        weight_sum = 0.0
        for rows in groups.values():
            rows_arr = np.array(rows, dtype=np.int64)
            logits = np.concatenate([[0.0], logit_add[rows_arr]])
            prob = _softmax(logits)
            positives = np.flatnonzero(add_label[rows_arr] > 0)
            target = 1 + int(positives[0]) if len(positives) else 0
            weight = float(func_weight) if func_weight is not None and len(positives) else 1.0
            weight_sum += weight
            loss_func -= weight * float(np.log(prob[target] + 1e-12))
            grad = prob.copy()
            grad[target] -= 1.0
            d_add[rows_arr] += weight * grad[1:]
        loss_func /= weight_sum
        d_add[cand_func == 1] /= weight_sum
    return loss_multi + loss_func, d_add


def loss_and_grads(params, batch, pos_weight=None, func_weight=None):
    out = forward(params, batch)
    ops, values = batch["ops"], batch["values"]
    fi, ci = batch["fact_idx"], batch["cand_idx"]
    n_facts = max(len(ops), 1)

    prob_op = _softmax(out["logits_op"])
    # keep 占 93% 的事实，不加类权重的话网络会学成"全部 keep"，
    # change_acc 永远是 0。按批内频率取倒数加权。
    counts = np.bincount(ops, minlength=3).astype(np.float64) + 1.0
    class_w = counts.sum() / (3.0 * counts)
    row_w = class_w[ops]
    loss_op = -(row_w * np.log(prob_op[np.arange(len(ops)), ops] + 1e-12)).sum() / row_w.sum()

    set_rows = np.where(ops == 1)[0]
    prob_val = _softmax(out["logits_val"])
    loss_val = (-np.log(prob_val[set_rows, values[set_rows]] + 1e-12).sum()
                / max(len(set_rows), 1)) if len(set_rows) else 0.0

    add_label = batch["cand_label"]
    logit_add = out["logits_add"]
    owners = (np.repeat(np.arange(batch["n_samples"]), np.diff(
        np.append(batch["cand_starts"], len(ci))))
              if len(ci) else np.zeros(0, dtype=np.int64))
    loss_add, d_add = _add_loss(logit_add, add_label, batch["cand_func"], ci,
                                owners, pos_weight, func_weight)

    total = loss_op + 0.5 * loss_val + loss_add
    grads = {key: np.zeros_like(value) for key, value in params.items()
             if isinstance(value, np.ndarray)}
    h = params["hidden"]
    d_slot = np.zeros_like(out["slot"])
    d_slot_obj = np.zeros_like(out["slot"])
    d_e = np.zeros_like(out["e"])

    owner = np.repeat(np.arange(batch["n_samples"]),
                      np.diff(np.append(batch["fact_starts"], len(fi)))) if len(fi) else []
    c_owner = np.repeat(np.arange(batch["n_samples"]),
                        np.diff(np.append(batch["cand_starts"], len(ci)))) if len(ci) else []

    d_op = prob_op.copy()
    d_op[np.arange(len(ops)), ops] -= 1.0
    d_op *= row_w[:, None] / row_w.sum()
    grads["Wop"] = out["h2"].T @ d_op
    grads["bop"] = d_op.sum(0)
    d_h2 = d_op @ params["Wop"].T

    if len(set_rows):
        d_val = prob_val.copy()
        d_val[np.arange(len(prob_val)), values] -= 1.0
        keep_rows = np.zeros(len(ops))
        keep_rows[set_rows] = 1.0
        d_val *= (keep_rows / max(len(set_rows), 1))[:, None] * 0.5
        grads["Wv"] = out["h2"].T @ d_val
        grads["bv"] = d_val.sum(0)
        d_h2 = d_h2 + d_val @ params["Wv"].T

    d_h3 = np.zeros_like(out["h3"])
    if len(ci):
        dirs = batch["cand_dir"]
        for direction in range(3):
            rows = np.where(dirs == direction)[0]
            if len(rows) == 0:
                continue
            grads["Wad"][:, direction] = out["h3"][rows].T @ d_add[rows]
            grads["bad"][direction] = d_add[rows].sum()
            d_h3[rows] = d_add[rows, None] * params["Wad"][:, direction]

    d_pre2 = d_h2 * (out["h2"] > 0)
    grads["W2"] = out["x2"].T @ d_pre2
    grads["b2"] = d_pre2.sum(0)
    d_x2 = d_pre2 @ params["W2"].T
    if len(fi):
        width = batch["max_slots"]
        fact_rows_s = fi[:, 0] + owner * width
        fact_rows_o = fi[:, 2] + owner * width
        np.add.at(d_slot, fact_rows_s, d_x2[:, h:2 * h])
        np.add.at(d_slot_obj, fact_rows_o, d_x2[:, 2 * h:3 * h])
        np.add.at(d_e, owner, d_x2[:, 3 * h:])

    d_pre3 = d_h3 * (out["h3"] > 0)
    grads["W3"] = out["x3"].T @ d_pre3
    grads["b3"] = d_pre3.sum(0)
    d_x3 = d_pre3 @ params["W3"].T
    dim = params["dim"]
    d_rel_extra = np.zeros_like(params["rel_emb"])
    if len(ci):
        width = batch["max_slots"]
        # x3 = [slot[subj](h), rel_emb(dim), slot[obj](h), lex(dim), e(h)]
        np.add.at(d_slot, ci[:, 0] + c_owner * width, d_x3[:, :h])
        np.add.at(d_rel_extra, ci[:, 1], d_x3[:, h:h + dim])
        np.add.at(d_slot_obj, ci[:, 2] + c_owner * width, d_x3[:, h + dim:2 * h + dim])
        d_lex = d_x3[:, 2 * h + dim:2 * h + 2 * dim]
        if "Blex" in params:
            lex_h = out["lex_h"]
            sent = out["e"][c_owner]
            if len(out["local_use"]):
                sent = sent.copy()
                sent[out["local_use"]] = 0.0
            d_lex_h = d_add[:, None] * sent
            grads["Blex"] += d_lex_h.T @ out["lex"]
            d_lex = d_lex + d_lex_h @ params["Blex"]
            sentence_pair = lex_h.copy()
            if len(out["local_use"]):
                sentence_pair[out["local_use"]] = 0.0
            np.add.at(d_e, c_owner, d_add[:, None] * sentence_pair)
        if "lex_emb" in params:
            known = batch["cand_lex"] >= 0
            np.add.at(grads["lex_emb"], batch["cand_lex"][known], d_lex[known])
        d_ctx = d_x3[:, 2 * h + 2 * dim:3 * h + 2 * dim]
        if len(out["local_use"]):
            kept = d_ctx.copy()
            kept[out["local_use"]] = 0.0
            np.add.at(d_e, c_owner, kept)
            d_loc = d_ctx[out["local_use"]]
            flat = out["local_flat"][out["local_use"]]
            grads["W_local"] += flat.T @ d_loc
            grads["b_local"] += d_loc.sum(0)
            d_flat = d_loc @ params["W_local"].T
            d_chars = d_flat.reshape(-1, LOCAL_WIDTH, LOCAL_DIM)
            ids = batch["cand_local"][out["local_use"]]
            known_char = ids >= 0
            if np.any(known_char):
                np.add.at(grads["local_emb"], ids[known_char], d_chars[known_char])
        else:
            np.add.at(d_e, c_owner, d_ctx)

    # 没被第二跳重写的对象槽，梯度走第一跳的平均。被重写的走 h_edge。
    received = out["hop_count"] > 0
    d_slot = d_slot + d_slot_obj * (~received)[:, None]
    d_h_edge = np.zeros_like(out["h_edge"])
    if len(fi) and np.any(out["hop_mask"]):
        rows = fact_rows_o[out["hop_mask"]]
        inv_hop = 1.0 / np.maximum(out["hop_count"][rows], 1.0)
        np.add.at(d_h_edge, np.flatnonzero(out["hop_mask"]),
                  d_slot_obj[rows] * inv_hop[:, None])
    d_pre_h = d_h_edge * (out["h_edge"] > 0)
    grads["Wh"] = out["x_hop"].T @ d_pre_h
    grads["bh"] = d_pre_h.sum(0)
    d_x_hop = d_pre_h @ params["Wh"].T

    d_h1 = np.zeros_like(out["h1"])
    if len(fi):
        d_h1 += d_x2[:, :h]
        d_h1 += d_x_hop[:, :h]
        np.add.at(d_slot, fact_rows_s, d_x_hop[:, h:])
        inv = 1.0 / np.maximum(out["count"], 1.0)
        d_h1 += d_slot[fact_rows_s] * inv[fact_rows_s][:, None]
        d_h1 += d_slot[fact_rows_o] * inv[fact_rows_o][:, None]

    d_pre1 = d_h1 * (out["h1"] > 0)
    fact_lex = _lex_rows(batch["fact_lex"], params)
    concat_input = np.concatenate([params["rel_emb"][fi[:, 1]],
                                   params["val_emb"][batch["fact_val"]], fact_lex], axis=1)
    grads["W1"] = concat_input.T @ d_pre1
    grads["b1"] = d_pre1.sum(0)
    d_concat = d_pre1 @ params["W1"].T
    if len(fi):
        np.add.at(grads["rel_emb"], fi[:, 1], d_concat[:, :dim])
        np.add.at(grads["val_emb"], batch["fact_val"], d_concat[:, dim:2 * dim])
        if "lex_emb" in params:
            known = batch["fact_lex"] >= 0
            np.add.at(grads["lex_emb"], batch["fact_lex"][known], d_concat[known, 2 * dim:])
    grads["rel_emb"] += d_rel_extra
    grads["We"] = batch["event"].T @ d_e
    grads["Wt"] = batch["time"].T @ d_e

    return total, grads, {"op": float(loss_op), "val": float(loss_val),
                          "add": float(loss_add)}, out


class Adam:
    def __init__(self, params, lr=3e-3, b1=0.9, b2=0.999, eps=1e-8, wd=1e-5):
        self.params, self.lr, self.b1, self.b2, self.eps, self.wd = params, lr, b1, b2, eps, wd
        self.m = {k: np.zeros_like(v) for k, v in params.items() if isinstance(v, np.ndarray)}
        self.v = {k: np.zeros_like(v) for k, v in self.m.items()}
        self.t = 0

    def step(self, grads):
        self.t += 1
        for key, grad in grads.items():
            if self.wd and grad.ndim > 1:
                grad = grad + self.wd * self.params[key]
            self.m[key] = self.b1 * self.m[key] + (1 - self.b1) * grad
            self.v[key] = self.b2 * self.v[key] + (1 - self.b2) * grad * grad
            m_hat = self.m[key] / (1 - self.b1 ** self.t)
            v_hat = self.v[key] / (1 - self.b2 ** self.t)
            self.params[key] -= self.lr * m_hat / (np.sqrt(v_hat) + self.eps)


# ------------------------------------------------------------------ 训练/评测

def split(samples, seed=0, train=0.7, val=0.15):
    rng = random.Random(seed)
    order = list(range(len(samples)))
    rng.shuffle(order)
    n, a = len(order), int(len(order) * train)
    b = int(len(order) * (train + val))
    return ([samples[i] for i in order[:a]], [samples[i] for i in order[a:b]],
            [samples[i] for i in order[b:]])


def _batches(samples, size, rng):
    order = list(range(len(samples)))
    rng.shuffle(order)
    for start in range(0, len(order), size):
        yield [samples[i] for i in order[start:start + size]]


def _attach_lex(params, samples, seed: int) -> None:
    """封闭词表的嵌入。没人占着的目标槽位池化后都是 0，靠这张表才能分开。"""
    n_lex = 0
    for sample in samples:
        lex = sample.get("lex") or {}
        if lex:
            n_lex = max(n_lex, max(lex.values()) + 1)
    if n_lex and "lex_emb" not in params:
        rng = np.random.default_rng(seed)
        dim = int(params["dim"])
        hidden = int(params["hidden"])
        params["lex_emb"] = rng.normal(0, 0.1, (n_lex, dim))
        # 句子向量和名字嵌入的双线性项。只拼接的话，两个空目标的分差与句子无关。
        params["Blex"] = rng.normal(0, math.sqrt(2 / dim), (hidden, dim))


def train_model(params, train_samples, val_samples, epochs=12, lr=3e-3,
                batch_size=64, seed=0, verbose=True, rank=None):
    _attach_lex(params, train_samples, seed)
    opt = Adam(params, lr=lr)
    rng = random.Random(seed)
    pos_weight = dataset_pos_weight(train_samples)
    func_weight = dataset_func_weight(train_samples)
    params["pos_weight"] = pos_weight
    params["func_weight"] = func_weight
    # fact-F1 奖励「什么都不改」。有变化的轮次按 add-F1 留，打平时才看 fact-F1。
    best = (None, (-1.0, -1.0))
    for epoch in range(1, epochs + 1):
        losses = []
        for chunk in _batches(train_samples, batch_size, rng):
            batch = _pad(chunk)
            loss, grads, _, _ = loss_and_grads(params, batch, pos_weight, func_weight)
            opt.step(grads)
            losses.append(loss)
        metrics = evaluate(params, val_samples)
        if verbose:
            print(f"  epoch {epoch:2d} loss {np.mean(losses):.4f} "
                  f"change-acc {metrics['change_acc']:.3f} fact-F1 {metrics['fact_f1']:.3f} "
                  f"add-F1 {metrics['add_f1']:.3f}")
        # rank 由调用方给出本轮要守的数。地点绑定用验证集上的移动精确率，不用 add-F1。
        score = rank(params) if rank else (metrics["add_f1"], metrics["fact_f1"])
        if score > best[1]:
            best = ({k: (v.copy() if isinstance(v, np.ndarray) else v)
                     for k, v in params.items()}, score)
    if best[0]:
        params.update(best[0])
    calibrate_threshold(params, val_samples)
    return params


def _betacf(a, b, x, eps=1e-12, max_iter=200):
    """不完全贝塔的连分式。给 Clopper-Pearson 下界用，不引入 scipy。"""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(x, a, b):
    """正则化不完全贝塔 I_x(a, b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_beta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    if x < (a + 1.0) / (a + b + 2.0):
        front = math.exp(math.log(x) * a + math.log(1.0 - x) * b - log_beta) / a
        return front * _betacf(a, b, x)
    front = math.exp(math.log(1.0 - x) * b + math.log(x) * a - log_beta) / b
    return 1.0 - front * _betacf(b, a, 1.0 - x)


def clopper_lower(hits: int, trials: int, alpha: float = 0.05) -> float:
    """精确率的 Clopper-Pearson 下界。命中数为 0 时下界是 0。"""
    if trials <= 0 or hits <= 0:
        return 0.0
    hits = min(int(hits), int(trials))
    # I_p(hits, trials-hits+1) = alpha/2
    target = alpha / 2.0
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _betainc(mid, hits, trials - hits + 1) < target:
            lo = mid
        else:
            hi = mid
    return lo


def _threshold_for(probs, labels, target: float) -> float:
    """取召回最高、且精确率下界不低于 target 的阈值。没有这样的点就不写。"""
    positives = float((labels > 0).sum())
    if positives <= 0 or len(probs) == 0:
        return 1.0
    best = None
    for threshold in np.linspace(0.05, 0.99, 95):
        chosen = probs >= threshold
        trials = int(chosen.sum())
        if trials == 0:
            continue
        hits = int(np.logical_and(chosen, labels > 0).sum())
        lower = clopper_lower(hits, trials)
        recall = hits / positives
        if lower + 1e-12 >= target and (best is None or recall > best[0]):
            best = (recall, float(threshold))
    return 1.0 if best is None else best[1]


def _multi_winners(batch, probs):
    """每一拍的多值候选只留概率最高的一条，以及它是不是金标。"""
    starts = batch["cand_starts"]
    ends = np.append(starts[1:], len(batch["cand_idx"]))
    chosen_p, chosen_y = [], []
    for start, end in zip(starts, ends):
        rows = [row for row in range(int(start), int(end)) if batch["cand_func"][row] == 0]
        if not rows:
            continue
        best = max(rows, key=lambda row: probs[row])
        chosen_p.append(probs[best])
        chosen_y.append(batch["cand_label"][best])
    return np.array(chosen_p), np.array(chosen_y)


def calibrate_threshold(params, samples, target=0.95):
    """多值关系共用一个写入阈值，作用在每一拍的最高分那条上。

    用精确率的 Clopper-Pearson 下界，不用点估计。下界不低于 target 的阈值里
    取召回最高的。一个都没有，阈值记为 1，多值关系不写入。
    落选的候选不进标定：它们和最高分是同一次选择，不是另一条事实。
    """
    params["add_threshold"] = 1.0
    params["add_thresholds"] = {}
    if not samples:
        return 1.0
    batch = _pad(samples)
    if len(batch["cand_idx"]) == 0:
        return 1.0
    if not np.any(batch["cand_func"] == 0):
        return 1.0
    out = forward(params, batch)
    probs = 1.0 / (1.0 + np.exp(-out["logits_add"]))
    chosen_p, chosen_y = _multi_winners(batch, probs)
    chosen = _threshold_for(chosen_p, chosen_y, target)
    params["add_threshold"] = chosen
    return chosen


def apply_prediction(sample, params, threshold=None, multi_scope=None):
    """把网络输出写成事实集合。

    多值关系过阈值才写入。函数性关系在同一 (主体, 关系) 上只留一个对象，
    和「不变」比较；选中新对象时删掉这条关系上的旧事实。
    """
    default = float(params.get("add_threshold", 1.0) if threshold is None else threshold)
    batch = _pad([sample])
    out = forward(params, batch)
    ops = _softmax(out["logits_op"]).argmax(-1)
    vals = _softmax(out["logits_val"]).argmax(-1)
    logits = out["logits_add"]
    probs = 1.0 / (1.0 + np.exp(-logits)) if len(logits) else logits
    facts = set()
    for row, (sub, rel, obj, val) in enumerate(sample["facts"]):
        if ops[row] == 0:
            facts.add((sub, rel, obj, val))
        elif ops[row] == 1:
            facts.add((sub, rel, obj, int(vals[row])))

    groups = {}
    pending = []
    multi_rows = []
    for row, triple in enumerate(sample["cands"]):
        _, _, functional = KINDS[RELATIONS[triple[1]]]
        if functional:
            groups.setdefault((triple[0], triple[1]), []).append(row)
        else:
            multi_rows.append(row)
    # turn：全场只留最高的一条。地点模型用它挡住「同一件事写到每个人身上」。
    # edge：每个 (关系, 对象) 只留最高的主体。教会章一回合要同时新增见闻和事件，
    # 两条的对象不同，不能再全场只留一条。没指定时仍是 turn，地点头不变。
    scope = multi_scope or params.get("multi_scope") or "turn"
    if scope == "edge":
        buckets = {}
        for row in multi_rows:
            triple = sample["cands"][row]
            buckets.setdefault((triple[1], triple[2]), []).append(row)
        for rows in buckets.values():
            best = max(rows, key=lambda row: float(probs[row]))
            if float(probs[best]) >= default:
                facts.add((*sample["cands"][best], 1))
    else:
        multi_best = None
        for row in multi_rows:
            if multi_best is None or probs[row] > probs[multi_best]:
                multi_best = row
        if multi_best is not None and float(probs[multi_best]) >= default:
            facts.add((*sample["cands"][multi_best], 1))
    # 不变项的 logit 固定是 0。move_margin 是在此之上还要高出的分数，验证集上冻住。
    margin = float(params.get("move_margin") or 0.0)
    drop = set()
    for key, rows in groups.items():
        scores = logits[rows]
        best = int(np.argmax(scores))
        if float(scores[best]) <= margin:
            continue
        drop.add(key)
        pending.append(sample["cands"][rows[best]])
    if drop:
        facts = {fact for fact in facts if (fact[0], fact[1]) not in drop}
    for sub, rel, obj in _keep_affair_writes(sample, facts, pending):
        facts.add((sub, rel, obj, 1))
    return facts


# 约定和行程是一组边，缺一条就不算成立。单独改阶段时，其余边还在。
_PROMISE_EDGES = frozenset({"source", "target", "at", "phase"})
_JOURNEY_EDGES = frozenset({"who", "toward", "phase"})


def _keep_affair_writes(sample, facts, pending):
    kind = sample.get("kind") or {}
    names = sample.get("names") or []
    kept = []
    grouped = {}
    for item in pending:
        sub = item[0]
        if kind.get(sub) != "affair":
            kept.append(item)
            continue
        grouped.setdefault(sub, []).append(item)
    for sub, edges in grouped.items():
        name = names[sub] if sub < len(names) else ""
        required = _PROMISE_EDGES if str(name).startswith("promise") else _JOURNEY_EDGES
        have = {RELATIONS[rel] for s, rel, _obj, _val in facts if s == sub}
        have.update(RELATIONS[rel] for _sub, rel, _obj in edges)
        if required <= have:
            kept.extend(edges)
    return kept


def gold_facts(sample):
    replaced = set()
    for row, (sub, rel, _obj) in enumerate(sample["cands"]):
        if sample["add"][row] > 0 and KINDS[RELATIONS[rel]][2]:
            replaced.add((sub, rel))
    facts = set()
    for row, (sub, rel, obj, val) in enumerate(sample["facts"]):
        if (sub, rel) in replaced:
            continue
        if sample["ops"][row] == 0:
            facts.add((sub, rel, obj, val))
        elif sample["ops"][row] == 1:
            facts.add((sub, rel, obj, sample["values"][row]))
    for row, triple in enumerate(sample["cands"]):
        if sample["add"][row] > 0:
            facts.add((triple[0], triple[1], triple[2], 1))
    return facts


def evaluate(params, samples):
    batch = _pad(samples)
    out = forward(params, batch)
    ops = _softmax(out["logits_op"]).argmax(-1)
    gold_op = batch["ops"]
    changed = gold_op != 0
    change_acc = float((ops[changed] == gold_op[changed]).mean()) if changed.any() else 0.0

    tp = fp = fn = 0.0
    f1s, exact, f1_changed, exact_changed, n_changed = [], 0, [], 0, 0
    for sample in samples[:400]:
        pred = apply_prediction(sample, params)
        gold = gold_facts(sample)
        hit = len(pred & gold)
        p = hit / max(len(pred), 1)
        r = hit / max(len(gold), 1)
        score = 2 * p * r / max(p + r, 1e-9)
        f1s.append(score)
        exact += int(pred == gold)
        before = {(s, r, o) for s, r, o, _ in sample["facts"]}
        gold_new = {tuple(cand) for cand, label in zip(sample["cands"], sample["add"]) if label > 0}
        pred_new = {(s, r, o) for s, r, o, _ in pred if (s, r, o) not in before}
        tp += len(pred_new & gold_new)
        fp += len(pred_new - gold_new)
        fn += len(gold_new - pred_new)
        # 恒等基线在"什么都没变"的样本上必然满分，所以另算一档"只含有变化的样本"
        if sample["ops"] and any(op != 0 for op in sample["ops"]) or any(sample["add"]):
            n_changed += 1
            f1_changed.append(score)
            exact_changed += int(pred == gold)
    precision = tp / max(tp + fp, 1.0)
    recall = tp / max(tp + fn, 1.0)
    add_f1 = 2 * precision * recall / max(precision + recall, 1e-9)
    return {"change_acc": change_acc, "add_f1": add_f1,
            "fact_f1": float(np.mean(f1s)) if f1s else 0.0,
            "exact": exact / max(len(samples[:400]), 1),
            "fact_f1_changed": float(np.mean(f1_changed)) if f1_changed else 0.0,
            "exact_changed": exact_changed / max(n_changed, 1),
            "n_changed": n_changed}


def identity_baseline(samples):
    """什么都不改。任何更新模型都必须打赢它，否则没有存在价值。"""
    f1s, exact, f1_changed, exact_changed, n_changed = [], 0, [], 0, 0
    for sample in samples[:400]:
        pred = {(s, r, o, v) for s, r, o, v in sample["facts"]}
        gold = gold_facts(sample)
        hit = len(pred & gold)
        p = hit / max(len(pred), 1)
        r = hit / max(len(gold), 1)
        score = 2 * p * r / max(p + r, 1e-9)
        f1s.append(score)
        exact += int(pred == gold)
        if sample["ops"] and any(op != 0 for op in sample["ops"]) or any(sample["add"]):
            n_changed += 1
            f1_changed.append(score)
            exact_changed += int(pred == gold)
    return {"change_acc": 0.0, "add_f1": 0.0,
            "fact_f1": float(np.mean(f1s)) if f1s else 0.0,
            "exact": exact / max(len(samples[:400]), 1),
            "fact_f1_changed": float(np.mean(f1_changed)) if f1_changed else 0.0,
            "exact_changed": exact_changed / max(n_changed, 1),
            "n_changed": n_changed}
