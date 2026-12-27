"""把 canon 的顺序变成**有真标签**的决策序列。

这里和 ``corpus.simulate_episode`` 的根本区别：标签不是任何策略的输出，
而是"作者在这一步写了哪一场"。做法是教师强制——按原作的线路与日次顺序走，
每一步把当场的 storylet 塞进候选集并强制施加它的效果，然后记下
``(状态, 候选, 作者的选择)``。

代价必须说清楚：
* canon 只有 163 场，三条线加起来约 170 个决策点。这够做**评测与微调**，
  不够从零训练——所以协议是"合成数据预训练 + 真标签微调"。
* 候选集用``条件通过的块 ∪ {标签}``，既贴近运行时，又保证标签一定在里面。
"""

from __future__ import annotations

import argparse

from . import corpus
from .features import D_CAND, D_ENT, D_GLOBAL
from .world import StateError, apply_effects, is_delta, validate_transition

ROUTES = ("Fate", "UBW", "HF")


def track_for(route: str, scenes: list[dict]) -> list[dict]:
    """一条线的观看顺序：共通的场面按日次在前，本线的场面接在后面。"""
    timeline = []
    for index, scene in enumerate(scenes):
        if scene.get("route") in ("shared", route):
            timeline.append((scene.get("day", 0), 0 if scene.get("route") == "shared" else 1,
                             index, scene))
    timeline.sort(key=lambda row: row[:3])
    return [row[3] for row in timeline]


def index_by_scene(library) -> dict:
    table = {}
    for storylet in library:
        if storylet.scene:
            table.setdefault(storylet.scene, []).append(storylet)
    return table


def _advance(state: dict, storylet) -> dict:
    """强制施加效果；写坏了就退回不带数值变化的那部分。"""
    try:
        new = apply_effects(state, storylet.effects)
        validate_transition(state, new)
        return new
    except StateError:
        safe = {k: v for k, v in storylet.effects.items() if not is_delta(v)}
        try:
            new = apply_effects(state, safe)
            validate_transition(state, new)
            return new
        except StateError:
            return state


def teacher_forced(route: str, scenes: list[dict], library) -> dict:
    by_scene = index_by_scene(library)
    state = dict(corpus.FATE_INITIAL)
    last_played, decisions, skipped, forced = {}, [], [], 0
    recent_beats, triples = [], []

    for clock, scene in enumerate(track_for(route, scenes)):
        state["clock"] = clock
        targets = by_scene.get(scene["id"])
        if not targets:
            skipped.append(scene["id"])
            continue
        target = targets[0]

        available = corpus.candidates(state, last_played, library)
        injected = False
        if target not in available:
            available.append(target)   # 保证标签在候选里；用 forced 统计有多少次
            forced += 1
            injected = True
        pick = available.index(target)

        decision = corpus.encode_decision(state, available, last_played, recent_beats)
        decision["y"] = pick
        decision["forced"] = injected
        decisions.append(decision)

        before = dict(state)
        state = _advance(state, target)
        # 更新网络要的是 (状态, 文本, 下一个状态)，这里顺手记下来
        triples.append((before, dict(state), target.text))
        last_played[target.id] = clock
        recent_beats.append(target)

    return {"route": route, "decisions": decisions, "skipped": skipped,
            "forced": forced, "final": state, "triples": triples}


def build_tracks(library, scenes: list[dict] | None = None) -> list[dict]:
    scenes = scenes if scenes is not None else __import__("narrative.canon",
                                                            fromlist=["parse_canon"]).parse_canon()
    return [teacher_forced(route, scenes, library) for route in ROUTES]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", default="data/canon_storylets.json")
    args = parser.parse_args()

    library = corpus.load_library(args.library)
    sourced = [s for s in library if s.scene]
    print(f"库 {len(library)} 条，其中 {len(sourced)} 条带 provenance")

    tracks = build_tracks(library)
    total = 0
    for track in tracks:
        sizes = [len(d["cands"]) for d in track["decisions"]]
        total += len(track["decisions"])
        print(f"\n{track['route']}: {len(track['decisions'])} 个真标签决策点，"
              f"跳过 {len(track['skipped'])} 场，强制入候选 {track['forced']} 次")
        if sizes:
            print(f"  平均候选 {sum(sizes) / len(sizes):.2f}，最大 {max(sizes)}")
    print(f"\n合计真标签决策点：{total}")


if __name__ == "__main__":
    main()
