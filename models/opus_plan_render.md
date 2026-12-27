## 1. 哪条写错了

第 3 条错了。错的事实是「开门还是守门、是否缔约，只写在那句提示里」。

是否缔约由存档里的 `contract` 字段决定，这个字段由手写块写入。开门还是守门由两样东西决定：开门块、守门块的 `when` 所读的 knowledge，以及这两个块有没有进 `fired`。所以这个选择已经由提交过的状态确定，手写句只是把它说了出来。

改写后的第 3 条：

> 3. 最后一拍「交还决定」通常不改任何字段。开门还是守门、是否缔约，由已提交的状态决定（`contract` 仍为空，对应分支块未进 `fired`），手写句只是把它说出来。请求只带状态差时，这一拍的差为空，模型看不见这个选择，所以零变化的末拍要附一个从状态推出的选择描述。

第 1、2、4 条不改。

## 2. `frames[i]` 字段

- 留下 `who`。
- 删除 `anchor`。
- 删除原来随帧发送的拍后状态快照。差已经从快照算出，再发全量快照会让模型从中挑出没发生的内容来写。
- 新增 `delta`，替换 `anchor`。`delta` 只由该拍的 `route.before` 和该拍的 `graph` 计算。

请求体顶层其余字段不变。

```js
// fate_demo/vn.js

// 两个分支块 when 里读的状态条件，原样照抄。下面三个常量取自 church-meeting-v1：
// 开门块与守门块 when 所读的 knowledge id，以及这两个块的 id。
const DOOR_KNOW = /* 开门块/守门块 when 读的 knowledge id */;
const DOOR_OPEN_BLOCK = /* 开门块 id */;
const DOOR_GUARD_BLOCK = /* 守门块 id */;

const DELTA_SCALAR = ['place', 'promise', 'contract', 'ended'];
const DELTA_SETS = ['knowledge', 'clues'];

function sameVal(a, b) {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

function pendingChoice(g) {
  if (g.ended) return null;
  const fired = new Set(g.fired || []);
  if ((g.knowledge || []).includes(DOOR_KNOW)
      && !fired.has(DOOR_OPEN_BLOCK) && !fired.has(DOOR_GUARD_BLOCK)) return 'door';
  if (g.promise && !g.contract) return 'contract';
  return null;
}

function frameDelta(before, graph, isLast) {
  const set = [], add = [], affinity = [];
  for (const k of DELTA_SCALAR) {
    if (!sameVal(before[k], graph[k])) set.push({ k, from: before[k] ?? null, to: graph[k] ?? null });
  }
  for (const k of DELTA_SETS) {
    const had = new Set(before[k] || []);
    for (const v of graph[k] || []) if (!had.has(v)) add.push({ k, v });
  }
  const a0 = before.affinity || {}, a1 = graph.affinity || {};
  for (const p of new Set([...Object.keys(a0), ...Object.keys(a1)])) {
    const by = (a1[p] || 0) - (a0[p] || 0);
    if (by) affinity.push({ who: p, by });
  }
  const empty = !set.length && !add.length && !affinity.length;
  return { set, add, affinity, choice: isLast && empty ? pendingChoice(graph) : null };
}

// 组装请求时：
frames = beats.map((b, i) => ({
  who: b.who,
  delta: frameDelta(b.route.before, b.graph, i === beats.length - 1),
}));
```

`fired` 只参与选择判定，不进 `delta`。它存的是块 id，对台词没有用处。

允许的选择描述共两项。客户端只发代码，中文文本由服务端查表填入。

| `choice` | 服务端填入的描述 | 状态条件（在该拍 `graph` 上判定） |
|---|---|---|
| `door` | 开门，还是守门 | `ended` 为假；`knowledge` 含 `DOOR_KNOW`；`fired` 不含 `DOOR_OPEN_BLOCK`，也不含 `DOOR_GUARD_BLOCK` |
| `contract` | 缔约，还是不缔约 | `ended` 为假；`promise` 非空；`contract` 为空 |
| `null` | 无 | 不是末拍、该拍有任何变化，或以上条件都不成立 |

两项条件同时成立时取 `door`，因为门在前。`contract` 的条件是按「先有约定才谈缔约」写的。如果缔约块的 `when` 读的是别的状态，就把那段状态条件原样抄进 `pendingChoice`。

## 3. `/render` 提示词全文

服务端先把 `choice` 代码换成上表的中文描述，再把 `frames` 用 `json.dumps(..., ensure_ascii=False)` 填进 `{frames}`。

```
你为冬木手记写对白。剧情状态已经由游戏提交，你不能改变它。

输入是 frames 数组，每一项是一拍：
- who：这一拍说话的人。
- delta：这一拍已经提交的状态差。
  - set：字段从 from 变为 to。place 是地点，promise 是约定，contract 是契约，ended 为 true 表示本章结束。
  - add：新增条目。k 为 knowledge 表示 who 这一拍得知了 v，k 为 clues 表示出现了新线索 v。
  - affinity：who 字段所指的人对玩家的好感变化。by 为正是变近，为负是变远。
  - choice：只可能出现在最后一拍，是此刻交给玩家的选择。

写法：
1. 每一拍写 who 说的一到两句中文台词。只写台词，不写旁白、动作、人名前缀或引号。
2. 台词只表达这一拍 delta 里的内容。set、add、affinity 都为空且 choice 为 null 时，写一句不带任何新事实的回应。
3. 不得提到 delta 之外的地点、去向、约定、契约、线索或关系。delta 没写的事，不得让任何人移动、答应、缔约、得知或改变态度。
4. choice 不为 null 的那一拍，who 把这个选择摆给玩家，并以问句结束。不替玩家决定，不暗示哪一边对，不说选择之后会发生什么。
5. 不输出任何状态字段。

只输出 JSON：{"lines": [...]}。lines 的条数等于 frames 的条数，lines[i] 是 frames[i] 的台词字符串。

frames:
{frames}
```

## 4. 服务端还要拒绝的请求

拒绝帧结构超出合同白名单的请求，返回 400。客户端已有的失败回退会留下手写句。判定规则：

- 帧的键只能是 `who` 和 `delta`。出现 `anchor`、快照或任何其他自由文本字段，一律拒收。
- `delta` 的键只能是 `set`、`add`、`affinity`、`choice`。`set[].k` 必须属于 `place`、`promise`、`contract`、`ended`。`add[].k` 必须属于 `knowledge`、`clues`。`affinity[].by` 必须是非零数。
- `choice` 必须是 `null`、`door` 或 `contract`。非 null 的 `choice` 只能出现在最后一帧，并且这一帧的 `set`、`add`、`affinity` 必须都为空。

现有的条数和长度校验保留。

## 5. 不要做的事

- 不在 `delta` 或 `choice` 里放手写句的任何片段，也不让客户端发送选择的中文文本。
- 不把 `fired`、块 id 或整份快照发给模型。
- 不让 `/render` 的输出回写存档。`lines` 只覆盖 `b.text`。
- 不改手写块的 `when`、`run` 和返回句，不改 `/dialogue`，不接 `/script`，不加载 v8 检查点，不动 `narrative/update.py`。
- 未勾文本生成时不构造 `frames`，画面照旧显示手写句。
- 不新增上表以外的 `choice` 值。新增分支选择，要连同它的状态条件一起加进表里。