## 第 1 条：主体/对象划分

划分没有放错。用你给的金标验证：「客人说：钥匙掉在店里了」的两个目标都进得了候选。

- `A.knows.key`：主体 A 来自全部 entity，对象 key 在句里以别名出现。
- `A.goal=help`：主体 A 来自全部 entity，help 来自目标词表。

问题出在第 1 条和第 3 条之间。`<world>` 只是 `has` 的主体，所以 `world.chapter` 和 `world.present` 都没有对应的候选关系。网络写不出这两个键，第 3 条却把它们列为「事实层能表达的键」。下面在第 3 条里修正。

## 第 2 条：pending 改成 met

不会在没打过招呼时触发。前提是 requires 写成 `("A.met.B", True)`：缺失的 met 不写键，条件读到缺失就判为不成立。

会出现另一个回归。pending 是一次性的闩，met 打上之后一直成立，所以招呼过后 explain 和 lie 可以反复触发，也可以先后都触发。要恢复闩的效果，只用已有关系就够：再加一条否定条件，判断 explain/lie 自己的效果还没有生效。以 explain 写 `B.knows.key`、lie 写 `B.belief` 为例：

```python
# explain
requires = [("A.met.B", True), ("B.knows.key", ("not", True)), ("B.belief", ("not", True))]
# lie
requires = [("A.met.B", True), ("B.knows.key", ("not", True)), ("B.belief", ("not", True))]
```

如果这两个块的效果键不是这两个，就把条件换成各自实际写入的 knows/belief 键。

另外有一个方向问题。招呼句的主语可能是 B，网络可能写出 `B.met.A`，这时 explain 读不到 `A.met.B`。第 2 条应补一句：「met 按无序对处理，`from_slots_state` 和 `to_state` 都按实体表顺序把它规范成 `X.met.Y`。」

## 第 3 条：trust 回写

会混。假设 `from_slots_state` 只在信任值非零时生成 trust 事实，那么「没有 trust 事实」对应两种原状态：键原本就不存在，或者值为 0。无条件写 0，会给原本没有 trust 键的状态凭空加上这个键。依赖 trust 的条件随之从「缺失、不成立」变成「值为 0」，与手写效果投影后的结果不一致，teacher-forcing 的比对会出现假差异。

trust 的回写规则：

- 有 trust 事实：写这条事实的值。
- 没有 trust 事实，且输入状态里有 `B.trust`：写 0。这对应「被删掉」或「原本就是 0」，两种情况都与 `from_slots_state` 的映射互逆。
- 没有 trust 事实，且输入状态里没有 `B.trust`：不写这个键。

修正后的第 3 条：

> `to_state` 只写事实层能表达的键：pos、goal、对第一个实体的 trust、knows、belief、met、world.key。world.chapter、world.present 和 clock 一样从输入状态原样带过（present 若要随 `at` 变化，由 `at` 事实推出，不作为候选）。事实里没有的 knows/met 不写键。trust 按上面的规则回写：有事实写其值；没有事实时，输入状态有该键就写 0，没有就不写。

## 签名改动

按上面的规则，`to_state` 需要读输入状态：

```python
def to_state(facts: FactSet, prev: dict) -> dict
```