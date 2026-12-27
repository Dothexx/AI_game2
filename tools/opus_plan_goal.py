"""请 Opus 审目标槽位无法区分的诊断和嵌入方案。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 诊断

便利店这一局已经由更新网络写状态。留出 16 集：整步 91/135，变化的键 111/162。
A.pos 13/16，B.trust 51/54，A.knows.key 15/16，world.key 14/14，A.met.B 10/16，A.goal 0/19。
种子 2 能走到 end_help。种子 3 和 4 停在招呼上，因为那一拍没写成 A.met.B，闩不合，招呼可以每拍再选。

A.goal 失败的原因已经定位，不是数据少。

槽位向量是「碰到这个槽位的事实」的平均。serve/find/wait 当前有人拿着，有向量。
help/leave/done/cover 在换目标之前没有事实，池化结果都是 0。
候选特征是 [主体槽位, 关系嵌入, 对象槽位, 整句向量]。对象槽位都是 0，整句向量对同一句的每条候选都一样。
所以 help 和 leave 的输入完全相同，softmax 无法学习。测到的目标 argmax 是 1/25。

at 能到 13/16，是因为四个地点里通常只有 back 没人，零向量只有一个，模型学的是「空着的那个地点」。
目标空着的有四个，这个办法用不了。

met 的最高分候选在有金标的步上是对的。10/16 是因为标定阈值 0.93，另外 6 次最高分没过线。
不把 0.95 的下界放宽。

# 准备改的

封闭词表（先 goal 后 at，顺序写进模型）每个名字一个 dim 维嵌入，拼到对象槽位向量后面。
W3 的输入因此多一个 dim。槽位池化不动，所以「谁站在这个地点」还在。
嵌入按下标取，不按槽位编号取。换一套目标词表就要重训，这和文本向量的词表一样。
名字本身不进参数。等变性测试测的是事实编码器，不测这张表。

然后重训便利店模型，再量 A.goal、A.met.B，以及三个种子能不能走完。

# 请只回答

1. 嵌入拼在对象槽位后面，是否还会把 help 和 leave 收成同一个输入？若会，改哪一段特征。
2. 有没有一种不靠名字、也不靠词表下标的做法，能在「四个空目标」上仍然等变？若没有，直接说没有。
3. met 没过 0.93 的那 6 拍，除了保持不写，游戏循环上要不要改招呼的可重复性？若要改，只改一个条件，不要另加兜底状态。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做等变结构预测的实现者。只回答这三个问题，用中文，不写客套。",
        PROMPT, model="claude-opus-5-5", max_tokens=2000)
    path = os.path.join(ROOT, "models", "opus_plan_goal.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
