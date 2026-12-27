"""一个可跑的故事世界、轨迹模拟器，以及"剧本文本 → 训练数据"的编译器。

世界：凌晨三点的便利店。甲=夜班店员，乙=丢了钥匙的客人，丙=电话里的店长。
三人都只有很粗的状态；真正的戏在于"谁知道什么"和"谁答应了谁"。

模拟器不是随机走，它有一个**真值策略**——这是本仓库里最需要坦白的一处：
用它生成的数据只能证明管线能跑，不能证明叙事好。真值策略刻意用了
``clock`` 与 ``tension`` 的交互（先绷紧、后放开），而手工规则拿不到这个交互，
所以网络才有可测的增量。
"""

from __future__ import annotations

import math
import random

from .features import DEFAULT, encode_decision
from .world import Storylet, apply_effects, validate_transition

# --------------------------------------------------------------------- 世界

WORLD = [
    Storylet("greet", "address", "小林抬起头：需要点什么吗？",
             requires={"A.pos": "counter", "B.pos": "front", "A.met.B": ("not", True)},
             effects={"A.met.B": True}, motive=2, tension=0.30, goal_tag="serve"),
    Storylet("explain", "inform", "客人说：钥匙掉在店里了。",
             requires={"A.met.B": True, "B.trust": (">=", 2),
                       "A.knows.key": ("not", True)},
             effects={"A.knows.key": True, "B.trust": ("+", 1), "A.goal": "help"},
             motive=3, tension=0.50, goal_tag="help"),
    Storylet("lie", "inform", "客人笑笑：我就是在等人。",
             requires={"A.met.B": True, "B.trust": ("<", 2),
                       "A.belief.lying": ("not", True)},
             effects={"A.belief.lying": True},
             motive=2, tension=0.65),
    Storylet("search_back", "search", "小林绕到货架后面，一格一格看过去。",
             requires={"A.knows.key": True, "A.pos": "counter"},
             effects={"A.pos": "back"}, motive=3, tension=0.40, goal_tag="help"),
    Storylet("ask_help", "search", "小林请客人一起找。",
             requires={"A.knows.key": True, "B.pos": "front"},
             effects={"A.pos": "back", "B.trust": ("+", 1)},
             motive=2, tension=0.55, goal_tag="help", cooldown=4),
    Storylet("find_key", "find", "钥匙卡在冰柜底下的缝里。",
             requires={"A.pos": "back", "world.key": "lost"},
             effects={"world.key": "found"}, motive=3, tension=0.55, goal_tag="help",
             cooldown=99),
    Storylet("c_call", "call", "店长打来电话，问门锁了没有。",
             requires={"clock": (">=", 4), "A.knows.c": ("not", True)},
             effects={"A.knows.c": True}, motive=1, tension=0.35),
    Storylet("c_cancel", "call", "店长说今晚回不来了。",
             requires={"A.knows.c": True, "C.goal": "wait"},
             effects={"C.goal": "done"}, motive=1, tension=0.45),
    Storylet("confront", "confront", "小林把话挑明：你刚才没说实话。",
             requires={"A.belief.lying": True},
             effects={"B.trust": ("-", 1)}, motive=2, tension=0.90, cooldown=3),
    Storylet("confess", "confess", "客人承认：钥匙是我自己弄丢的。",
             requires={"A.belief.lying": True, "B.trust": (">=", 1)},
             effects={"A.knows.key": True, "B.trust": ("+", 1), "B.goal": "cover"},
             motive=2, tension=0.85),
    Storylet("cover", "cover", "小林对着电话说：钥匙是我弄丢的。",
             requires={"A.knows.key": True, "B.trust": (">=", 2), "A.knows.c": True},
             effects={"C.goal": "done", "B.trust": ("+", 1), "A.goal": "leave"},
             motive=3, tension=0.70, goal_tag="help"),
    Storylet("apologize", "apologize", "小林为刚才的语气道歉。",
             requires={"B.trust": ("<=", 1), "B.pos": "front"},
             effects={"B.trust": ("+", 1)}, motive=1, tension=0.50, cooldown=2),
    Storylet("idle", "idle", "门口的风铃响了一下，没有别人进来。",
             requires={}, effects={}, motive=0, tension=0.10),
    Storylet("end_help", "end", "钥匙交回客人手里。她说了声谢谢。",
             requires={"world.key": "found"}, effects={}, motive=3, tension=0.50,
             ends=True, cooldown=99),
    Storylet("end_leave", "end", "小林关灯、锁门，走进凌晨的风里。",
             requires={"A.knows.c": True, "C.goal": "done"},
             effects={"A.goal": "leave"}, motive=2, tension=0.40,
             ends=True, cooldown=99),
    Storylet("end_cover", "end", "店长没再追问。两个人站在灯下，谁也没说话。",
             requires={"C.goal": "done", "B.trust": (">=", 3)}, effects={},
             motive=2, tension=0.55, ends=True, cooldown=99),
]

BY_ID = {s.id: s for s in WORLD}

# 同一个故事块的多种说法。模拟器每次随机挑一句。
#
# 为什么要这个：之前 2805 段文本只有 16 种取值，任何文本编码器在那里都无事可做，
# 所有跨世界实验都被这件事污染。有了多种说法，才谈得上"从措辞泛化到意义"，
# 也才能把"训练见过的说法"和"没见过的说法"分开评测。
PARAPHRASES = {
    "greet": ["小林抬眼看向门口：要点什么？",
              "柜台后面的人抬起头，问了一句需要什么。",
              "小林放下手里的抹布：想要点什么吗？",
              "“需要帮忙吗？”小林从柜台后探出半个身子。"],
    "explain": ["客人低声说，钥匙好像落在店里了。",
                "“我的钥匙可能掉在这儿了。”客人有点不好意思。",
                "客人翻遍了口袋，说钥匙大概是掉在店里的。",
                "她犹豫了一下，说自己的钥匙不见了，应该就在店里。"],
    "lie": ["客人含糊地笑：其实我在等人。",
            "“没事，我等人。”客人避开了视线。",
            "客人摆摆手，说只是随便看看。",
            "他笑了一下，说自己不着急，在等人。"],
    "search_back": ["小林走到货架后面，蹲下来一格格地查。",
                    "货架后头传来翻找的动静，小林在那边找。",
                    "小林绕进货架后，把最下面那层也拉开来看了。",
                    "他弯腰钻进货架之间，逐层扫过去。"],
    "ask_help": ["小林招呼客人一起过来找。",
                 "“您也帮着看看？”小林把客人叫了过来。",
                 "小林请她搭把手，两个人分头翻。",
                 "他招手让客人一起蹲下找。"],
    "find_key": ["钥匙卡在冰柜底下那道缝里，露出一角。",
                 "从冰柜底下摸出来一串钥匙。",
                 "冰柜和地面的缝隙里卡着那串钥匙。",
                 "钥匙掉进冰柜底下的缝，够了两下才夹出来。"],
    "c_call": ["店长打电话过来，问门锁上没有。",
               "手机响起来，是店长问收工了没有。",
               "电话那头是店长的声音，说别忘了锁门。",
               "店长在电话里交代锁门的事。"],
    "c_cancel": ["店长在电话里说，今晚回不来了。",
                 "“我今晚过不去了。”店长这么说。",
                 "电话里店长解释自己赶不回来。",
                 "店长说家里有事，今晚来不了。"],
    "confront": ["小林直接问：刚才那句话不是真的吧。",
                 "“您刚才没说实话。”小林把话点破。",
                 "小林站直了身子，说他不相信刚才那套说辞。",
                 "他忍不住挑明，说客人在绕圈子。"],
    "confess": ["客人终于承认，钥匙是自己弄丢的。",
                "“是我自己弄丢的。”客人低着头说。",
                "客人叹了口气，坦白钥匙是被自己弄丢的。",
                "沉默了几秒，客人说自己不小心把钥匙弄丢了。"],
    "cover": ["小林对着电话说，钥匙是他弄丢的。",
              "“钥匙是我丢的。”小林替客人顶了下来。",
              "小林把责任揽到自己身上，跟店长说是他弄丢的。",
              "他对着听筒承认是自己的疏忽。"],
    "apologize": ["小林为刚才的语气赔了个不是。",
                  "“刚才说话冲了点。”小林解释了一句。",
                  "小林放软声音，说刚才是他急了。",
                  "他低声道了个歉，说自己不该那么说话。"],
    "idle": ["门口的风铃响了一声，没有人进来。",
             "店里安静下来，只有冰柜在嗡嗡响。",
             "一阵风把门帘掀起又落下，街上没有人。",
             "收银机上的时间跳了一分钟，别的什么也没发生。"],
    "end_help": ["钥匙回到客人手里，她低声道了谢。",
                 "钥匙递过去，客人说了声谢谢。",
                 "东西物归原主，客人轻声道谢后离开。",
                 "客人接过钥匙，道了谢，推门走了。"],
    "end_leave": ["小林熄灯落锁，走进凌晨的风里。",
                  "灯灭了，卷帘门拉下来，街上只剩风。",
                  "他把最后一盏灯关掉，锁好门往回走。",
                  "店门在他身后合上，凌晨的街很空。"],
    "end_cover": ["店长没再多问。两个人站在灯下，谁都没开口。",
                  "电话挂断后，店里安静了很久。",
                  "事情就这么过去了，两个人谁也没提。",
                  "店长选择了不再追问，灯下只剩沉默。"],
}


def initial_state(rng: random.Random) -> dict:
    return {
        "clock": 0,
        "A.pos": "counter", "A.goal": "serve", "A.trust": 2,
        "B.pos": "front", "B.goal": "find", "B.trust": rng.randint(0, 3),
        "C.pos": "phone", "C.goal": "wait", "C.trust": 1,
        "A.knows.key": False, "A.belief.lying": False, "A.knows.c": False,
        "A.met.B": False,
        "world.key": "lost",
    }


def _valid_effects(state: dict, storylet: Storylet) -> bool:
    """把合法性检查前移到候选筛选——等价于"硬约束不过就不让它成为候选"。"""
    try:
        validate_transition(state, apply_effects(state, storylet.effects))
        return True
    except Exception:
        return False


def candidates(state: dict, last_played: dict, world=WORLD) -> list:
    clock = int(state.get("clock", 0))
    out = []
    for storylet in world:
        ok, _ = storylet.applicable(state, last_played, clock)
        if ok and _valid_effects(state, storylet):
            out.append(storylet)
    return out


# ----------------------------------------------------------------- 真值策略

def target_tension(clock: int) -> float:
    """这条曲线是生成器独有的；网络看不到它，只能从 clock 与 tension 自己拟合。"""
    if clock < 5:
        return 0.30
    if clock < 15:
        return 0.75
    return 0.35


def truth_scores(cands, state, last_played, recent_families, rng):
    clock = int(state.get("clock", 0))
    target = target_tension(clock)
    scores = []
    for s in cands:
        score = 1.0 * (s.motive / 3.0)
        if s.goal_tag and s.goal_tag == state.get("A.goal"):
            score += 2.0
        score += 1.6 * (1.0 - 2.0 * abs(s.tension - target))
        last = last_played.get(s.id)
        gap = clock - last if last is not None else clock + 4
        score += 0.8 * min(math.log1p(max(gap, 0)) / 3.0, 1.0)
        if s.family in recent_families[-2:]:
            score -= 0.6
        if s.family == "idle" and clock > 8:
            score -= 1.2
        if s.ends:
            # 收束要等张力落地，不然每一集都在第七拍结束，样本全是短轨迹
            score += 0.9 if clock >= 10 else -1.5
        scores.append(score + rng.gauss(0.0, 0.35))
    return scores


def simulate_episode(seed: int, world=WORLD, max_ticks: int = 28, initial=None,
                     schema=DEFAULT) -> dict:
    rng = random.Random(seed)
    state = (initial or initial_state)(rng)
    last_played, recent, events, decisions = {}, [], [], []
    recent_beats = []

    for tick in range(max_ticks):
        state["clock"] = tick
        cands = candidates(state, last_played, world)
        if not cands:  # 有 idle 兜底，理论上不该发生
            break
        scores = truth_scores(cands, state, last_played, recent, rng)
        pick = max(range(len(cands)), key=lambda i: scores[i])
        chosen = cands[pick]

        decision = encode_decision(state, cands, last_played, recent_beats, schema)
        decision["y"] = pick
        decisions.append(decision)

        options = PARAPHRASES.get(chosen.id) or [chosen.text]
        variant = rng.randrange(len(options))
        events.append({
            "clock": tick,
            "options": [s.id for s in cands],
            "chosen": chosen.id,
            "variant": variant,
            "text": options[variant],
            "state": {k: v for k, v in state.items() if k != "clock"},
        })

        state = apply_effects(state, chosen.effects)
        validate_transition(events[-1]["state"] | {"clock": tick}, state)
        last_played[chosen.id] = tick
        recent.append(chosen.family)
        recent_beats.append(chosen)
        if chosen.ends:
            break

    return {"decisions": decisions, "events": events, "final": state, "seed": seed}


def triples_of(episodes: list, entities=("A", "B", "C")) -> list:
    """模拟轨迹 → (事实, 下一事实, 文本)。下一拍的状态就是这一步的结果。"""
    from .facts import from_slots_state

    triples = []
    for episode in episodes:
        events = episode["events"]
        for index, event in enumerate(events):
            before_state = dict(event["state"], clock=event["clock"])
            if index + 1 < len(events):
                nxt = events[index + 1]
                after_state = dict(nxt["state"], clock=nxt["clock"])
            else:
                final = dict(episode.get("final") or {})
                after_state = dict(final, clock=final.get("clock", 0))
            triples.append((from_slots_state(before_state, list(entities)),
                            from_slots_state(after_state, list(entities)),
                            event["text"], int(event["clock"])))
    return triples


def apply_text(state: dict, text: str, updater, entities=("A", "B", "C")) -> dict:
    """用更新网络改写事实，并把时钟向前推一拍。

    clock 不进事实。这一步的时刻交给网络，返回值里的 clock 是网络给出的下一拍。
    """
    from .facts import from_slots_state, to_state

    clock = state["clock"]
    updated, new_clock = updater.apply(from_slots_state(state, list(entities)), text, clock)
    out = to_state(updated, state)
    out["clock"] = new_clock
    return out


def play_episode(updater, seed: int = 0, max_ticks: int = 28,
                 entities=("A", "B", "C")) -> dict:
    """和 ``simulate_episode`` 同一条选块策略，状态改由更新网络写。"""
    rng = random.Random(seed)
    state = initial_state(rng)
    last_played, recent, events = {}, [], []
    for _ in range(max_ticks):
        cands = candidates(state, last_played)
        if not cands:
            break
        scores = truth_scores(cands, state, last_played, recent, rng)
        chosen = cands[max(range(len(cands)), key=lambda i: scores[i])]
        when = int(state["clock"])
        before = {key: value for key, value in state.items() if key != "clock"}
        state = apply_text(state, chosen.text, updater, entities)
        events.append({"clock": when, "chosen": chosen.id, "text": chosen.text,
                       "state": before})
        last_played[chosen.id] = when
        recent.append(chosen.family)
        if chosen.ends:
            break
    return {"events": events, "final": state, "seed": seed}


def train_updater(train_episodes: list, val_episodes: list, entities=("A", "B", "C"),
                  epochs: int = 8, seed: int = 0):
    """在便利店轨迹上训练更新网络。文本是故事句，不是六个动词模板。"""
    from .textvec import TextVectorizer
    from .update import SHOP_ALIASES
    from .updater import Updater

    train_triples = triples_of(train_episodes, entities)
    val_triples = triples_of(val_episodes, entities)
    vector = TextVectorizer(dim=48, min_df=1).fit([triple[2] for triple in train_triples])
    return Updater.train(train_triples, aliases=SHOP_ALIASES, vectorizer=vector,
                         epochs=epochs, seed=seed, val_triples=val_triples)


def make_corpus(n: int, base_seed: int = 1000, world=WORLD, initial=None,
                schema=DEFAULT) -> list:
    episodes = []
    for index in range(n):
        seed = base_seed + index
        episode = simulate_episode(seed, world=world, initial=initial, schema=schema)
        episode["id"] = f"sim-{seed}"
        episodes.append(episode)
    return episodes


# ------------------------------------------------------------ 编译产物加载

FATE_INITIAL = {
    "clock": 0,
    "A.pos": "front", "A.goal": "serve", "A.trust": 3,
    "B.pos": "away", "B.goal": "wait", "B.trust": 1,
    "C.pos": "away", "C.goal": "wait", "C.trust": 1,
    "A.knows.key": False, "A.belief.lying": False, "A.knows.c": False,
    "world.key": "lost",
}


def fate_initial(rng: random.Random) -> dict:
    """原作改编：A=士郎在卫宫宅，B=凛、C=樱尚未接触，信任随机。"""
    state = dict(FATE_INITIAL)
    state["B.trust"] = rng.randint(0, 2)
    state["C.trust"] = rng.randint(0, 2)
    return state


def load_library(path: str, fallback: bool = True) -> list:
    """读编译器产出的 storylet 库。重复 id 只留第一条；缺兜底块就补一个 idle。"""
    import json

    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    library, seen = [], set()
    for raw in payload["storylets"]:
        if raw["id"] in seen:
            continue
        seen.add(raw["id"])
        to_tuple = lambda mapping: {k: (tuple(v) if isinstance(v, list) else v)
                                    for k, v in mapping.items()}
        library.append(Storylet(
            id=raw["id"], family=raw["family"], text=raw.get("text", ""),
            requires=to_tuple(raw.get("requires", {})),
            effects=to_tuple(raw.get("effects", {})),
            motive=int(raw.get("motive", 1)), tension=float(raw.get("tension", 0.3)),
            goal_tag=raw.get("goal_tag", ""), cooldown=int(raw.get("cooldown", 1)),
            ends=bool(raw.get("ends", False)), scene=raw.get("scene") or ""))
    if fallback and not any(s.family == "idle" for s in library):
        library.append(Storylet("fallback_idle", "idle", "时间在无人处过去。",
                                requires={}, effects={}, motive=0, tension=0.10))
    return library


# --------------------------------------------------------------- 文本编译器

def parse_transcript(text: str) -> list:
    """极简剧本解析：``【说话人】台词`` 是 beat，``-- `` 开头是注释/指令。"""
    beats = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("--"):
            continue
        if line.startswith("【") and "】" in line:
            who, _, said = line[1:].partition("】")
            beats.append({"who": who, "text": said.strip()})
        else:
            beats.append({"who": "", "text": line})
    return beats


def _overlap(a: str, b: str) -> int:
    return len({ch for ch in a if ch.strip()} & {ch for ch in b if ch.strip()})


def compile_transcript(text: str, world=WORLD, min_overlap: int = 4,
                       max_ticks: int = 40) -> dict:
    """把剧本强制对齐到 storylet 库，产出 (状态, 候选, 选择) 轨迹。

    这是**教师强制**而不是自由模拟：每个 beat 按字面重叠度匹配到最像的 storylet。
    真实项目里第一步应该是用 LLM 先归纳出 storylet 库，再做这一步对齐；
    FSN 这种自研引擎没有可解析的脚本文件，可用输入是选项清单与文本转录。
    """
    beats = parse_transcript(text)
    state = initial_state(random.Random(0))
    last_played, recent, events, decisions = {}, [], [], []
    recent_beats = []
    hits = misses = 0

    for tick, beat in enumerate(beats[:max_ticks]):
        state["clock"] = tick
        cands = candidates(state, last_played, world)
        if not cands:
            break
        best, best_score = None, 0
        for s in cands:
            score = _overlap(beat["text"], s.text)
            if beat["who"] and beat["who"] in s.text:
                score += 2
            if score > best_score:
                best, best_score = s, score
        if best is None or best_score < min_overlap:
            misses += 1
            continue
        pick = cands.index(best)
        decision = encode_decision(state, cands, last_played, recent_beats)
        decision["y"] = pick
        decisions.append(decision)
        hits += 1
        events.append({"clock": tick, "options": [s.id for s in cands],
                       "chosen": best.id, "text": beat["text"]})
        state = apply_effects(state, best.effects)
        last_played[best.id] = tick
        recent.append(best.family)
        recent_beats.append(best)
        if best.ends:
            break

    return {"decisions": decisions, "events": events, "final": state,
            "hits": hits, "misses": misses}
