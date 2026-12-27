"""请 Opus 规定教会章金标的下一步。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

冬木手记的目标仍是：图网络是剧情状态的唯一写入者，语言模型只根据已经提交的状态差写对白。
手写块还在写存档。地点网络 v8 没有 PASS.json，这一轮不许再改它。
请规定现在只做的一件事。不要菜单。改动必须能落到现有代码上。

# 已经有的金标

`data/church_delta/train.jsonl` 和 `holdout.jsonl` 各 11 条。生成器是 `tools/church_delta.cjs`。
每条是一条玩家指令、`before`、`after`，以及这一回合里各拍的 `beats`。`beats` 的 delta 就是 `/render` 在用的那份。
留出集是训练句的另一种说法，效果已经被生成器核成和训练句相同。例如「我来守门」对「我来保护入口」。
留出集不拿来调阈值，也不拿来选检查点。

11 条训练句的非空差：

1. 答应契约：contract false→true，event fixed:summon，Saber 好感 +2。
2. 我们约定在教会会合：promise 从空到 {from:saber,to:shirou,place:church,status:open}。
3. 我去教会，Saber 留在仓库：士郎 warehouse→church；随后士郎得知 bell，event chapel-bell。两拍。
4. 我等她赴约：Saber warehouse→church，promise open→kept。同一拍。
5. 告诉 Saber 我听到了两声钟：Saber 得知 bell。
6. 问神父为什么锁门：event chapel-answer。
7. 我来守门：ended false→true，event ending:guard。
8. 请 Saber 先去教会，我留下：Saber warehouse→church；随后 Saber 得知 bell，event chapel-bell。
9. 我去教会：士郎 warehouse→church；promise open→kept；士郎得知 bell。三拍。这一拍没有新的 chapel-bell，因为标记已经在。
10. 问神父钟声意味着什么：event chapel-answer。
11. 打开门：ended false→true，event ending:open。

`choice` 不在差里。它由已经提交的状态推出来，只给渲染用。

# 现有训练器对不上的地方

`tools/train_fate_updater.py` 的 `triples_from` 把 `before`/`after` 交给 `fate_state.from_demo`，文本用整句。
`from_demo` 不读 `people.affinity`，也不写 `ended`。好感要另外传入，而且 trust 被夹到 0–5。
`to_demo` 不还原 `ended`。
所以这 11 条不能原样塞进现有的 `triples_from`。地点、knows、promise、contract、occurred 能进事实层。ended 和这一章的好感增量进不去。

v8 的移动验收仍是：留出精确率不低于 0.95。那扇门没有过，这一轮不重开。

# 不许做的事

- 不把没有 PASS.json 的检查点接进 `fate_server.py`。
- 不改 `/render`、`/dialogue`，不把 `/script` 接回客户端。
- 不用留出集调阈值或选检查点。
- 不重训 `models/fate_updater_v8`，不改 `narrative/update.py` 的移动头。
- 不把 `choice` 当成要学习的写入。

# 请输出

1. 用这 11 对去训练现有更新网络，这一步成立还是不成立。不成立的话，指出是样本数、留出集和训练集是同一批局面的改写，还是 ended 与好感进不了事实层。哪一个是现在这一步的原因。
2. 现在只做一件事。写明改哪个文件、输入是什么、输出是什么。如果要先补一个事实，只补一个，并写明它在 `from_demo` / `to_demo` 里的关系名和取值。
3. 这一件做完之后，用什么数决定训不训。那个数必须能在训练前从这 22 条里算出来，不看模型预测。给出门槛。
4. 明确不要做的事。

直接写。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做结构化预测的实现者。先判断这 11 对能不能训，再规定现在只做的一件事。"
        "用中文，不写客套，不给备选。",
        PROMPT, model="claude-opus-5-5", max_tokens=3500)
    path = os.path.join(ROOT, "models", "opus_plan_church.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
