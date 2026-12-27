"""往返 22/22 之后，请 Opus 规定训练和接入。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

教会章 22 条状态差已经能经 from_demo / to_demo 原样走回，实测 22/22。
现在要让更新网络在游戏里写这一章的状态。请规定这一轮要写的训练和接入。不要菜单。
接入条件写死。达不到就不接，游戏继续用手写块。

# 数据

`data/church_delta/train.jsonl` 11 条，`holdout.jsonl` 11 条。每条有玩家原文 `text`、整回合的 `before` 和 `after`。
留出句是训练句的另一种说法，效果相同。留出集不参与训练，不调阈值，不选检查点。
监督是整回合：输入是这一句玩家文字和 before，目标是 after。不要按 beats 拆开训，beats 里没有各自的句子。
`choice` 不是写入目标。它仍由提交后的状态在客户端推出来。

这 11 条里没有「原地交谈」。`tools/test_fate_chapter.cjs` 里有五句问话，手写块不改状态：
为什么要去教会、去教会有什么用？、如果我去教会呢、可以让 Saber 去教会吗？、为什么要答应契约。
它们不在金标里。

# 现有训练器

`tools/train_fate_updater.py` 按链切分，至少要三条链，而且会把留出混进同一次切分。这两条文件不能直接丢给它。
`Updater.train` 吃的是 (FactSet, FactSet, 文本, clock)。FactSet 用 `fate_state.from_demo`。
别名表用 `train_fate_updater.py` 里现成的 `ALIASES`。
v8 的检查点不动，也不加载。

# 游戏现在谁在写

浏览器里 `chapterTurn` 改存档，然后才可选地调用 `/render` 把已经提交的差写成对白。
网络在 Python 里，`Updater.apply(state, text, clock)` 返回新的 FactSet。
没有 PASS 文件时，服务不加载任何更新网络。

# 请输出

1. 训练脚本写在哪，读哪些行，文本用哪一个字段，时钟用 before.tick。权重存到哪个新目录。epoch、学习率、seed 写死，不要在留出集上重跑着挑。
2. 训完只在 holdout 上评一次。评的是整回合 after：每人的地点、affinity、knowledge、promise、contract、ended、events。全部相同才算这条对。给出接进游戏的门槛。
3. 服务端新入口的路径、请求和响应。响应里要有网络写回的状态，让客户端能替换手写块的写入。说清楚问话和不改状态的句子走哪条现有路径，不交给网络。
4. 客户端在什么条件下改用这个入口。没有 PASS 时行为与现在相同。
5. 达不到门槛时写不写 PASS，游戏继续用谁写状态。
6. 明确不要做的事。

直接写。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做交互叙事系统的实现者。规定这一轮的训练和接入条件。"
        "用中文，不写客套，不给备选。",
        PROMPT, model="claude-opus-5-5", max_tokens=4000)
    path = os.path.join(ROOT, "models", "opus_plan_commit.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
