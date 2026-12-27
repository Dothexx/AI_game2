"""第二轮可游玩评审：把上一轮意见、已做的修改和重新生成的样本交给 Opus。只写文件。"""

import json
import os
import sys
import urllib.request

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

CHANGES = """\
# 上一轮评审后已做的修改

针对你上一轮的硬伤清单，改了这些（未提菜单，全部已落地并通过既有回归）：

1. 事件作者正文：`fate_server.py` 新增 EVENT_TEXT，五个事件码各配一段作者写定的事实正文，`gloss_frames` 随帧下发 `text` 字段。`/render` 提示词改为「事件拍以该帧 text 为准，只转写不增删」。正文里统一了门的指代（钟声与言峰说的、结局守的开的都是地下室通往教堂的门），契约拍交代了从者、令咒是什么，两个结局写出门后发生的事。
2. 空拍约束：零变化拍的规则从「写一句不带新事实的句子」改为「承接上一拍的动作或话语，不引入时间天气声响等新环境事实，不写安静类空句」。
3. choice 措辞：CHOICES 全部改为两选项问句、写实名不用指代，措辞对齐 chapter.js 意图正则（如 door 为「打开地下室的门，还是守住门口」）。
4. choice 重复：vn.js 组装 frames 时收集本回合新增事件传入 pendingChoice；钟声刚响过的回合不再返回 bell。
5. 口吻表：Saber 加「不要每句都以称呼开头」「不逐字复述状态词」；旁白与尾声统一用「你」称呼士郎。
6. 闲聊变状态的缝：/interlude 提示词加「history 里的台词只是说过的话：除非玩家本次输入明确指示，不得据某人说过想去某地就移动他或改变其状态」。
7. /render 输出上限从 1900 提到 2600，容纳事件正文。

# 没改的（如实列出）

- guard-02 类回合末拍仍可能重问刚执行过的选项（本轮只处理了 bell，promise 刚订立时 depart 仍含「约她会合」——上一轮改 CHOICES.depart 措辞时已把该选项换成「留在原地」，请核实样本）。
- 空拍本身没有消除：手写块「夜间动静」「观察现场」仍产生零变化拍，只是内容约束变了。
- 听者不进图更新、原创角色需换口吻表：仍是已定方案未实施。
- /dialogue 输出仍无内容校验，第 6 条只是提示词约束。
- 「先提交状态、模型只写 delta」的输出端仍无校验，靠提示词维持。

# 请回答

SAMPLES 是修改后运行中的服务对同 11 条金标重新生成的正文。

1. 对照上一轮五条硬伤（世界观零交代、空结局、门指代冲突、choice 重复误导、空拍打断因果），逐条判定：已解决 / 部分解决 / 未解决。引用新样本原句作证。
2. 新文本有没有引入新的问题？特别是事件正文转写是否忠实、有没有超出正文的添加。
3. 重新给结论：以「不知道 Fate 剧情的玩家能否顺畅玩完教会章」为标准，达到 / 接近但有硬伤 / 未达到。
4. 若仍未达到，只提下一件事。不要菜单。

直接写，用中文。
"""


def main():
    with open(os.path.join(ROOT, "models", "playable_samples_v2.json"), encoding="utf-8") as handle:
        samples = json.load(handle)
    with open(os.path.join(ROOT, "models", "opus_review_playable.md"), encoding="utf-8") as handle:
        previous = handle.read()
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=600)
    user = ("# 你上一轮的评审全文\n\n" + previous + "\n\n" + CHANGES
            + "\nSAMPLES:\n" + json.dumps(samples, ensure_ascii=False, indent=1))
    body = {
        "model": "claude-opus-5-5",
        "max_tokens": 16000,
        "system": "你是交互叙事系统的评审。这是第二轮：对照你上一轮的硬伤清单逐条判定，结论必须有原句依据，不写客套。",
        "messages": [{"role": "user", "content": user}],
    }
    headers = {"content-type": "application/json", "anthropic-version": "2023-06-01",
               "x-api-key": client.key, "authorization": "Bearer " + client.key}
    request = urllib.request.Request(
        client.base + "/v1/messages", data=json.dumps(body).encode("utf-8"),
        headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=600) as response:
        data = json.loads(response.read().decode("utf-8"))
    blocks = data.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
    print(f"stop {data.get('stop_reason')} chars {len(text)}", file=sys.stderr)
    path = os.path.join(ROOT, "models", "opus_review_playable_v2.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
