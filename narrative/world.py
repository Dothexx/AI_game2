"""离散叙事状态、条件 DSL 与 Storylet 定义。

状态是扁平字典，键形如 ``A.pos`` / ``B.trust`` / ``world.key`` / ``clock``。
选择扁平而不是嵌套，是为了让特征化和条件求值都只做一次字典查表；
实体边界靠前缀（A. / B. / C. / world.）表达，升级到图时前缀就是现成的坐标。

条件 DSL::

    {"A.pos": "counter"}                      等值
    {"B.trust": (">=", 2)}                    比较
    {"B.pending": ("not", True)}              否定
    {"A.pos": ("in", {"counter", "front"})}   集合
    {"A.knows.key": ("exists", True)}         字段存在性

效果 DSL::

    {"A.pos": "back"}            直接赋值
    {"B.trust": ("+", 1)}        相对增减（受 MAX_STEP 硬约束限制）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MISSING = object()


class StateError(ValueError):
    """状态转移违反硬约束。"""


_CMP = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    "has": lambda a, b: b in (a or []),
    "has_all": lambda a, b: all(item in (a or []) for item in b),
    "not": lambda a, b: a != b,
    "exists": lambda a, b: (a is not MISSING) == bool(b),
}

ENUMS = {
    "pos": {"counter", "front", "back", "phone", "away"},
    "goal": {"serve", "help", "leave", "find", "cover", "wait", "done"},
    "key": {"lost", "found"},
}
RANGES = {"trust": (0, 5), "clock": (0, 999), "tension": (0.0, 1.0)}
MAX_STEP = 1  # 数值字段每 tick 最多变化 1，等价于 GRAIL-VN 的 L1b


def _field(key: str) -> str:
    return key.rsplit(".", 1)[-1]


def is_condition_value(value: Any) -> bool:
    return isinstance(value, tuple) and len(value) == 2 and value[0] in _CMP


def check(state: dict, conds: dict) -> tuple[bool, list[str]]:
    """返回 (是否全部满足, 未满足的条目说明)。"""
    reasons = []
    for key, want in conds.items():
        got = state.get(key, MISSING)
        if is_condition_value(want):
            op, operand = want
            if got is MISSING and op != "exists":
                reasons.append(f"{key} 缺失，需要 {op} {operand!r}")
                continue
            if not _CMP[op](got, operand):
                reasons.append(f"{key}={got!r} 不满足 {op} {operand!r}")
        elif got != want:
            reasons.append(f"{key}={got!r} != {want!r}")
    return (not reasons), reasons


def is_delta(value: Any) -> bool:
    return isinstance(value, tuple) and len(value) == 2 and value[0] in ("+", "-")


def apply_effects(state: dict, effects: dict) -> dict:
    new = dict(state)
    for key, value in effects.items():
        if is_delta(value):
            base = new.get(key, 0)
            new[key] = base + (value[1] if value[0] == "+" else -value[1])
        else:
            new[key] = value
    return new


def validate_transition(old: dict, new: dict, schema=None) -> None:
    """提交前的硬约束检查：取值域、范围、单步幅度。

    ``schema`` 给了就按它的位置表/目标表校验——不同故事的词汇不一样，
    硬约束不能写死在一处。
    """
    if schema is None:
        enums = ENUMS
    else:
        enums = {"pos": set(schema.positions), "goal": set(schema.goals),
                 "key": ENUMS["key"]}
    for key, value in new.items():
        name = _field(key)
        parts = key.split(".")
        if len(parts) == 2 and name in enums:
            if value not in enums[name]:
                raise StateError(f"{key}={value!r} 不在取值域 {sorted(enums[name])}")
        if len(parts) == 2 and name in RANGES and key != "clock":
            lo, hi = RANGES[name]
            if not (lo <= value <= hi):
                raise StateError(f"{key}={value!r} 越界 {lo}..{hi}")
            if key in old and abs(value - old[key]) > MAX_STEP:
                raise StateError(f"{key} 单步跳变 {old[key]}→{value}")

    clock = new.get("clock", 0)
    if old.get("clock") is not None and clock < old.get("clock", 0):
        raise StateError(f"clock 回退 {old.get('clock')}→{clock}")


@dataclass(frozen=True)
class Storylet:
    id: str
    family: str
    text: str
    requires: dict = field(default_factory=dict)
    forbids: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)
    motive: int = 1
    tension: float = 0.3
    goal_tag: str = ""
    cooldown: int = 1
    ends: bool = False
    scene: str = ""          # 溯源：编译自哪个原作场面（空表示回指失败）

    def applicable(self, state: dict, last_played: dict, clock: int) -> tuple[bool, list[str]]:
        ok, why = check(state, self.requires)
        if not ok:
            return False, why
        if self.forbids:
            ok, why = check(state, self.forbids)
            if ok:  # forbids 只要命中就否决
                return False, ["forbidden"]
        last = last_played.get(self.id)
        if last is not None and clock - last < self.cooldown:
            return False, [f"cooldown {clock - last}/{self.cooldown}"]
        return True, []
