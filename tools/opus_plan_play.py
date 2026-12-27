"""请 Opus 审「把更新网络接进便利店这一局」的合同。只写文件。"""

import os
import sys

from narrative.llm import Client, load_env

ROOT = r"D:\AI_game2"

PROMPT = """\
# 任务

审下面这份合同。要改的只有写错的那几条，改完的句子必须还能直接写进现有代码。
不要建议换编码器、不要建议标 interlude、不要建议模型直接出事实三元组。

# 现在差在哪

游戏循环在 `corpus.simulate_episode`：选中 storylet 之后执行手写 `effects`，改的是扁平字典（`A.pos` / `A.knows.key` / `B.trust`）。路由器的 `requires` 也读这本字典。

更新网络吃的是 `FactSet`，只在测试和 `Updater.apply` 里被调用。`from_slots_state` 有去路，没有回路。`B.pending` 根本不是关系，所以网络不可能把它写出来，而 explain/lie 的条件正是它。

候选生成要求主体和对象都出现在句里。便利店的金标经常不满足：
「客人说：钥匙掉在店里了」要新增 A.knows.key、把 A.goal 改成 help。句里没有小林，也没有 help。这条 add 进不了候选，网络学到的是「这句不改图」。

已有的 `Updater.read` 只把句子收成 give/take/meet/betray/heal/promise。便利店的效果不是这 6 个动词。这条预处理不进游戏循环。

# 合同

1. 候选改成一条规则，训练和 `apply` 共用。主体是状态里全部 entity；`has` 再加 `<world>`。`at` 的对象是地点表里的全部地点，`goal` 的对象是目标词表。对象类型是 entity 的关系（trust/met/hostile/...）对象是其他 entity。knows/believes/has/seeks 的对象仍必须在句里出现。句里没出现的那一端，方向头走第 0 列。
2. 删掉 `B.pending`。招呼的效果改成 `A.met.B`，explain/lie 改为要求这条 met，不再用 pending 做闩。`from_slots_state` 读 `X.met.Y`，新的 `to_state` 把它写回去。
3. `to_state` 只写事实层能表达的键：pos、goal、对第一个实体的 trust、knows、belief、met、world.key、world.chapter、world.present。clock 仍由循环自己加。事实里没有的 knows/met 就不写这个键（条件里的 `("not", True)` 把缺失当成不成立）。
4. 新入口 `corpus.apply_text(state, text, updater)` 和 `corpus.play_episode(updater)`。选块仍用现有的 `candidates` + `truth_scores`。状态只由 `updater.apply` 写回。`simulate_episode` 继续用手写效果造训练数据。
5. 用便利店轨迹训练，别名表用现成的 `SHOP_ALIASES`，文本就是故事句。留出若干集做 teacher-forcing：同一句、同一个起始状态，比对手写效果投影后的键。

# 请回答

- 第 1 条的主体/对象划分有没有放错关系。
- pending 改成 met 会不会让 explain 在没打过招呼时也能触发。若会，给出仍只使用已有关系的 requires。
- `to_state` 把「没有 trust 事实」写成 0，会不会把「键不存在」和「信任为 0」混成一件事。若会，写出 trust 该怎么回写。
- 函数签名若要改，只写改动的那一个。
"""


def main():
    client = Client(env=load_env(os.path.join(ROOT, ".env")), timeout=300)
    text = client.complete(
        "你是做交互叙事系统的实现者。只改合同里写错的条款，用中文，不写客套。",
        PROMPT, model="claude-opus-5-5", max_tokens=2500)
    path = os.path.join(ROOT, "models", "opus_plan_play.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"written {len(text)} chars", file=sys.stderr)


if __name__ == "__main__":
    main()
