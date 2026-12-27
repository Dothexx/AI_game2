"""请 Opus 审冬木手记离目标架构还差哪一处，并给出这一处的改法。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

冬木手记的目标是：图网络是剧情状态的唯一写入者，语言模型只根据已经提交的状态差写对白。
审核下面的距离判断。只改写错的句子。然后规定现在要改的那一处，改完的字段和提示词必须能直接写进现有文件。不要菜单。

# 现在实际在跑的循环

新游戏从 `chapterStart()` 进入 `church-meeting-v1`。玩家提交后：

- 教会章或问句走 `chapterTurn` / `conversation`。手写块在 `run` 里直接改存档：`relocate` 写地点，`learn` 写 knowledge，另外写 promise、contract、fired、affinity、clues、ended。块同时返回 `[who, 一句中文]`。
- `vn.js` 在块跑完之后，若勾了文本生成，把每拍的 `who`、这句中文（字段名 `anchor`）、以及这一拍结束后的状态快照发给 `/render`。`/render` 的提示词要求「把状态快照与事件简纲写成剧本」。模型返回的 `lines` 覆盖 `b.text`。模型失败就留下手写句。
- 原地交谈走 `/dialogue`。请求里没有手写句，提示词禁止移动、缔约、改关系、发明线索。
- 非教会章走 `localTurn`：正则 `travelOrder` 写地点，或 `advance` 按场景表推进。这条不调用模型，也不调用网络。当前开局不走这里。
- 客户端不请求 `/script`。`/script` 仍要求模型自己写 `people.place` 和心理字段，服务端顺便算 `network_diffs`，没有人读。

# 网络

`models/fate_updater_v8/PASS.json` 不存在，服务不加载更新网络。v8 的 `movement_eval.json`：`pass` 为 false。绑定留出集精确率 0.997、召回 0.913。fate 测试链精确率 1.0、召回 0.2（正确 3，漏 12）。movement_opus 精确率 0.556（误移动 4，漏 18）。五句探针第 1、5 句地点不对。教会重放正确 0、漏 4。
训练过的关系只有 at、goal、chapter、status、emotion、health、energy、named。教会章真正分支用的 knowledge、promise、contract、fired 不在这张表里。

# 距离（请审核）

1. 写入者仍是手写块和正则。网络不在循环里，而且教会重放四次移动全漏，不能当写入者。
2. 文本层的顺序已经是先改状态再叫模型，但模型收到的是手写句本身。它在改写剧本，不是在根据状态差写对白。
3. 最后一拍「交还决定」通常不改任何字段。开门还是守门、是否缔约，只写在那句提示里。拿掉手写句之后，模型看不见这个选择。
4. `/dialogue` 已经不写状态。`/script` 仍是另一套会写状态的导演，只是客户端没接。

# 不许重开的决定

- 不加载没有 PASS.json 的检查点，不把网络接成写入者。
- 不改 `narrative/update.py`，不重训，不重标。
- 不把 `/script` 接回客户端，不让模型返回 people 或任何状态字段。
- 不改手写块的 `when` / `run`，不改它们返回的中文句。教会重放和 `tools/test_fate_chapter.cjs` 仍读这些句子。
- 不改 `/dialogue`。
- 未勾文本生成时，画面上仍是手写句。
- 这一处只动 `fate_demo/vn.js` 的 `/render` 请求体，和 `fate_server.py` 的 `/render` 提示词与校验。

# 请输出

1. 上面四条距离，哪条写错了。错在哪一个事实。
2. 现在只改渲染合同。请求体不再含手写句。写出 `frames[i]` 的字段：哪些留下，哪个字段替换 `anchor`。这个字段只能由该拍 `route.before` 和该拍 `graph` 算出来，加上「交还决定」这种零变化拍还需要的那一个选择描述。选择描述必须从已经成立的状态推出来，不能把手写句截一段塞进去。列出允许出现的选择描述，和它们对应的状态条件。
3. 新的 `/render` 提示词全文。要求模型只依据这个字段写 who 的一两句，不新增状态，最后一拍把选择交还玩家。输出仍是 `{lines:[...]}`。
4. 服务端除了现有的条数和长度校验，还要拒绝哪一种请求。
5. 明确不要做的事。

直接写。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做交互叙事系统的实现者。先核对事实，再规定渲染合同里要改的字段。"
        "用中文，不写客套，不给备选。",
        PROMPT, model="claude-opus-5-5", max_tokens=3500)
    path = os.path.join(ROOT, "models", "opus_plan_render.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
