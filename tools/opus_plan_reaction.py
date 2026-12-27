"""请 Opus 给「同一句话、不同人物不同反应」出一套方案。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

冬木手记的目标仍是：图网络是剧情状态的唯一写入者，语言模型只根据已经提交的状态差写对白。
现在的问题是：士郎的同一句话，Saber 和凛应能走出不同的状态更新。图目前做不到。
请出一套方案。只规定现在要改的机制，改动必须能落到现有文件。不要菜单，不给备选。

# 图现在怎么打分

`narrative/update.py` 的 `forward`：

- 一句玩家的话编码成一个向量，这一拍所有候选边共用。
- 每个人是一个槽。槽向量是这个人当前全部事实的平均：`at`、`goal`、`knows`、`trust`、`named` 等混在一起。
- 第二跳只把 `at` / `knows` 写到对象槽上。人物槽保持自己事实的平均，不接收同地其他人的状态。
- 函数性关系（`goal`、`trust`）按 (主体, 关系) 做 softmax，同一拍里不同的人可以改成不同的值。
- 多值关系在教会模型上是 `multi_scope=edge`：每个 (关系, 对象) 留最高的主体。`models/church_delta_v2` 训练时设了 `full_event=True`。
- `link_vector` 算过每个槽在句子里的出现强度，放进 batch 的 `fact_link`。`forward` 不读它。
- 句子里名字的位置只进 `cand_dir` / `cand_gap`。主体或对象没被点到时，这两项是 0。

教会模型 `models/church_delta_v2/meta.json` 的关系是：
at、goal、knows、trust、chapter、named、source、target、phase、bound、occurred、ended。
没有 emotion、status。别名里 saber 和 rin 都包含「她」。

`named` 已写成事实：`named(saber, 名:Saber)`、`named(rin, 名:远坂凛)`。槽位编号没有单独的参数。

# 对局里谁在写状态

教会章 `chapterSteps` 由手写块写存档：地点、knowledge、promise、contract、fired、affinity、ended。
网络只在三个转述块同时合格时给它们排序，比的是谁已知、谁未知。
`/render` 只收到 `who` 和这一拍的 delta，不更新图。勾选文本生成也不会把人设交给模型。
`dialogueView` 会按点名选出一个说话人，只用于原地交谈，不参与图更新。

现有教会金标是 11 条剧情动作（缔约、移动、转述、开门、守门）。没有「同一局面、同一句话、Saber 与凛的 after 不同」这种成对样本。

# 不许做的事

- 不把人设散文放进图，也不把人设塞进 `/render` 请求体。
- 不让模型返回 people 或任何状态字段。
- 不把没有 PASS 的检查点接进 `fate_server.py`。
- 不重训 `models/fate_updater_v8`，不改它的移动头。
- 不改手写块返回的中文句。

# 请输出

1. 同一句话打到两个在场的人身上时，现在哪一个机制让她们的更新相同。指出是槽向量平均掉了身份、句子不指定听者、`fact_link` 没进 `forward`、两人共用「她」，还是根本没有成对金标。哪一个是现在这一步的原因。
2. 一套写入方案：这一拍的候选边以谁为主体，打分输入哪几段，身份向量和当前边怎么拼。写明改 `forward` 的哪一处拼接，还是只改调用方式、不动 `forward`。
3. 金标长什么样。同一句要让 Saber 的 trust 或 goal 变、凛不变，样本里必须有哪几个字段。现有 11 条够不够。不够的话，先补样本还是先改网络。
4. 这一套做完之后，用什么数决定能不能接到游戏里。门槛必须能在看模型预测之前或只在留出集上算，写明留出集不能和训练集是同一局面的改写。
5. 明确不要做的事。

直接写。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做图状态更新的实现者。先指出同一句话无法区分人物的那一个机制，再规定一套写入方案。"
        "用中文，不写客套，不给备选。",
        PROMPT, model="claude-opus-5-5", max_tokens=8000)
    path = os.path.join(ROOT, "models", "opus_plan_reaction.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
