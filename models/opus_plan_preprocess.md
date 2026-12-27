## 逐条表态

| # | 结论 | 改动 |
|---|---|---|
| 1 | 保留 | 无 |
| 2 | 保留 | `client` 只按协议收，`read` 不检查它是否来自 `.env`；另加可选 `context` 参数，用于代词消解 |
| 3 | 收紧 | 字段改为严格模式；非 give/take 不许带 `item`；`agent != patient`；加事件数上限 |
| 4 | 细化 | 错误拆成三类：输出坏、合同违约、渲染不可读，全部抛错，不回落原句 |
| 5 | **换掉** | 「取最长别名」改为「按别名表顺序逐个试，取第一个能被现有匹配器原样读回的组合」 |
| 6 | 补充 | 提示词加入空事件规则（否定、假设、意图、花名册外的人或物） |

6 个封闭动词继续作为边界，不另立合同。

## 为什么第 5 条要换

方向头只看「谁的别名先出现」，候选生成只看子串。最长别名不能保证三件事：

1. 渲染出的句子里只命中 agent 和 patient 两个槽。别名之间、别名和模板字面之间都可能有子串重叠。
2. patient 的某个别名不会作为子串出现在 agent 别名或模板前缀里。一旦出现，方向就反了。
3. 句中每个词都在 TF-IDF 词表里。

所以选别名不靠规则，靠用现有匹配器回读：渲染完，拿 `sample_from_step` 用的同一个匹配函数读一遍，读回的结果和事件一致才算通过。

## 接口

```python
# narrative/preprocess.py
from dataclasses import dataclass
from typing import Protocol, Sequence

VERBS: dict[str, str] = {
    "give":    "{a}把手里的{item}递给{b}",
    "take":    "{a}从{b}那儿拿走了{item}",
    "meet":    "{a}和{b}在门口撞上了",
    "betray":  "{a}把{b}的话转手卖给了别人",
    "heal":    "{a}替{b}包扎了手上的口子",
    "promise": "{a}答应{b}，这件事由自己担着",
}
ITEM_VERBS = {"give", "take"}
MAX_EVENTS = 8

class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...   # 方法名对齐 llm.py 现有方法

class PreprocessError(ValueError): ...
class MalformedOutput(PreprocessError): ...   # 不是 JSON / 结构不对
class ContractViolation(PreprocessError): ... # 字段值越界
class RenderError(PreprocessError): ...       # 没有任何别名组合能被读回

@dataclass(frozen=True)
class Event:
    verb: str
    agent: str
    patient: str
    item: str | None

def build_prompt(state, text: str, context: Sequence[str] = ()) -> str: ...
def parse_events(raw: str, state) -> list[Event]: ...
def render(event: Event, state, updater) -> str: ...
```

```python
# Updater
def read(self, state, text: str, client: LLMClient,
         context: Sequence[str] = ()) -> State:
    events = parse_events(client.complete(build_prompt(state, text, context)), state)
    if not events:
        return state.copy()
    sentences = [render(e, state, self) for e in events]  # 先全部渲染，任何一条失败都不动状态
    for s in sentences:
        state = self.apply(state, s)
    return state
```

先渲染全部事件、再统一 `apply`，可以保证中途抛错时状态不会只更新了一半。

**需要一处纯抽取：** 如果 `sample_from_step` 里的别名匹配还没有独立成函数，把它抽成 `match_slots(state, text) -> list[tuple[str, int]]`，返回 `(槽名, 首次出现位置)`。`sample_from_step` 改为调用它，行为不变。`render` 的回读校验依赖这个函数，必须和图共用同一份实现，不能另写一份。

## JSON 合同

```json
{"events": [{"verb": "give", "agent": "A", "patient": "B", "item": "水瓶"}]}
```

- 顶层必须是对象，且只有 `events` 一个键。
- `events` 必须是列表，长度不超过 `MAX_EVENTS`。
- 每个元素的键集合必须精确匹配：
  - give/take：`{verb, agent, patient, item}`
  - 其余四个动词：`{verb, agent, patient}`。出现 `item` 键也算违约，值为 `null` 同样不行。
- 所有值都必须是 `str`。

## 抛错与空事件

### `MalformedOutput`

- `json.loads` 失败。允许先剥掉一层 ```` ```json ```` 代码围栏，除此之外不做修补。
- 顶层不是对象，或缺少 `events`，或有多余的键。
- `events` 不是列表，或元素不是对象。
- 键集合不符合上面的规则，或值不是字符串。

### `ContractViolation`

- `verb` 不在 `VERBS` 里。
- `agent` 或 `patient` 不是当前 `state` 里类型为 entity 的槽名。别名、本名、拼音都不收，只收槽名。
- `agent == patient`。6 个动词里没有自反关系；同一个名字出现两次也会让方向头失效。
- `item` 不在符号表的物件里，例如写成了「瓶子」。
- 事件数超过 `MAX_EVENTS`。

### `RenderError`

遍历 `aliases(agent) × aliases(patient)`，按别名表顺序；没有别名表的槽用本名。对每个组合，填入 `VERBS[verb]` 得到句子 `s`，只有同时满足下面四条才通过：

1. `match_slots(state, s)` 命中的 entity 槽集合恰好是 `{agent, patient}`。
2. agent 的首次位置早于 patient 的首次位置。
3. 命中的物件集合：give/take 时恰好是 `{item}`，其他动词时为空。
4. `set(vectorizer.build_analyzer()(s)) ⊆ vectorizer.vocabulary_`。

返回第一个通过的 `s`。全部组合都不通过就抛 `RenderError`，错误信息里带上事件和尝试过的组合。

### 得到 `{"events": []}`（写进提示词，由模型执行）

- 句子里没有可以归到这 6 个动作的事。
- 动作的任一方是花名册以外的人。例如「艾琳把匕首塞进他手里」，艾琳和卡尔都不在表里。
- give/take 涉及的物件不在符号表里，例如匕首。
- 否定、假设、意图、未完成的动作：「没递给」「要是拿走」「想答应」「差点撞上」。
- 只涉及离开、知道、在场、未点名地点的事。
- 代词靠 `context` 和当前事实仍然消解不了。

模型对这些情况应该返回空列表，而不是猜。如果模型猜了一个花名册外的名字，就会触发 `ContractViolation`。这是有意的：错误暴露在调用方，不会悄悄写进状态。

## 提示词组成（`build_prompt`）

按顺序拼接：

1. 花名册：每个 entity 槽一行，写 `槽名｜类型｜别名…`。物件单独列一行：`水瓶、钥匙、雨伞`。
2. 当前事实：用现有的事实打印格式。
3. 6 条模板原文，并说明 `{a}` 对应 agent、`{b}` 对应 patient。
4. `context`：最近几句原文，只用于消解代词。注明不要从中抽取事件。
5. 待处理句 `text`。
6. 输出规则：只输出 JSON；agent 和 patient 填槽名；空事件规则照上一节原样列出；不得新增槽位或物件。

## 测试（不走 LLM）

`FakeClient(raw)` 直接返回固定字符串。

- **`parse_events` 的每一条抛错分支各一条用例。** 包括：
  - meet 带 `item`
  - `agent == patient`
  - 物件写成「瓶子」
  - 槽名写成「小林」
- **`render`：**
  - 每个动词搭配每对 entity 槽，断言回读通过。这条用例同时可以发现别名表里的子串冲突。
  - 人为构造一个别名冲突的 state，断言抛 `RenderError`。
- **`read`：**
  - 空事件时返回的是副本，且 `apply` 没有被调用（mock 计数为 0）。
  - 两条事件时，结果与手工顺序调用两次 `apply` 相同。
  - 第二条事件渲染失败时，返回前状态未被修改。