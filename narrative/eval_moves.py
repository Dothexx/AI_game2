"""地点写入的验收。

写错目的地同时算一次误移动和一次漏移动。精确率是正确移动除以
正确移动加误移动。一次都没写时精确率记 0，不能靠沉默通过。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from narrative import fate_state, update
from narrative.updater import Updater

ROOT = Path(__file__).resolve().parents[1]
PROBES = ROOT / "data" / "probes" / "move_probes.jsonl"
MARGINS = (0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0)
CHURCH_COMMANDS = ("去教会", "回到仓库", "和Saber一起去教会", "问Saber要不要去河岸")


def rates(correct: int, false: int, missed: int) -> dict:
    return {
        "correct": correct,
        "false": false,
        "missed": missed,
        "precision": correct / (correct + false) if correct + false else 0.0,
        "recall": correct / (correct + missed) if correct + missed else 1.0,
    }


def score_places(before: dict, gold: dict, pred: dict) -> dict:
    """三份地点表都是人物 id 到地点 id。"""
    correct = false = missed = stay = 0
    people = before["people"] if "people" in before else before
    gold_people = gold["people"] if "people" in gold else gold
    pred_people = pred["people"] if "people" in pred else pred
    for who, old in people.items():
        old_place = old["place"] if isinstance(old, dict) else old
        gold_place = gold_people[who]["place"] if isinstance(gold_people[who], dict) else gold_people[who]
        pred_place = pred_people[who]["place"] if isinstance(pred_people[who], dict) else pred_people[who]
        if gold_place != old_place:
            if pred_place == gold_place:
                correct += 1
            else:
                missed += 1
                if pred_place != old_place:
                    false += 1
        else:
            stay += 1
            if pred_place != old_place:
                false += 1
    out = rates(correct, false, missed)
    out["stay"] = stay
    return out


def add_scores(total: dict, one: dict) -> None:
    for key in ("correct", "false", "missed", "stay"):
        total[key] = total.get(key, 0) + one[key]


def finish(total: dict) -> dict:
    total.update(rates(total["correct"], total["false"], total["missed"]))
    return total


def proposed_moves(net: Updater, before: dict, text: str) -> dict:
    """每人至多一条新地点，以及它的分数。地点只由这条新增决定。"""
    update.use_vectorizer(net.vectorizer)
    state = fate_state.from_demo(before)
    clock = int(before.get("tick") or 0)
    sample = update.sample_from_step(
        state, state.copy(), text, net.tables, net.aliases, net.relations, net.closed, clock=clock)
    out = update.forward(net.params, update._pad([sample]))
    logits = out["logits_add"]
    names = sample["names"]
    best = {}
    for row, (sub, rel, obj) in enumerate(sample["cands"]):
        if update.RELATIONS[rel] != "at" or names[sub] not in before["people"]:
            continue
        score = float(logits[row])
        if names[sub] not in best or score > best[names[sub]][0]:
            best[names[sub]] = (score, names[obj])
    return best


def places_at_margin(before: dict, proposed: dict, margin: float) -> dict:
    places = {who: fields["place"] for who, fields in before["people"].items()}
    for who, (score, place) in proposed.items():
        if score > margin:
            places[who] = place
    return places


def score_proposed(rows: list, proposals: list, margin: float) -> dict:
    total = {"correct": 0, "false": 0, "missed": 0, "stay": 0}
    for row, proposed in zip(rows, proposals):
        pred = places_at_margin(row["before"], proposed, margin)
        gold = {who: fields["place"] for who, fields in row["after"]["people"].items()}
        old = {who: fields["place"] for who, fields in row["before"]["people"].items()}
        add_scores(total, score_places(old, gold, pred))
    return finish(total)


def select_margin(net: Updater, rows: list) -> dict:
    """在精确率不低于 0.95 的阈值里，留正确移动最多的那个。"""
    proposals = [proposed_moves(net, row["before"], row["text"]) for row in rows]
    best = None
    for margin in MARGINS:
        stats = score_proposed(rows, proposals, margin)
        eligible = stats["precision"] >= 0.95
        rank = (int(eligible), stats["correct"], stats["precision"], -margin)
        if best is None or rank > best[0]:
            best = (rank, {"margin": margin, **stats, "eligible": eligible})
    return best[1]


def predict(net: Updater, before: dict, text: str) -> dict:
    """走正式的 apply，返回带 people 的前端状态。"""
    clock = int(before.get("tick") or 0)
    state = fate_state.from_demo(before)
    after, _ = net.apply(state, text, clock)
    return fate_state.to_demo(after, before)


def score_rows(net: Updater, rows: list, margin: float | None = None) -> dict:
    saved = net.params.get("move_margin")
    if margin is not None:
        net.params["move_margin"] = margin
    total = {"correct": 0, "false": 0, "missed": 0, "stay": 0}
    try:
        for row in rows:
            pred = predict(net, row["before"], row["text"])
            add_scores(total, score_places(row["before"], row["after"], pred))
    finally:
        if margin is not None:
            if saved is None:
                net.params.pop("move_margin", None)
            else:
                net.params["move_margin"] = saved
    return finish(total)


def load_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def probe_rows() -> list:
    return load_jsonl(PROBES)


def probe_exact(net: Updater) -> list:
    """每句返回预测地点。调用方要求与 expect 全同。"""
    saved = net.params.get("move_margin")
    out = []
    for row in probe_rows():
        pred = predict(net, row["before"], row["text"])
        got = {who: fields["place"] for who, fields in pred["people"].items()}
        out.append({"id": row["id"], "ok": got == row["expect"], "got": got})
    if saved is None:
        net.params.pop("move_margin", None)
    return out


def church_rows() -> list:
    """用手写块跑固定指令，每句旁白的前后地点就是这一拍的金标。"""
    script = r"""
const fs = require('fs');
const vm = require('vm');
const context = {console, structuredClone};
vm.createContext(context);
vm.runInContext(fs.readFileSync('fate_demo/game.js', 'utf8'), context);
vm.runInContext(fs.readFileSync('fate_demo/chapter.js', 'utf8'), context);
let state = context.chapterStart();
const commands = %s;
const rows = [];
function slim(graph) {
  return {
    tick: graph.tick, chapter: graph.chapter, place: graph.place,
    people: graph.people, contract: !!graph.contract,
    events: graph.events || [], knowledge: graph.knowledge || {},
    promise: graph.promise || null
  };
}
for (const text of commands) {
  const start = state.log.length;
  state = context.chapterTurn(state, text);
  for (let i = start; i < state.log.length; i++) {
    const line = state.log[i];
    const prev = i === 0 ? line.graph : state.log[i - 1].graph;
    rows.push({text: line.text, before: slim(prev), after: slim(line.graph)});
  }
}
process.stdout.write(JSON.stringify(rows));
""" % json.dumps(list(CHURCH_COMMANDS), ensure_ascii=False)
    result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def opus_rows() -> list:
    rows = []
    for path in sorted((ROOT / "data" / "movement_opus").glob("[0-9][0-9].json")):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            rows.append({"text": row["text"], "before": row["before"], "after": row["after"]})
    return rows
