"""请 Opus 审这一轮的时间输入。只写文件，不往控制台打正文。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 这一轮改了什么

更新网络每一步的输入是「句子 + 这一拍的时间」。
时间特征 4 维：clock/30、恒为 1 的「这一拍向前一格」、sin、cos。
句子向量和时间向量相加，得到原来的 e，操作头和新增头都用这个 e。
Wt 从全 0 开始。随机初始化时，同一句在第 0 拍和第 5 拍变成不同输入，招呼只在第 0 拍见过「见过面」，后面写不出 met，八局都走不完。
apply(state, text, clock) 返回 (事实, clock+1)。游戏循环不再用拍号覆盖时钟。空转、收束也占一拍。

另外试过把「函数性关系真的换了对象」的组按 16 倍加权（店长改目标在 431 步里只有 31 步）。
结果：C.goal 从 0/8 变成 8/8，但 A.knows.key、A.met.B、world.key 全变成 0，阈值标定到 1.0，自由对局 0/8。这个加权已经撤掉。

# 同一套留出（训练 48 集 / 验证 60 集 / 测试 16 集，16 epoch）

时钟每步 +1：135/135。
整步 108/135（上一轮没有时间时是 109/135）。变化的键 133/162（上一轮 134/162）。
A.pos 13/16，A.goal 18/19，B.goal 0/4，C.goal 0/8，B.trust 51/54，
A.knows.key 15/16，A.knows.c 11/11，A.met.B 11/16，world.key 14/14。
阈值 0.69。自由对局 8/8 都收到 end_help。
c_cancel 和 cover 会被选中，但 C.goal 仍是 wait，所以 end_leave 和 end_cover 的条件到不了。
Wt 的绝对值均值训练后是 0.047。

便利店里，故事句的效果本身不随时刻变化。时刻只决定哪一块能被选（例如 clock>=4 才能给店长打电话）。

# 请只回答

1. 时间加进 e、Wt 从 0 开始、状态时钟由这一步 +1，这是不是「每个输入都同时考虑句子和时间的推移」？若不是，改哪一个张量，不要再加一条旁路。
2. C.goal 要写成 done，但不能再把多值关系的梯度压没。只改一处。不要放宽 0.95 的精确率下界，也不要改招呼的条件。
3. 按现在的写回，end_help 这条能不能直接当游戏里的状态更新用？另外两条结局还差的那一个键是什么？
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做等变结构预测的实现者。只回答这三个问题，用中文，不写客套。",
        PROMPT, model="claude-opus-5-5", max_tokens=2000)
    path = os.path.join(ROOT, "models", "opus_plan_time.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    sys.stdout.buffer.write(("written %d\n" % len(text)).encode("ascii"))


if __name__ == "__main__":
    main()
