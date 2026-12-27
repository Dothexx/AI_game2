"""第二版：让 Opus 基于第一版评审与核对结论，产出可落地的改进方案（含游戏设计）。"""
import sys
from pathlib import Path

sys.path.insert(0, r"D:\AI_game2")
from narrative.llm import Client, load_env

ROOT = Path(r"D:\AI_game2")
OUT = ROOT / "ember_inn" / "_review"

SYSTEM = (
    "你是资深游戏工程师兼游戏设计师。你会拿到《余烬驿站》第一版评审意见，以及另一位工程师"
    "逐条核对后的结论（【实】确证缺陷 /【误】误判 /【设】设计取舍）。请据此产出一份可直接落地的"
    "改进方案：\n"
    "1) 只针对【实】的条目给出具体修复方案（改哪个函数、怎么改、注意什么），不要重复评审原文。\n"
    "2) 【误】的条目跳过；【设】的条目若你认为值得做，给出克制的方案，否则不动。\n"
    "3) 额外给出 3-6 条游戏设计层面的改进（目标感、经济张力、关系与结局、内容深度、反馈节奏），"
    "要求贴合现有机制、可落地、不过度设计。\n"
    "4) 按优先级排序，标注每条对应第一版编号（如 E1/S2/U3）。用中文 markdown。"
)


def main():
    client = Client(env=load_env(str(ROOT / ".env")), timeout=220)
    review = (OUT / "opus_review_v1.md").read_text(encoding="utf-8")
    verify = (OUT / "verification_v1.md").read_text(encoding="utf-8")
    user = (f"第一版评审：\n{review}\n\n核对结论：\n{verify}\n\n"
            "请产出第二版改进方案。控制篇幅，聚焦可落地，不要泛泛而谈。")
    text = client.stream(SYSTEM, user, model="claude-opus-5-5", max_tokens=12000, timeout=210)
    text = text.replace(client.key, "***")
    (OUT / "opus_plan_v2.md").write_text(text, encoding="utf-8")
    print(f"plan chars={len(text)}", flush=True)


if __name__ == "__main__":
    main()
