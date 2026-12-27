"""类型化事实集合：跨剧本通用的状态表示。

Opus 评审里最关键的一条是「`Schema` 决定输入维度与迁移目标冲突」。它是对的：
`DEFAULT`/`GAME` 两套固定维度意味着换一个剧本就要重训一个模型，参数调得再好也救不回来。

这一层把状态换成与剧本无关的形状：

    Fact(subj_slot, rel_id, obj_slot, value)

* ``rel_id`` 来自**跨剧本共享的关系词表**（下面 ``RELATIONS``），不是键名；
* ``subj/obj`` 是**本样本内的匿名槽位**，实体、地点、符号共用一套编号，
  槽位编号本身不携带任何含义——模型不许为"第 3 号槽"学东西；
* ``value`` 是 0..V-1 的小整数，只给数值关系用（信任度、欠情分）。

于是"迁移"变成一件可验证的事：换剧本只需要提供新的实体→槽位映射，
关系词表不变，模型输入形状不变。等变性测试（``test_facts.py``）把这一点钉死。
"""

from __future__ import annotations

from dataclasses import dataclass, field

V = 8                      # value 的取值档数
SELF = "<self>"
WORLD = "<world>"

# 跨剧本共享的关系词表。加关系要谨慎：它是对"叙事里有哪些基本事实"的断言。
RELATIONS = [
    "at",         # subj 在 obj（地点）
    "present",    # subj 在场
    "goal",       # subj 的目标是 obj（符号）
    "knows",      # subj 知道 obj（符号）
    "believes",   # subj 认为 obj 成立（符号）
    "trust",      # subj 对 obj 的信任，value 0..5
    "debt",       # subj 欠 obj 人情，value 0..5
    "ally",       # subj 与 obj 结盟
    "hostile",    # subj 与 obj 敌对
    "promise",    # subj 对 obj 许下承诺
    "wounded",    # subj 受伤，value 程度
    "has",        # subj 持有 obj（物件/符号）
    "seeks",      # subj 在找 obj
    "met",        # subj 见过 obj
    "fear",       # subj 畏惧 obj
    "chapter",    # 世界当前章节
]
REL_ID = {name: index for index, name in enumerate(RELATIONS)}

# (obj 期望类型, value 的取值档数, 是否函数性)。布尔关系是 2 档：0/1。
# 函数性：每个主体这条关系只能指向一个对象。解码时在候选对象上做 softmax，
# 选项里含「不变」；选中新对象就删掉旧的。多值关系仍逐条独立打分。
KINDS = {
    "at": ("place", 2, True),
    "present": ("self", 2, True),
    "goal": ("symbol", 2, True),
    "knows": ("symbol", 2, False),
    "believes": ("symbol", 2, False),
    "trust": ("entity", 6, False),
    "debt": ("entity", 6, False),
    "ally": ("entity", 2, False),
    "hostile": ("entity", 2, False),
    "promise": ("entity", 2, False),
    "wounded": ("self", 4, True),
    "has": ("symbol", 2, False),
    "seeks": ("symbol", 2, False),
    "met": ("entity", 2, False),
    "fear": ("entity", 4, False),
    "chapter": ("self", V, True),
}


@dataclass
class FactSet:
    """一个样本的状态。槽位编号只在样本内有意义。"""
    slots: list = field(default_factory=list)          # slot -> 名字
    index: dict = field(default_factory=dict)          # 名字 -> slot
    kind: dict = field(default_factory=dict)           # slot -> "entity"/"place"/"symbol"/"self"/"world"
    facts: list = field(default_factory=list)          # (subj, rel_idx, obj, value)

    # ---------------------------------------------------------------- 构建
    def slot(self, name: str, kind: str = "symbol") -> int:
        if name in self.index:
            return self.index[name]
        slot = len(self.slots)
        self.slots.append(name)
        self.index[name] = slot
        self.kind[slot] = kind
        return slot

    def add(self, subj: str, rel: str, obj: str = SELF, value: int = 1,
            subj_kind: str = "entity", obj_kind: str | None = None) -> None:
        if rel not in REL_ID:
            raise KeyError(f"关系不在词表里：{rel}")
        expected, limit, _ = KINDS[rel]
        if expected == "self" and obj != SELF:
            raise ValueError(f"{rel} 不接对象，收到 {obj!r}")
        if not 0 <= int(value) < limit:
            raise ValueError(f"{rel} 的取值 {value} 越界 0..{limit - 1}")
        sub = self.slot(subj, subj_kind)
        if obj == SELF:
            ob = self.slot(SELF, "self")
        else:
            fallback = {"place": "place", "symbol": "symbol"}.get(expected, "entity")
            ob = self.slot(obj, obj_kind or fallback)
        triple = (sub, REL_ID[rel], ob, int(value))
        if triple not in self.facts:
            self.facts.append(triple)

    # ---------------------------------------------------------------- 视图
    def copy(self) -> "FactSet":
        """浅拷贝。登记新槽位、改事实都在副本上做，不碰调用方的状态。"""
        return FactSet(slots=list(self.slots), index=dict(self.index),
                       kind=dict(self.kind), facts=list(self.facts))

    def canonical(self) -> "FactSet":
        """按 (subj, rel, obj) 排序，便于比较与置换后对齐。"""
        return FactSet(slots=list(self.slots), index=dict(self.index),
                       kind=dict(self.kind),
                       facts=sorted(self.facts, key=lambda f: (f[0], f[1], f[2])))

    def of(self, name: str, rel: str) -> list:
        slot = self.index.get(name)
        if slot is None:
            return []
        rel_id = REL_ID[rel]
        return [fact for fact in self.facts if fact[0] == slot and fact[1] == rel_id]

    def entities(self) -> list:
        return [slot for slot, kind in self.kind.items() if kind == "entity"]

    # ---------------------------------------------------------------- 置换
    def permuted(self, mapping: dict) -> "FactSet":
        """按 mapping（旧槽→新槽）重排槽位。用于等变性测试与训练时的随机置换。"""
        size = len(self.slots)
        slots = [None] * size
        kind = {}
        for old, new in mapping.items():
            slots[new] = self.slots[old]
            kind[new] = self.kind[old]
        index = {name: slot for slot, name in enumerate(slots)}
        facts = [(mapping[s], r, mapping[o], v) for s, r, o, v in self.facts]
        return FactSet(slots=slots, index=index, kind=kind, facts=facts).canonical()

    # ---------------------------------------------------------------- 张量
    def tensor(self, max_slots: int = 16, max_facts: int = 96):
        """返回 (idx[F,3], value[F], mask[F], n_slots)。"""
        import numpy as np

        if len(self.slots) > max_slots:
            raise ValueError(f"槽位数 {len(self.slots)} 超过上限 {max_slots}")
        if len(self.facts) > max_facts:
            raise ValueError(f"事实数 {len(self.facts)} 超过上限 {max_facts}")
        idx = np.zeros((max_facts, 3), dtype=np.int64)
        value = np.zeros(max_facts, dtype=np.int64)
        mask = np.zeros(max_facts, dtype=np.float64)
        for row, (sub, rel, obj, val) in enumerate(self.canonical().facts):
            idx[row] = (sub, rel, obj)
            value[row] = val
            mask[row] = 1.0
        return idx, value, mask, len(self.slots)


# ---------------------------------------------------------------- 转换

def from_slots_state(state: dict, entities: list) -> FactSet:
    """把扁平状态压成事实集合。

    这是"储存"这一环唯一需要写死的地方：键名 → 关系的映射。
    早先只映射了 ``pos``/``goal``，把 trust 和三个认知标志全丢了——
    状态里近一半的信息进不了事实层，等于没存。

    约定：``X.trust`` 表示 X 对**第一个实体**（主角）的信任；
    三元键 ``X.knows.<k>`` / ``X.belief.<k>`` / ``X.met.<Y>`` 变成带对象的事实。
    写回走 ``to_state``，键集合是这一函数能表达的那些。
    """
    fs = FactSet()
    for who in entities:
        fs.slot(who, "entity")
    anchor = entities[0] if entities else None

    place = state.get("world.place")
    present = list(state.get("world.present") or [])
    for who in entities:
        pos = state.get(f"{who}.pos")
        if pos:
            fs.add(who, "at", pos, 1, obj_kind="place")
        if who in present:
            fs.add(who, "present", SELF, 1)
        goal = state.get(f"{who}.goal")
        if goal:
            fs.add(who, "goal", goal, 1)
        trust = state.get(f"{who}.trust")
        if isinstance(trust, int) and anchor:
            fs.add(who, "trust", anchor, min(max(trust, 0), 5))
        for key, value in state.items():
            head, _, tail = key.partition(".")
            middle, _, last = tail.partition(".")
            if head != who or not value or not middle or not last:
                continue
            if middle == "knows":
                fs.add(who, "knows", f"{who}.{last}", 1)
            elif middle == "belief":
                fs.add(who, "believes", f"{who}.{last}", 1)
            elif middle == "met" and last in entities:
                left, right = _met_pair(who, last, entities)
                fs.add(left, "met", right, 1, obj_kind="entity")

    if place and present:
        for who in present:
            fs.add(who, "at", place, 1, obj_kind="place")
    # 钥匙和章节的主体是世界。人先占槽，世界跟在后面，避免把 A 的编号挤开。
    fs.slot(WORLD, "world")
    if "world.chapter" in state:
        fs.add("<world>", "chapter", SELF, min(int(state["world.chapter"]), V - 1),
               subj_kind="world")
    if state.get("world.key") == "found":
        fs.add("<world>", "has", "key", 1, subj_kind="world")
    return fs.canonical()


def _entity_order(fs: FactSet) -> list:
    """实体槽的创建顺序就是实体表顺序。世界槽不插在人前面。"""
    return [fs.slots[slot] for slot, kind in sorted(fs.kind.items()) if kind == "entity"]


def _met_pair(left: str, right: str, entities: list) -> tuple:
    """met 没有方向。按实体表顺序收成一对，避免 A.met.B 和 B.met.A 各写一条。"""
    if entities.index(left) <= entities.index(right):
        return left, right
    return right, left


def to_state(fs: FactSet, prev: dict) -> dict:
    """事实集合写回扁平字典，并带上事实层不负责的键。

    网络写 pos、goal、对第一个实体的 trust、knows、belief、met、world.key。
    chapter、present、clock 从 ``prev`` 原样拿过来：它们不是这条网络的候选。
    没有 knows / belief / met 事实时：``prev`` 里有这个键就写 False，没有就不写。
    键缺失在条件里是「缺失」，不是「不为真」，所以不能把 False 省掉。
    trust：有事实写它的值；没有事实时，``prev`` 里有这个键就写 0，没有就不写。
    world.key 同样：有 has 事实是 found；没有事实时，``prev`` 里有这个键就写 lost。
    """
    entities = _entity_order(fs)
    anchor = entities[0] if entities else None
    state = {}
    for key in ("world.chapter", "world.present", "clock"):
        if key in prev:
            state[key] = prev[key]
    trust_seen = set()
    key_found = False
    for sub, rel, obj, value in fs.facts:
        name = RELATIONS[rel]
        subject = fs.slots[sub]
        obj_name = fs.slots[obj]
        if name == "at" and subject in entities:
            state[f"{subject}.pos"] = obj_name
        elif name == "goal" and subject in entities:
            state[f"{subject}.goal"] = obj_name
        elif name == "trust" and subject in entities and obj_name == anchor:
            state[f"{subject}.trust"] = int(value)
            trust_seen.add(subject)
        elif name == "knows" and subject in entities and obj_name.startswith(subject + "."):
            state[f"{subject}.knows.{obj_name[len(subject) + 1:]}"] = True
        elif name == "believes" and subject in entities and obj_name.startswith(subject + "."):
            state[f"{subject}.belief.{obj_name[len(subject) + 1:]}"] = True
        elif name == "met" and subject in entities and obj_name in entities:
            left, right = _met_pair(subject, obj_name, entities)
            state[f"{left}.met.{right}"] = True
        elif name == "has" and subject == WORLD and obj_name == "key":
            key_found = True
    for who in entities:
        key = f"{who}.trust"
        if who not in trust_seen and key in prev:
            state[key] = 0
    if key_found:
        state["world.key"] = "found"
    elif "world.key" in prev:
        state["world.key"] = "lost"
    # 条件 DSL 里，键缺失是「缺失」，不是「不为真」。prev 里已有的标志要写回 False。
    for key in prev:
        if key in state:
            continue
        head, _, tail = key.partition(".")
        middle, _, last = tail.partition(".")
        if head not in entities or middle not in ("knows", "belief", "met") or not last:
            continue
        if middle == "met" and last in entities:
            left, right = _met_pair(head, last, entities)
            canon = f"{left}.met.{right}"
            if not state.get(canon):
                state[canon] = False
            continue
        state[key] = False
    return state


def from_frame_state(state: dict, entities: list) -> FactSet:
    """项目实盘：``world.chapter`` / ``world.place`` / ``world.present``。

    形状和实验世界是同一套扁平字典，直接复用同一条转换路径。
    """
    return from_slots_state(state, entities)


def check(fs: FactSet) -> list:
    """硬约束检查：关系词表、值域、以及 obj 的类型是否合规。"""
    problems = []
    for sub, rel, obj, value in fs.facts:
        if not 0 <= rel < len(RELATIONS):
            problems.append(f"关系 id {rel} 越界")
            continue
        name = RELATIONS[rel]
        expected, limit, _ = KINDS[name]
        if not 0 <= value < limit:
            problems.append(f"{name} 的取值 {value} 越界 0..{limit - 1}")
        got = fs.kind.get(obj, "symbol")
        if expected == "self" and got != "self":
            problems.append(f"{name} 不该接对象，收到 {fs.slots[obj]}({got})")
        if expected in ("entity", "place") and got != expected:
            problems.append(f"{name} 需要 {expected}，收到 {fs.slots[obj]}({got})")
    return problems


def extend_relations(extra: list) -> list:
    """给当前进程追加关系类型。`extra` 是 [(名字, 对象类型, 取值档数)]。

    就地修改 `RELATIONS` / `REL_ID` / `KINDS`，所以已经 `from .facts import`
    拿到引用的模块也会看到新关系。默认不追加，旧检查点的 rel_emb 形状仍然对得上。
    """
    added = []
    for name, kind, limit, functional in extra:
        if name in REL_ID:
            continue
        REL_ID[name] = len(RELATIONS)
        RELATIONS.append(name)
        KINDS[name] = (kind, limit, functional)
        added.append(name)
    return added
