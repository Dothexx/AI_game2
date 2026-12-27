"""让 Opus 扮演玩家实际玩教会章，记录它的输入、看到的文本和感受，最后提改进方向。

用法: python tools/opus_play_session.py
前提: fate_server.py 正在 8767 端口运行。
输出: models/opus_play_session.md（过程与最终评价）
"""

import json
import os
import subprocess
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"
MAX_TURNS = 16

PLAYER_SYSTEM = """\
你在试玩一个中文文字冒险游戏《冬木手记》。你是玩家，不是评审也不是开发者。
你不知道攻略，也不了解 Fate 原作剧情，凭画面文字自然地玩：想说什么就说什么，想做什么就做什么。
不要刻意输入像指令一样的短语，用普通玩家会打的句子。

每回合你会看到上一回合的画面文本。只输出 JSON：
{"input": "你这条要输入的话", "feeling": "一两句此刻的真实感受：知道该干什么吗？人物像活人吗？剧情在推进吗？"}
看到「本章结束」或你认为已经通关/彻底卡死时，输出 {"input": "", "feeling": "最后一句感受"}。"""

REVIEW_SYSTEM = "你是交互叙事设计师。刚才这份记录是你作为玩家的实际游玩过程。用中文直接写，不写客套。"


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    proc = subprocess.Popen(
        ["node", "tools/opus_play_driver.cjs", "8767"], cwd=ROOT,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", bufsize=1)
    opening = json.loads(proc.stdout.readline())
    transcript = ["# Opus 玩家实测记录\n", "## 开局画面\n"]
    for b in opening["beats"]:
        transcript.append(f"- {b['who']}：{b['text']}")
    view = "\n".join(f"{b['who']}：{b['text']}" for b in opening["beats"])
    feelings = []
    for turn in range(1, MAX_TURNS + 1):
        user = f"第 {turn} 回合。当前画面：\n{view}\n\n请输出你的输入与感受 JSON。"
        raw = client.complete(PLAYER_SYSTEM, user, model="claude-opus-5-5", max_tokens=500)
        try:
            move = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        except ValueError:
            move = {"input": "继续", "feeling": "（解析失败）"}
        if not move.get("input"):
            feelings.append(move.get("feeling", ""))
            transcript.append(f"\n## 玩家结束\n感受：{move.get('feeling','')}")
            break
        proc.stdin.write(move["input"].replace("\n", "\\n") + "\n")
        proc.stdin.flush()
        state = json.loads(proc.stdout.readline())
        feelings.append(move.get("feeling", ""))
        transcript.append(f"\n## 第 {turn} 回合")
        transcript.append(f"玩家输入：{move['input']}")
        transcript.append(f"玩家感受：{move.get('feeling','')}")
        clock=state.get("worldTime")
        clock_text=f"；时间：{clock//60:02d}:{clock%60:02d}" if isinstance(clock,int) else ""
        transcript.append(f"（地点：{state['place']}；在场：{'、'.join(state['present'])}；回合类型：{state['diary']}{clock_text}）")
        if state["error"]:
            transcript.append(f"界面提示：{state['error']}")
        for b in state["beats"]:
            transcript.append(f"- {b['who']}：{b['text']}")
        view = "\n".join(f"{b['who']}：{b['text']}" for b in state["beats"])
        if state["error"]:
            view += f"\n（界面提示：{state['error']}）"
        print(f"turn {turn}: {move['input'][:40]} -> {state['diary']} err={state['error'][:30]}", file=sys.stderr)
        if state["ended"]:
            transcript.append("\n（本章结束）")
            break
    proc.stdin.write("__QUIT__\n")
    proc.stdin.flush()
    proc.wait(timeout=10)

    record = "\n".join(transcript)
    review = client.complete(
        REVIEW_SYSTEM,
        record + "\n\n# 请写\n1. 作为玩家的总体体验：最困惑的三个时刻，引用记录原文。\n"
        "2. 人物有没有自己的想法？剧情有没有形成情景？用记录作证。\n"
        "3. 你希望游戏往哪些方面改进：按对体验的影响排序，最多四条，每条写清楚期望的玩家体验是什么样。\n"
        "不要给技术方案，只写你要的体验。",
        model="claude-opus-5-5", max_tokens=8000)
    path = os.path.join(ROOT, "models", "opus_play_session.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(record + "\n\n---\n\n# Opus 玩家的改进期望\n\n" + review)
    print(f"written {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
