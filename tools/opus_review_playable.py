"""请 Opus 审当前架构，并评生成文本是否达到可游玩标准。只写文件。

先经运行中的 fate_server 用金标 frames 生成真实文本，再连同架构说明交给 Opus。
"""

import json
import os
import sys
import urllib.request

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"
BASE = "http://127.0.0.1:8767"


def sample_lines():
    """把 11 条教会金标的 beats 送 /render，收集实际生成的正文。服务须在跑。"""
    samples = []
    path = os.path.join(ROOT, "data", "church_delta", "train.jsonl")
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            row = json.loads(raw)
            frames = [{"who": b["who"], "delta": b["delta"]} for b in row["beats"]]
            body = json.dumps({"player": row["text"], "initial": {},
                               "frames": frames, "model": ""}).encode("utf-8")
            request = urllib.request.Request(
                BASE + "/render", data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "Origin": BASE, "Host": "127.0.0.1:8767"})
            try:
                with urllib.request.urlopen(request, timeout=90) as response:
                    lines = json.loads(response.read().decode("utf-8"))["lines"]
            except Exception as exc:
                lines = [f"（生成失败：{type(exc).__name__}）"] * len(frames)
            samples.append({"id": row["id"], "player": row["text"],
                            "beats": [{"who": f["who"], "delta": f["delta"], "line": t}
                                      for f, t in zip(frames, lines)]})
            print(f"rendered {row['id']}", file=sys.stderr)
    return samples


ARCH = """\
# 当前架构（请审核）

目标：图网络是剧情状态的唯一写入者，语言模型只根据已提交的状态差写对白。现状离目标还有距离，如实列出。

## 状态与写入

- 前端 `fate_demo/` 维护存档：每人 place/status/motive/emotion/health/energy/affinity，世界级 knowledge/promise/contract/events/ended/clues。
- 教会章 `chapter.js` 的写入者是手写块：`when` 读地点、在场、见闻、意图正则，`run` 直接改存档并返回一句手写中文。
- 更新网络 `church_delta_v2` 已加载（PASS 与权重 sha256 一致），但只用于给三个转述块排序（`church_rank`，冻结 GNN 加共享排序头）。它不写存档。
- 移动网络 `fate_updater_v8` 无 PASS，不加载。
- `/interlude`（章节推不动时的支线导演）是唯一让 LLM 提状态变化的入口：可返回 people 变化，经封闭词表和在场校验后由引擎 `applyPlan` 落实。

## 文本生成

三条路径，全部先提交状态再生成文本：
- `/render`：只收每拍 {who, delta}，白名单校验拒收任何多余字段。按已提交状态差写正文，末拍零变化时附从状态推出的 choice 码。失败留手写句。
- `/dialogue`：原地交谈，收当前说话人的图状态、见闻、最近 5 句，不写状态。
- `/interlude`：收全员图状态、最近 18 条历史、亲历记忆、物品，规划 3-9 拍。
- 新增：服务端 VOICES 口吻表按 who 注入三条路径的提示词。只含语气、句式、称呼，不含身份经历。声明口吻不是剧情事实。客户端不传人设文本。

## 已知未解决

1. 听者不进图更新：同一句话对 Saber 说和对凛说，`forward` 输入相同，无法学出不同反应。方案已定（听者作为输入、身份向量拆出槽平均、成对金标、留出集门槛），未实施。
2. 主线仍是 Fate 角色，模型靠预训练知识补人设；口吻表只补语气。原创剧本需要换表。
3. 手写块仍是教会章写入者，网络只排序。目标架构的「网络写状态」只在 `/interlude` 的受限通道里成立。
4. 非教会章走正则 `localTurn`，不进网络也不进模型。
"""

ASK = """\
# 请回答

## 一、架构审核
1. 上面架构里有没有自相矛盾或会在运行中出错的接缝？逐条指出，写明触发场景。没有就说没有。
2. 「先提交状态、模型只写 delta」这条边界，现在哪一处最薄弱？
3. 口吻表这个做法有没有漏洞？特别是它和「不得引入 delta 之外的事实」的约束是否自洽。

## 二、可游玩评价
下面 SAMPLES 是运行中的服务对 11 条教会金标实际生成的正文（含每拍 delta）。玩家输入是「player」，随后各拍是玩家看到的文本。
1. 逐条挑毛病：有没有说出 delta 之外的事实、口吻是否符合人物、末拍 choice 是否以问句交还玩家、语句是否通顺。引用原句。
2. 综合判断：以「一个不知道 Fate 剧情的玩家能否顺畅玩完教会章」为标准，现在的文本达到可游玩标准了吗？给结论：达到 / 接近但有硬伤 / 未达到。硬伤逐条列出。
3. 若未达到，只提一件事：先改哪里对可游玩提升最大。不要菜单。

直接写，用中文。
"""


def main():
    cache = os.path.join(ROOT, "models", "playable_samples.json")
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as handle:
            samples = json.load(handle)
        print(f"samples from cache: {len(samples)}", file=sys.stderr)
    else:
        samples = sample_lines()
        with open(cache, "w", encoding="utf-8") as handle:
            json.dump(samples, handle, ensure_ascii=False, indent=1)
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=600)
    user = ARCH + "\n" + ASK + "\nSAMPLES:\n" + json.dumps(samples, ensure_ascii=False, indent=1)
    body = {
        "model": "claude-opus-5-5",
        "max_tokens": 16000,
        "system": "你是交互叙事系统的评审。先审架构接缝，再按给定标准评文本。结论必须有原句依据，不写客套。",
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
    print(f"stop {data.get('stop_reason')} usage {data.get('usage')} chars {len(text)}", file=sys.stderr)
    path = os.path.join(ROOT, "models", "opus_review_playable.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
