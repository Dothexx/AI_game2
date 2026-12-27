"""把冬木手记的状态接到事实层上。

前端维护的每角色状态是 ``people[id] = {place, status, motive, emotion, health,
energy}``，外加世界级的 ``place / present / chapter``。事实层只认
``(主体, 关系, 对象, 取值)``，两者之间需要一层明确的映射：

| 前端字段 | 事实 |
|---|---|
| ``people[id].place`` | ``at(id, 地点)`` |
| ``people[id].status`` | ``status(id, 状态词)`` |
| ``people[id].motive`` | ``goal(id, 目的词)`` |
| ``people[id].emotion`` | ``emotion(id, 情绪词)`` |
| ``people[id].health`` | ``health(id, 伤势词)`` |
| ``people[id].energy`` | ``energy(id, 体力词)`` |
| ``people[id].affinity`` | ``trust(id, 主角)``，值是存量，0 也写 |
| 在场 | 由地点推出：与士郎同地的人，不另存 |
| ``world.chapter`` | ``chapter(<world>)`` |
| 角色中文名 | ``named(id, 名:…)`` |
| ``knowledge[id]`` | ``knows(id, bell/scar/seal)`` |
| ``promise`` | 约定槽 ``promise:0`` 的 source / target / at / phase |
| ``journeys`` | 行程槽 ``journey:0`` ``journey:1`` 的 who / toward / phase |
| ``contract`` | ``bound(<world>)`` |
| ``events`` | ``occurred(<world>, 事件)`` |
| ``ended`` | ``ended(<world>, true)``。为假时不写事实 |

人物字段和剧情边都在同一张事实上。在场不入库，避免和地点各写各的。
"""

from __future__ import annotations

from .facts import SELF, WORLD, FactSet, KINDS, REL_ID, extend_relations

EXTRA = [
    ("status", "symbol", 2, True),
    ("emotion", "symbol", 2, True),
    ("health", "symbol", 2, True),
    ("energy", "symbol", 2, True),
    ("named", "symbol", 2, True),
    ("toward", "place", 2, True),
    ("source", "entity", 2, True),
    ("target", "entity", 2, True),
    ("who", "entity", 2, True),
    ("phase", "symbol", 2, True),
    ("bound", "self", 2, True),
    ("occurred", "symbol", 2, False),
    ("ended", "symbol", 2, True),
]

INFO = ("bell", "scar", "seal")
PHASES = ("open", "kept", "going", "arrived", "cancelled")
PROMISE = "promise:0"
JOURNEYS = ("journey:0", "journey:1")
NAMES = {
    "shirou": "士郎",
    "saber": "Saber",
    "rin": "远坂凛",
    "lancer": "Lancer",
    "kotomine": "言峰绮礼",
}

FIELDS = ("status", "emotion", "health", "energy")
FIELD_REL = {"status": "status", "emotion": "emotion",
             "health": "health", "energy": "energy"}
MOTIVE_REL = "goal"
PLACE_REL = "at"
TRUST_REL = "trust"

_ACTIVATED = False


def activate() -> list:
    """启用冬木追加的关系。重复调用无副作用。"""
    global _ACTIVATED
    if not _ACTIVATED:
        extend_relations(EXTRA)
        _ACTIVATED = True
    return [name for name, *_ in EXTRA]


def people_ids(initial: dict) -> list:
    return list((initial.get("people") or {}).keys())


def from_demo(initial: dict, anchor: str | None = None,
              affinity: dict | None = None) -> FactSet:
    """前端状态 → 事实集合。

    ``people[id].affinity`` 是对主角的好感存量。``affinity`` 字典按同一个人覆盖这个存量。
    """
    activate()
    people = initial.get("people") or {}
    anchor = anchor or (people and next(iter(people))) or None
    fs = FactSet()
    for who in people:
        fs.slot(who, "entity")
    fs.slot(WORLD, "world")
    _plot_slots(fs)

    affinity = affinity or {}
    for who, fields in people.items():
        fs.add(who, "named", f"名:{NAMES.get(who, who)}", 1, obj_kind="symbol")
        spot = fields.get("place")
        if spot:
            fs.add(who, PLACE_REL, spot, 1, obj_kind="place")
        for field in FIELDS:
            value = fields.get(field)
            if value:
                fs.add(who, FIELD_REL[field], str(value), 1, obj_kind="symbol")
        motive = fields.get("motive")
        if motive:
            fs.add(who, MOTIVE_REL, str(motive), 1, obj_kind="symbol")
        stock = affinity[who] if isinstance(affinity.get(who), int) else fields.get("affinity")
        # 主体是这个人，对象是主角。0 也写，避免和「没有这条事实」混成一次变化。
        if anchor and isinstance(stock, int):
            fs.add(who, TRUST_REL, anchor, max(0, min(stock, 5)))
    _write_plot(fs, initial, people)
    if "chapter" in initial:
        fs.add(WORLD, "chapter", SELF, int(initial["chapter"]) % 8, subj_kind="world")
    return fs.canonical()


def _plot_slots(fs: FactSet) -> None:
    """约定一个槽，行程两个槽。空着也占位，解码时按编号占用，不另学槽位。"""
    for name in (PROMISE, *JOURNEYS):
        fs.slot(name, "affair")
    for atom in INFO:
        fs.slot(atom, "symbol")
    for phase in PHASES:
        fs.slot(phase, "symbol")


def _write_plot(fs: FactSet, initial: dict, people: dict) -> None:
    knowledge = initial.get("knowledge") or {}
    for who, atoms in knowledge.items():
        if who not in people:
            continue
        for atom in atoms or []:
            if atom in INFO:
                fs.add(who, "knows", atom, 1, obj_kind="symbol")
    promise = initial.get("promise") or None
    if promise and promise.get("from") in people and promise.get("to") in people:
        phase = promise.get("status")
        if phase in ("open", "kept"):
            fs.add(PROMISE, "source", promise["from"], 1, subj_kind="affair")
            fs.add(PROMISE, "target", promise["to"], 1, subj_kind="affair")
            if promise.get("place"):
                fs.add(PROMISE, "at", promise["place"], 1, subj_kind="affair", obj_kind="place")
            fs.add(PROMISE, "phase", phase, 1, subj_kind="affair", obj_kind="symbol")
    for index, journey in enumerate(list(initial.get("journeys") or [])[:len(JOURNEYS)]):
        who = journey.get("who")
        toward = journey.get("toward")
        phase = journey.get("phase") or "going"
        if who not in people or not toward or phase not in PHASES:
            continue
        slot = JOURNEYS[index]
        fs.add(slot, "who", who, 1, subj_kind="affair")
        fs.add(slot, "toward", toward, 1, subj_kind="affair", obj_kind="place")
        fs.add(slot, "phase", phase, 1, subj_kind="affair", obj_kind="symbol")
    if initial.get("contract"):
        fs.add(WORLD, "bound", SELF, 1, subj_kind="world")
    # 只有结束才落事实。false 和缺省是同一件事，不写取值 0。
    if initial.get("ended"):
        fs.add(WORLD, "ended", "true", 1, subj_kind="world", obj_kind="symbol")
    events = initial.get("events")
    if events is None:
        events = initial.get("fired") or []
    for event in events:
        fs.add(WORLD, "occurred", str(event), 1, subj_kind="world", obj_kind="symbol")


def to_demo(fs: FactSet, initial: dict) -> dict:
    """事实集合 → 前端状态。人物字段缺了沿用 ``initial``。在场由地点重算。"""
    activate()
    people = {who: dict(fields) for who, fields in (initial.get("people") or {}).items()}
    # 与 from_demo 相同：没指定时，主角是人物字典里的第一个。
    anchor_name = next(iter(people), None)
    chapter = initial.get("chapter")
    knowledge = {who: [] for who in people}
    promise_edge = {}
    journey_edge = {name: {} for name in JOURNEYS}
    contract = False
    ended = False
    events = []
    for sub, rel, obj, value in fs.facts:
        name, target = fs.slots[sub], fs.slots[obj]
        rel_name = _REL_NAME(rel)
        if rel_name == PLACE_REL and name in people:
            people[name]["place"] = target
        elif rel_name in FIELD_REL.values() and name in people:
            for field, mapped in FIELD_REL.items():
                if mapped == rel_name:
                    people[name][field] = target
        elif rel_name == MOTIVE_REL and name in people:
            people[name]["motive"] = target
        elif rel_name == TRUST_REL and name in people and target == anchor_name:
            people[name]["affinity"] = int(value)
        elif rel_name == "knows" and name in people and target in INFO:
            knowledge[name].append(target)
        elif rel_name == "chapter" and name == WORLD:
            chapter = value
        elif rel_name == "bound" and name == WORLD and value:
            contract = True
        elif rel_name == "ended" and name == WORLD and target == "true" and value:
            ended = True
        elif rel_name == "occurred" and name == WORLD:
            events.append(target)
        elif name == PROMISE and rel_name in ("source", "target", "at", "phase"):
            promise_edge[rel_name] = target
        elif name in journey_edge and rel_name in ("who", "toward", "phase"):
            journey_edge[name][rel_name] = target
    promise = None
    if {"source", "target", "at", "phase"} <= set(promise_edge):
        promise = {"from": promise_edge["source"], "to": promise_edge["target"],
                   "place": promise_edge["at"], "status": promise_edge["phase"]}
    journeys = []
    for name in JOURNEYS:
        edge = journey_edge[name]
        if {"who", "toward", "phase"} <= set(edge):
            journeys.append({"who": edge["who"], "toward": edge["toward"],
                             "phase": edge["phase"]})
    viewpoint = None
    if "shirou" in people:
        viewpoint = people["shirou"].get("place")
    if not viewpoint:
        viewpoint = initial.get("place")
    present = [who for who, fields in people.items() if fields.get("place") == viewpoint]
    return {"people": people, "place": viewpoint, "chapter": chapter, "present": present,
            "knowledge": {who: atoms for who, atoms in knowledge.items() if atoms},
            "promise": promise, "journeys": journeys,
            "contract": contract, "ended": ended, "events": events}


def _REL_NAME(rel: int) -> str:
    from .facts import RELATIONS

    return RELATIONS[rel]


def diff_people(before: FactSet, after: FactSet) -> dict:
    """只把变化写成前端认识的 `people` 增量。

    两份 FactSet 的槽位编号是各自分配的，**必须按名字对齐**再比，
    否则同一个人的同一个字段会因为编号错位被当成"变了"。
    """
    activate()
    def by_name(fs: FactSet) -> dict:
        return {(fs.slots[sub], _REL_NAME(rel), fs.slots[obj]): value
                for sub, rel, obj, value in fs.facts}

    old, new = by_name(before), by_name(after)
    out: dict = {}
    for (name, rel_name, target), value in new.items():
        if old.get((name, rel_name, target)) == value:
            continue
        if name == WORLD:
            continue
        if rel_name == PLACE_REL:
            out.setdefault(name, {})["place"] = target
        elif rel_name == MOTIVE_REL:
            out.setdefault(name, {})["motive"] = target
        elif rel_name in FIELD_REL.values():
            for field, mapped in FIELD_REL.items():
                if mapped == rel_name:
                    out.setdefault(name, {})[field] = target
    return out
