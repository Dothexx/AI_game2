# 教会章更新网络：训练与接入规定

## 1. 训练

**脚本**：`tools/train_church_delta.py`，新文件。`tools/train_fate_updater.py` 不改，只从里面 import `ALIASES`。

**读入**：
- 只读 `data/church_delta/train.jsonl` 的全部 11 行，按文件顺序读，不切分，不打乱成链。
- 脚本里不得出现 `holdout.jsonl` 的路径。

**每行构造一条样本** `(FactSet_before, FactSet_after, text, clock)`：
- `text` 取该行的 `text` 字段，原样使用，不做规范化。
- `FactSet_before = fate_state.from_demo(before)`。
- `FactSet_after = fate_state.from_demo(after)`。
- `clock = before.tick`。
- 转换前从 `before` 和 `after` 里删掉 `choice` 字段。`choice` 不进输入，也不进目标。
- 整回合一条样本。不读 `beats`，也不按 `beats` 拆分。

**模型**：
- 新建 `Updater`，随机初始化。
- 不加载 v8 检查点，也不读 v8 目录。

**超参，写死在脚本常量里，不接受命令行覆盖**：
- `SEED = 20250`，设到 `random`、`numpy`、`torch`，并开启 deterministic。
- `EPOCHS = 80`
- `LR = 3e-4`
- 不早停，不选检查点。只保存最后一个 epoch 的权重。

**输出目录**：`models/church_delta_v1/`
- `weights.pt`
- `train_meta.json`：seed、epochs、lr、`train.jsonl` 的 sha256、`weights.pt` 的 sha256，以及训练集复现结果。

训练集复现结果的算法：对 11 条训练样本执行 `to_demo(apply(before, text, tick))`，与 `after` 比较，记录对了几条。这个数字只记录，不作门槛。

## 2. 评测，只做一次

**脚本**：`tools/eval_church_delta.py`

**一次性约束**：启动时如果 `models/church_delta_v1/eval.json` 已存在，直接退出，不评。这条保证留出集只评一次。

**流程**：
1. 加载 `models/church_delta_v1/weights.pt`。
2. 核对它的 sha256 与 `train_meta.json` 里记录的一致，不一致就退出。
3. 对 `holdout.jsonl` 的 11 行逐条计算 `pred = to_demo(Updater.apply(from_demo(before), text, before.tick))`。`before` 和 `after` 同样先删掉 `choice`。
4. 每个角色比较以下字段，与 `after` 逐项相同：地点、affinity、knowledge、promise、contract、ended。
5. 再比较 `events`，按 `to_demo` 的输出原样比较，包括顺序。
6. 上述全部相同，这一条才算对。

**`eval.json` 内容**：
- 每条留出的 `text`。
- 是否正确。
- 不一致的字段路径和两边的值。
- 总数，形如 `n/11`。
- `weights.pt` 的 sha256。

**门槛**：holdout 11/11。少一条也不接。

**通过时**：写 `models/church_delta_v1/PASS`，内容只有一行，是 `weights.pt` 的 sha256。

## 3. 服务端入口

**加载条件**：服务启动时检查两件事。
- `models/church_delta_v1/PASS` 存在。
- PASS 里的 sha256 与 `weights.pt` 实算的一致。

两条都满足才加载网络并注册下面两个路由。否则什么都不加载，两个路由都不注册，客户端请求会得到 404。

**`GET /church/status`**

响应 200：
```json
{"enabled": true, "model": "church_delta_v1", "weights_sha256": "<sha>"}
```

**`POST /church/apply`**

请求：
```json
{"text": "<玩家原文>", "before": <整回合状态，与 jsonl 中 before 同格式，不含 choice>}
```

处理：
- `clock` 取 `before.tick`，客户端不另传。
- 计算 `after = to_demo(Updater.apply(from_demo(before), text, before.tick))`。

响应 200：
```json
{"after": <整回合状态，与 jsonl 中 after 同格式，不含 choice>, "model": "church_delta_v1", "weights_sha256": "<sha>"}
```

错误：
- `from_demo` 失败返回 400。
- `apply` 抛异常返回 500。
- 两种情况都不返回部分状态。

**问话和不改状态的句子不进这个入口。** 它们走现有路径：浏览器里 `chapterTurn` 的手写块判定为原地交谈，不改存档，然后照旧可选地调用 `/render`。这包括 `tools/test_fate_chapter.cjs` 里的五句：为什么要去教会、去教会有什么用？、如果我去教会呢、可以让 Saber 去教会吗？、为什么要答应契约。服务端不对这些句子做任何判定。

## 4. 客户端切换条件

**启动时**：请求一次 `GET /church/status`。只有返回 200 且 `enabled: true` 时，才把 `churchNet` 置为可用。404、超时或其他任何结果都视为不可用。

**每个回合**，以下条件同时满足才调用 `/church/apply`：
1. `churchNet` 可用。
2. 当前章节是教会章。
3. 用 `chapterTurn` 的手写块在存档的副本上试算本回合，结果相对 `before` 有状态变化。没有变化的回合，也就是问话和原地交谈，按现在的路径处理，不发请求。

**满足条件时的流程**：
1. 把 `text` 和 `before` 发给 `/church/apply`。
2. 返回 200 时，用响应里的 `after` 替换手写块的写入并提交存档。
3. 由提交后的状态推出 `choice`。
4. 照旧可选地调用 `/render`，把已提交的差写成对白。

**请求失败**：返回非 200 或超时，本回合提交手写块的试算结果，流程和现在相同。

**没有 PASS 时**：status 返回 404，`churchNet` 不可用。除了这一次 status 请求，客户端行为与现在完全相同。

**测试**：`tools/test_fate_chapter.cjs` 要在两种服务状态下各跑一遍并通过，一种有 PASS，一种无 PASS。五句问话在两种状态下都不改存档。

## 5. 达不到门槛时

- 不写 PASS。
- `eval.json` 照写，记录失败的条目。
- `weights.pt` 留在目录里，服务不加载。
- 游戏继续用 `chapterTurn` 手写块写教会章状态。
- 不得改超参或改代码后在同一份 holdout 上再评。下一次尝试要新开版本目录，例如 `models/church_delta_v2/`，并使用新的留出数据。

## 6. 不要做的事

**数据**
- 不用 holdout 训练、调阈值、选 epoch、选检查点。
- 不删除 `eval.json` 来重评。
- 不把五句问话加进训练集或金标。

**训练**
- 不用 `tools/train_fate_updater.py` 的切分逻辑训练这两份文件，也不修改那个文件。
- 不加载、不覆盖、不微调 v8 检查点。
- 不按 beats 拆分监督。
- 不把 `choice` 作为写入目标，服务端也不返回 `choice`。

**评测**
- 不放宽比较规则，例如忽略 events 顺序、容忍 affinity 差值、只比部分角色。
- 门槛不设成低于 11/11。

**接入**
- 网络不用于教会章以外的章节。
- 服务端不判定问话，不让网络处理不改状态的回合。
- 不让 `/render` 写状态。`/render` 只描述已提交的差。
- 没有 PASS 时不加载任何更新网络，也不提供 `/church/*` 路由。