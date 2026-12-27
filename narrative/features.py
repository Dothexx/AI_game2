"""状态与候选的特征化——现在整套维度由 ``Schema`` 决定。

为什么要参数化：我们有两套完全不同的状态词汇。

* **实验世界**（便利店 / canon 改编）：三个固定槽 A/B/C，字段是 pos/goal/trust。
* **项目实盘**：11 个角色、7 个地点、章节号，条件写成 ``world.present has saber``。

之前 8 个全局位 + 3 个实体槽是写死的，结果人写的真实条件（place/chapter/present）
**一个都进不了特征**。现在 schema 决定：实体表、位置表、目标表、地点表、章节上限、
认知标志、以及要观察的布尔旗标。

``DEFAULT`` 与旧实现**同维度、同信息**（40 维全局 / 14 维实体 / 45 维候选）：
全局向量前 5 位是 clock / 认知比例 / 平均信任 / 在场比例 / bias，接着是 schema 的旗标位，
再接着是地点 one-hot、章节标量、上下文。旗标位顺序跟旧版不同，
所以固定种子重训会有 ±1 个点内的漂移，这是重排而不是信息变化。
"""

from __future__ import annotations

import math
import re
import zlib
from dataclasses import dataclass

# ---------------------------------------------------------------- schema

FAMILY_BUCKETS = 4
TEXT_DIM = 32
CONTEXT_DECAY = (1.0, 0.6, 0.35)
PRESENT_POS = "front"


@dataclass(frozen=True)
class Schema:
    name: str = "lab"
    entities: tuple = ("A", "B", "C")
    positions: tuple = ("counter", "front", "back", "phone", "away")
    goals: tuple = ("serve", "help", "leave", "find", "cover", "wait", "done")
    places: tuple = ()                       # 地点表；空表示这套状态没有地点
    max_chapter: int = 0                     # 0 表示没有章节
    known_keys: tuple = ("A.knows.key", "A.belief.lying", "A.knows.c")
    flags: tuple = (("A.belief.lying", True), ("world.key", "found"), ("A.knows.c", True))
    text_dim: int = TEXT_DIM

    @property
    def d_ent(self) -> int:
        return len(self.positions) + len(self.goals) + 2

    @property
    def d_global(self) -> int:
        return 5 + len(self.flags) + len(self.places) + (1 if self.max_chapter else 0) + self.text_dim

    @property
    def d_cand(self) -> int:
        return 12 + self.text_dim + 1

    @property
    def d_state(self) -> int:
        return self.d_ent + self.d_global

    @property
    def present_value(self) -> str:
        return self.positions[1] if len(self.positions) > 1 else self.positions[0]


DEFAULT = Schema()

GAME = Schema(
    name="fate-game",
    entities=("shirou", "saber", "rin", "sakura", "archer", "lancer",
              "illya", "kotomine", "rider", "berserker", "gilgamesh"),
    positions=("away", PRESENT_POS),
    goals=(),
    places=("shirou_house", "school_gate", "night_town", "warehouse",
            "church", "forest", "cavern"),
    max_chapter=5,
    known_keys=(),
    flags=(),
)

SCHEMAS = {schema.name: schema for schema in (DEFAULT, GAME)}

# 旧名字，保持向后兼容（等价于 DEFAULT）
ENTITIES = DEFAULT.entities
POSITIONS = DEFAULT.positions
GOALS = DEFAULT.goals
D_ENT = DEFAULT.d_ent
D_GLOBAL = DEFAULT.d_global
D_CAND = DEFAULT.d_cand
D_STATE = DEFAULT.d_state

# ------------------------------------------------------------ 文本特征

_KEEP = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")


def _normalise(vec: list) -> list:
    norm = math.sqrt(sum(value * value for value in vec))
    return [value / norm for value in vec] if norm else vec


def text_signature(text: str, dims: int = TEXT_DIM) -> list:
    """中文字符 bigram 的哈希投影，L2 归一。

    用 crc32 而不是内置 hash()，因为后者每个进程加盐，会直接毁掉可复现性。
    """
    chars = [ch for ch in text if _KEEP.match(ch)]
    vec = [0.0] * dims
    if len(chars) < 2:
        return vec
    for first, second in zip(chars, chars[1:]):
        vec[zlib.crc32((first + second).encode("utf-8")) % dims] += 1.0
    return _normalise(vec)


def _text_of(item) -> str:
    return getattr(item, "text", item) or ""


def context_vector(history, dims: int = TEXT_DIM) -> list:
    """最近几拍的主题中心：越新权重越大，最后归一。"""
    if not history:
        return [0.0] * dims
    acc = [0.0] * dims
    for weight, item in zip(CONTEXT_DECAY, reversed(list(history)[-len(CONTEXT_DECAY):])):
        for index, value in enumerate(text_signature(_text_of(item), dims)):
            acc[index] += weight * value
    return _normalise(acc)


def _onehot(value, options):
    vec = [0.0] * len(options)
    if value in options:
        vec[options.index(value)] = 1.0
    return vec


def family_bucket(name: str) -> int:
    """稳定哈希；不用内置 hash（每进程加盐，会破坏复现）。"""
    return sum(name.encode("utf-8")) % FAMILY_BUCKETS


# ---------------------------------------------------------------- 编码

def encode_entity(state: dict, who: str, schema: Schema = DEFAULT) -> list:
    pos = state.get(f"{who}.pos", "away")
    vec = _onehot(pos, schema.positions) + _onehot(state.get(f"{who}.goal", ""), schema.goals)
    vec.append(float(state.get(f"{who}.trust", 0)) / 5.0)
    vec.append(1.0 if pos == PRESENT_POS else 0.0)
    return vec


def encode_state(state: dict, context: list | None = None,
                 schema: Schema = DEFAULT) -> tuple[list, list]:
    """返回 (实体矩阵 n×d_ent, 全局向量 d_global)。实体数由 schema 决定。"""
    ents = [encode_entity(state, who, schema) for who in schema.entities]
    clock = float(state.get("clock", 0))
    present = sum(1 for who in schema.entities if state.get(f"{who}.pos") == PRESENT_POS)
    known = (sum(1 for key in schema.known_keys if state.get(key)) / len(schema.known_keys)
             if schema.known_keys else 0.0)
    trust = [float(state.get(f"{who}.trust", 0)) for who in schema.entities]

    glob = [
        min(clock / 30.0, 1.0),
        known,
        (sum(trust) / len(trust)) / 5.0,
        present / max(len(schema.entities), 1),
        1.0,                                   # bias
    ]
    glob += [1.0 if state.get(key) == value else 0.0 for key, value in schema.flags]
    glob += _onehot(state.get("world.place", ""), schema.places)
    if schema.max_chapter:
        glob.append(min(float(state.get("world.chapter", 0)) / schema.max_chapter, 1.0))
    glob += list(context if context is not None else [0.0] * schema.text_dim)
    assert len(glob) == schema.d_global, (len(glob), schema.d_global)
    return ents, glob


def encode_candidate(state: dict, storylet, last_played: dict, clock: int,
                     context: list | None = None, schema: Schema = DEFAULT) -> list:
    """单条候选的特征。全部来自状态、播放历史与文本，不需要 storylet 的 id。"""
    last = last_played.get(storylet.id)
    gap = clock - last if last is not None else clock + 4
    novelty = min(math.log1p(max(gap, 0)) / 3.0, 1.0)

    goal_match = 0.0
    if schema.entities and schema.goals:
        hero = schema.entities[0]
        if storylet.goal_tag and storylet.goal_tag == state.get(f"{hero}.goal"):
            goal_match = 1.0

    needs_present = 0.0
    for who in schema.entities:
        if state.get(f"{who}.pos") == PRESENT_POS and any(
            key.startswith(f"{who}.") for key in storylet.requires
        ):
            needs_present = 1.0
            break

    bucket = [0.0] * FAMILY_BUCKETS
    bucket[family_bucket(storylet.family)] = 1.0

    signature = text_signature(getattr(storylet, "text", ""), schema.text_dim)
    continuity = 0.0
    if context is not None:
        continuity = sum(a * b for a, b in zip(context, signature))

    vec = [
        storylet.motive / 3.0,
        float(storylet.tension),
        goal_match,
        novelty,
        min(len(storylet.requires) / 4.0, 1.0),
        1.0 if storylet.family == "idle" else 0.0,
    ] + bucket + [needs_present, 1.0] + signature + [continuity]
    assert len(vec) == schema.d_cand, (len(vec), schema.d_cand)
    return vec


def encode_decision(state: dict, cands, last_played: dict, history=None,
                    schema: Schema = DEFAULT) -> dict:
    """把一次决策点打包成模型输入。``history`` 是最近若干拍的 storylet 或文本。"""
    clock = int(state.get("clock", 0))
    context = context_vector(history, schema.text_dim) if history else None
    ents, glob = encode_state(state, context, schema)
    feats = [encode_candidate(state, s, last_played, clock, context, schema) for s in cands]
    meta = [
        {
            "id": s.id,
            "family": s.family,
            "motive": s.motive,
            "tension": float(s.tension),
            "goal_tag": s.goal_tag,
            "ends": s.ends,
        }
        for s in cands
    ]
    return {"ents": ents, "glob": glob, "cands": feats, "meta": meta, "clock": clock}
