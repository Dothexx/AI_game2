## 1. 改 `narrative/fate_state.py` 的两个函数

**`from_demo`**

- 遍历 `people`，对每个 `id` 读 `people[id].affinity`，写一条 trust 事实。
- 主体沿用现有 `affinity` 字典那条路径写 trust 时用的主体，也就是主角。对象是 `id`，值是存量整数本身。这里写的是存量，不写 delta 里的 `by`。
- 0 照常写成 trust = 0。0 在 0 到 5 这档里，是一个真实取值，不跳过。
- 夹取沿用现有逻辑，不改。教会章只出现 0 和 2，夹取不会改变这两个值。
- 调用方另传的 `affinity` 字典保留现有语义：同一个对象，以字典里的值覆盖从 `people` 读出的值。往返测试不传这个字典。

**`to_demo`**

- 照旧把人物字典从 initial 抄过来。
- 之后遍历主角为主体的 trust 事实，把值写回 `people[对象].affinity`。
- **某个人没有 trust 事实时，保持 initial 里的数，不写成 0。**

选这个，是因为 `from_demo` 已经把 0 显式写成事实。于是在这 22 条里，「好感为 0」一定对应一条 trust = 0 的事实，「没有事实」只表示 `from_demo` 没见到这个人。保持 initial 时，没见到的人在 before 和 after 两侧都取同一个 initial 值，差为 0，不会产生 affinity delta。如果改成写 0，一旦 initial 里这个人的数不是 0（比如缔结契约之后 Saber 为 2），还原结果就会凭空少 2，相减得到一条 `by: -2` 的假增量。

guard-01 第一拍改完后的情况：before 里 Saber 的 trust 为 0，after 里为 2。还原得到 affinity 0 和 2，差为 `{who: saber, by: +2}`，和金标一致。

## 2. 往返验证

算法不变。每一拍把 before 和 after 分别过 `from_demo`，再用 `to_demo` 还原，然后和 delta 比较，不算 `choice`。train 和 holdout 合计 22 条，门槛仍是 22/22。不到 22/22 不训练。

## 3. 改完能否到 22/22

我判断能到。guard-01 只差 affinity 一个字段，contract 和 event 已经能往返，其余 20 条本来就逐拍一致。这次改动不碰 contract、event、ended，也不碰其他字段。

如果实测仍然不是 22/22，只可能卡在 affinity 自己身上：`to_demo` 写回时的对象 id 和 delta 里的 `who` 拼写不一致。这时只报告这一点，不在这一轮修。

## 4. 明确不做

- 不训练，不写检查点，不把网络接进游戏。
- 不改 `narrative/update.py`、`tools/church_delta.cjs`、`/render`。
- 不改 trust 的取值档数和 0 到 5 的夹取。
- 不把 `choice` 写进事实层。
- 不把 delta 的 `by` 当成事实写入，事实层只存存量。
- 不改 `from_demo`、`to_demo` 之外的函数，也不顺手补其他字段。