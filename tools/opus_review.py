"""分路调用 Opus 评审余烬驿站：每路聚焦一个子系统，小 prompt 避开代理思考耗尽预算的问题。"""
import sys
from pathlib import Path

sys.path.insert(0, r"D:\AI_game2")
from narrative.llm import Client, load_env

ROOT = Path(r"D:\AI_game2")
INN = ROOT / "ember_inn"
OUT = INN / "_review"
OUT.mkdir(exist_ok=True)

SYSTEM = (
    "你是资深游戏工程师兼独立游戏评审人。你会拿到《余烬驿站》（本地单人酒馆经营+冒险公会游戏）"
    "某个子系统的源码。请以玩家和工程师双视角，只报告能从源码确证的真实问题，"
    "每条给【级别 P0/P1/P2】【定位 函数/行】【现象】【根因】【影响】，并区分真实缺陷与设计取舍。"
    "不要臆测未给出的代码。用中文 markdown，最后给优先级清单。"
)

TRACKS = [
    ("engine", ["engine.py"], 16000,
     "这是核心结算引擎（交易/委托/队伍/失踪罹难/关系/目标分解/帮忙）。重点查：状态一致性、"
     "边界与崩溃、委托交期与风险、目标分解是否会产出办不到的死任务、数值与回报设计。"),
    ("server", ["server.py"], 16000,
     "这是 HTTP 服务与意图解析（本地正则+LLM 双解析、多动作执行与回滚、降级）。重点查："
     "回滚后对象绑定、异常处理、双解析器语义不一致、业务逻辑漏进传输层、LLM 调用成本。"),
    ("social", ["social.py"], 6000,
     "这是村民与传闻系统。重点查：传闻真假与查证一致性、来客节奏、性格化信息门槛。"),
    ("ui", ["app.js", "index.html", "style.css"], 10000,
     "这是前端 SPA。重点查：玩家上手与反馈、耐心/期限/回报是否可见、打烊与回执体验、"
     "UI 渲染与状态同步、响应式、内容深度与关系出口。"),
]


def main():
    client = Client(env=load_env(str(ROOT / ".env")), timeout=260)
    merged = ["# Opus 第一版评审（玩家+工程师双视角，分路汇总）\n"]
    for name, files, budget, focus in TRACKS:
        cached = OUT / f"opus_v1_{name}.md"
        if cached.exists() and cached.read_text(encoding="utf-8").strip():
            text = cached.read_text(encoding="utf-8")
        else:
            code = "".join(f"\n===== {f} =====\n" + (INN / f).read_text(encoding="utf-8") for f in files)
            user = f"评审焦点：{focus}\n\n源码：\n{code}\n请出具评审意见。"
            text = client.stream(SYSTEM, user, model="claude-opus-5-5", max_tokens=budget, timeout=250)
            text = text.replace(client.key, "***")
            cached.write_text(text, encoding="utf-8")
        merged.append(f"\n---\n\n## 子系统：{name}\n\n{text}\n")
        print(f"{name}: chars={len(text)}", flush=True)
    (OUT / "opus_review_v1.md").write_text("".join(merged), encoding="utf-8")
    print("merged saved", flush=True)


if __name__ == "__main__":
    main()
