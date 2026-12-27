"""把剧情句收成更新网络训练过的事件，再渲染成模板句子。

图只吃字符串，而且只在组合式模板的词表上拟合过。这里不让模型写事实差，
也不把原句原样送进去：模型只许从当前花名册里选 6 个动词之一，
渲染结果必须被 ``mention_offsets`` 原样读回，读不回就抛错。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .compositional import TEMPLATES
from .facts import RELATIONS
from . import update

# 每个动词只用第 0 条模板。施事在前、受事在后，方向头不用再猜词序。
VERBS = tuple(TEMPLATES)
ITEM_VERBS = frozenset({"give", "take"})
MAX_EVENTS = 8
_ITEM_KEYS = frozenset({"verb", "agent", "patient", "item"})
_BARE_KEYS = frozenset({"verb", "agent", "patient"})

SYSTEM = "你把一句剧情改写成更新网络能读的事件。只输出一个 JSON 对象，不要解释。"


class PreprocessError(ValueError):
    """预处理没有产出可以送进图的句子。"""


class MalformedOutput(PreprocessError):
    """回复不是约定的 JSON 形状。"""


class ContractViolation(PreprocessError):
    """字段值越出封闭词表。"""


class RenderError(PreprocessError):
    """没有任何别名组合能被现有匹配器读回。"""


@dataclass(frozen=True)
class Event:
    verb: str
    agent: str
    patient: str
    item: str | None


def surface_forms(name: str, aliases: dict | None) -> list:
    """和 ``mention_offsets`` 同一条规则：有别名就只用别名，否则用槽位本名。"""
    return [str(alias) for alias in ((aliases or {}).get(name) or [name])]


def entity_names(state) -> list:
    """当前状态里的 entity 槽名，按槽位顺序。表外的人不算。"""
    return [state.slots[slot] for slot, kind in sorted(state.kind.items())
            if kind == "entity"]


def symbol_names(state, tables: dict | None) -> set:
    """物件表加上状态里已经有的 symbol。item 只能从这里面选。"""
    names = set((tables or {}).get("symbol") or [])
    for slot, kind in state.kind.items():
        if kind == "symbol":
            names.add(state.slots[slot])
    return names


def build_prompt(state, text: str, tables: dict | None, aliases: dict | None,
                 context=()) -> str:
    """花名册、当前事实、六条模板、只用于消解代词的上下文、待处理句。"""
    lines = ["花名册（agent 和 patient 只能填槽名）："]
    for name in entity_names(state):
        lines.append(f"{name}｜entity｜{'、'.join(surface_forms(name, aliases))}")
    symbols = "、".join(sorted(symbol_names(state, tables)))
    lines.append("物件（item 只能从这里选）：" + symbols)
    lines.append("当前事实：")
    if state.facts:
        for sub, rel, obj, value in state.facts:
            lines.append(f"{state.slots[sub]} {RELATIONS[rel]} {state.slots[obj]} = {value}")
    else:
        lines.append("（没有事实）")
    lines.append("动词模板（{a} 是 agent，{b} 是 patient）：")
    for verb in VERBS:
        lines.append(f"{verb}: {TEMPLATES[verb][0]}")
    lines.append("上下文（只用于判断代词指谁，不要从中抽取事件）：")
    lines.extend(str(line) for line in context)
    if not context:
        lines.append("（无）")
    lines.append("待处理：")
    lines.append(str(text))
    lines.append(
        "只输出 {\"events\":[...]}。"
        "give 和 take 的键必须正好是 verb、agent、patient、item。"
        "其余动词的键必须正好是 verb、agent、patient，不能出现 item。"
        "所有值都是字符串。agent 和 patient 填槽名，不能填别名。不要新增槽位或物件。"
    )
    lines.append(
        "以下情况 events 必须是空列表，不要猜："
        "句子里没有这 6 个动作；动作的任一方不在花名册；"
        "give 或 take 的物件不在物件表；"
        "否定、假设、意图、没做完的动作；"
        "只涉及离开、知道、在场或没点名的地点；"
        "靠上下文和当前事实仍然消解不了的代词。"
        "猜一个花名册外的名字会被拒绝，不会写进状态。"
    )
    return "\n".join(lines)


def _strip_fence(raw: str) -> str:
    """只剥一层 ```json 围栏。其余样子一律当坏输出。"""
    text = raw.strip()
    if not text.startswith("```"):
        return text
    first, _, rest = text.partition("\n")
    if first.strip() not in ("```", "```json"):
        raise MalformedOutput("只接受一层 json 围栏")
    body = rest.rstrip()
    if not body.endswith("```"):
        raise MalformedOutput("围栏没有合上")
    return body[:-3].strip()


def parse_events(raw: str, state, tables: dict | None) -> list:
    """把模型回复收成 Event。形状不对或越界都抛错，不修、不退回原句。"""
    text = _strip_fence(raw)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MalformedOutput("回复不是 JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"events"}:
        raise MalformedOutput("顶层只能有 events")
    events = payload["events"]
    if not isinstance(events, list):
        raise MalformedOutput("events 不是列表")
    if len(events) > MAX_EVENTS:
        raise ContractViolation(f"事件数 {len(events)} 超过 {MAX_EVENTS}")
    entities = set(entity_names(state))
    symbols = symbol_names(state, tables)
    return [_one_event(event, entities, symbols) for event in events]


def _one_event(event, entities: set, symbols: set) -> Event:
    if not isinstance(event, dict) or "verb" not in event or not isinstance(event["verb"], str):
        raise MalformedOutput("事件缺少字符串 verb")
    if any(not isinstance(value, str) for value in event.values()):
        raise MalformedOutput("字段值必须是字符串")
    verb = event["verb"]
    if verb in ITEM_VERBS:
        expected = _ITEM_KEYS
    elif verb in VERBS:
        expected = _BARE_KEYS
    else:
        raise ContractViolation(f"动词不在表里：{verb}")
    if set(event) != expected:
        raise MalformedOutput(f"{verb} 的键必须是 {sorted(expected)}")
    agent, patient = event["agent"], event["patient"]
    if agent not in entities or patient not in entities:
        raise ContractViolation(f"槽名不在花名册里：{agent}，{patient}")
    if agent == patient:
        raise ContractViolation("施事和受事是同一个人")
    item = event["item"] if verb in ITEM_VERBS else None
    if item is not None and item not in symbols:
        raise ContractViolation(f"物件不在表里：{item}")
    return Event(verb, agent, patient, item)


def _mentioned(state, text: str, tables, aliases) -> dict:
    """按 apply 的同一条路径登记名字，再读出每个槽位的首次位置。"""
    copied = state.copy()
    update.register_mentioned(copied, tables or {}, text, aliases)
    positions = {}
    for index, position in update.mention_offsets(text, list(copied.slots), aliases):
        positions[copied.slots[index]] = (copied.kind[index], position)
    return positions


def _reads_back(sentence: str, event: Event, state, tables, aliases, vectorizer) -> bool:
    """匹配器读回的人和物件必须正好是这个事件，并且施事更早出现。"""
    if vectorizer is None or not vectorizer.covers(sentence):
        return False
    positions = _mentioned(state, sentence, tables, aliases)
    entities = {name: pos for name, (kind, pos) in positions.items() if kind == "entity"}
    symbols = {name for name, (kind, _) in positions.items() if kind == "symbol"}
    if set(entities) != {event.agent, event.patient}:
        return False
    if entities[event.agent] >= entities[event.patient]:
        return False
    if event.verb in ITEM_VERBS:
        return symbols == {event.item}
    return not symbols


def render(event: Event, state, updater) -> str:
    """按别名表顺序试组合，返回第一条能被读回的模板句。"""
    aliases = updater.aliases
    tables = updater.tables
    vectorizer = updater.vectorizer
    template = TEMPLATES[event.verb][0]
    agent_forms = surface_forms(event.agent, aliases)
    patient_forms = surface_forms(event.patient, aliases)
    if event.verb in ITEM_VERBS:
        combos = [(a, b, item) for a in agent_forms for b in patient_forms
                  for item in surface_forms(event.item, aliases)]
    else:
        combos = [(a, b, "") for a in agent_forms for b in patient_forms]
    tried = []
    for agent, patient, item in combos:
        sentence = template.format(a=agent, b=patient, item=item)
        tried.append(sentence)
        if _reads_back(sentence, event, state, tables, aliases, vectorizer):
            return sentence
    raise RenderError(
        f"读不回 {event.verb} {event.agent}->{event.patient} item={event.item}："
        + " | ".join(tried))
