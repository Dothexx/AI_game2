"""请 Opus 给 LLM 预处理的实现方案。只写文件，不把正文打到控制台。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"
ENV_PATH = os.path.join(ROOT, ".env")

PROMPT = """\
# 任务

给「LLM 预处理剧情句，再送进现有更新网络」出一个可以照着写的方案。
不要评审旧实验，不要建议再标数据。方案必须能落在下面这个接口上。

# 图实际吃什么

`Updater.apply(state, text)` 只收一个字符串。`sample_from_step` 用子串匹配别名（有别名表就只用别名，不再用槽位本名）。两个槽位都在句里出现才生成候选；自反关系只要求主体出现。方向头不看句法：谁的别名先出现，谁走「主体更早」那一列。整句向量是在组合式模板上拟合的 TF-IDF，没见过的词没有向量。

训练句就是这 6 个动词的模板，施事永远写在受事前面：

- give: `{a}把手里的{item}递给{b}`
- take: `{a}从{b}那儿拿走了{item}`
- meet: `{a}和{b}在门口撞上了`
- betray: `{a}把{b}的话转手卖给了别人`
- heal: `{a}替{b}包扎了手上的口子`
- promise: `{a}答应{b}，这件事由自己担着`

别名例子：A=小林/店员，B=客人/那位客，C=店长/值班的。物件只有水瓶、钥匙、雨伞。槽位是封闭的：表里没有的人不登记。

因此「艾琳把匕首塞进他手里」直接送进去，卡尔和匕首都不会成为候选。自由改写成「艾琳把匕首递给卡尔」也没用：艾琳、匕首不在表里，措辞也不在 TF-IDF 的训练分布里。

# 我准备写的方案

1. 新模块 `narrative/preprocess.py`。`apply` 保持只吃已经能匹配的句子，测试不走 LLM。
2. 新入口 `Updater.read(state, text, client)`。client 由调用方传入，并且必须已经用本项目 `.env` 建好。不改 `llm.py` 的默认路径。
3. LLM 只输出 JSON，不输出事实差：
   `{"events":[{"verb":"give","agent":"A","patient":"B","item":"水瓶"}]}`
   verb 只能是上面 6 个。agent、patient 只能是当前状态里的 entity 槽名。give/take 的 item 只能是符号表里已有的名字。对不上任何动词就 `{"events":[]}`。
4. 校验失败（动词越界、名字不在花名册、JSON 坏了）直接抛错，不把原句送进图。
5. 通过后用该动词的第 0 条模板渲染，表面名字用别名表里最长的那一个。再按顺序 `apply`。空列表就返回状态副本，不调用网络。
6. 提示词里只放：花名册（槽名、类型、别名）、当前事实、上面 6 条模板。不让模型发明槽位。

离开、知道、在场、没点名的地点，这张网没有对应的训练句，所以不收进事件。不要为它们另造一套解码。

# 请你出的方案

按这个接口表态：上面 6 条里哪条该换掉，换成什么。要写到函数签名、JSON 字段、哪一种错误抛错、哪一种输入得到空事件。

不要建议 LLM 直接出事实三元组。不要建议预训练编码器。不要把「解析失败就用原句」写成兜底。若你认为封闭的 6 个动词不该是边界，给出仍旧只调用 `apply(state, str)` 的替代合同，并说明渲染出的字符串为什么落在现有 TF-IDF 和方向头能读的分布里。
"""


def main():
    client = Client(env=load_env(ENV_PATH), timeout=300)
    text = client.complete(
        "你是做交互叙事系统的实现者。只给能写进现有代码的方案，"
        "不写背景，不写客套。用中文。",
        PROMPT, model="claude-opus-5-5", max_tokens=4000)
    path = os.path.join(ROOT, "models", "opus_plan_preprocess.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
