"""把 20/22 的实测交给 Opus，规定好感这一处怎么进事实层。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

冬木手记要让更新网络在教会章里写状态。手写块仍是现在的写入者。
上一份方案只补了 ended。往返已经量完。请规定现在只改的一处，让往返能到 22/22。不要菜单。

# 实测

22 条里 20 条往返一致。不一致的只有 train 和 holdout 的 guard-01，都是第一拍：

- 金标 delta：contract false→true，event fixed:summon，affinity saber by +2。
- from_demo 再 to_demo：contract 和 event 都回来了，affinity 是空的。

其余 20 条，包括守门 ending:guard 和开门 ending:open 的 ended，逐拍一致。
按上一份门槛，不到 22/22 不训练。所以这一轮仍然不训。

# 好感现在怎么存

教会章的存量在 `people[id].affinity`，是整数。开局每人 0，缔结契约时 Saber 变成 2。delta 写的是 `{who, by}`，by 是这一拍的增量。
`trust` 已在事实层：主体对人，取值 0 到 5。`from_demo` 只在调用方另传 `affinity` 字典时才写 trust，不读 `people[id].affinity`。`to_demo` 把人物字典从 initial 抄过去，不看 trust，所以存量不会变。
0 到 5 的夹取这一轮不动。教会章的存量是 0 和 2，落在这档里。

# 不许做的事

- 不训练，不写检查点，不把网络接进游戏。
- 不改 `narrative/update.py`，不改 `tools/church_delta.cjs`，不改 `/render`。
- 不改 trust 的取值档数。
- 不把 `choice` 写进事实层。

# 请输出

1. 这一处改 `narrative/fate_state.py` 的哪两个函数。`from_demo` 怎么从 `people[id].affinity` 写成 trust，对象是谁，0 怎么处理。`to_demo` 怎么把 trust 写回 `people[id].affinity`。没有 trust 事实时，存量保持 initial 里的数，还是写成 0。选一个，并说明选它才不会把「没有事实」和「好感为 0」在这 22 条里变成假的增量。
2. 改完之后往返仍用上一份的算法：逐拍 before/after 过 from_demo，to_demo 还原，和 delta 比，不算 choice。门槛仍是 22/22。
3. 若你判断改完仍到不了 22/22，写出还会丢的那一个字段。不要顺手把那个字段也补上。
4. 明确不要做的事。

直接写。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做状态映射的实现者。只规定好感这一处怎么进出事实层。"
        "用中文，不写客套，不给备选。",
        PROMPT, model="claude-opus-5-5", max_tokens=2500)
    path = os.path.join(ROOT, "models", "opus_plan_affinity.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
