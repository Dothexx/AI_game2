"""Rebuild historical Fate annotations, train on separate chains and evaluate movement.
Run from the project root: python -m tools.fate_movement_eval
"""
import json
from collections import defaultdict, Counter
from pathlib import Path

from narrative import fate_state
from narrative.fate_beat import apply_changes
from narrative.textvec import TextVectorizer
from narrative.updater import Updater
from tools.train_fate_updater import ALIASES

DATA = Path("data")
MODELS = Path("models")


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]


def identity(row):
    return (row["text"], json.dumps(row["before"], sort_keys=True, ensure_ascii=False))


def rebuild():
    labels = {identity(r): r for r in records(DATA/"fate_relabeled_all.jsonl")}
    chains = defaultdict(list)
    seen = set()
    for path in sorted(DATA.glob("fate_turns*.jsonl")):
        for raw in records(path):
            key = identity(raw)
            if key in labels:
                seen.add(key)
            rows = chains[f"{path.stem}:{raw.get('chain', 0)}"]
            row = labels.get(key, raw)
            before = rows[-1]["after"] if rows else raw["before"]
            rows.append(dict(row, label_source="relabel" if key in labels else "director", chain=f"{path.stem}:{raw.get('chain', 0)}", before=before,
                             after=apply_changes(before, row["people"])))
    if seen != set(labels):
        raise ValueError("Orphaned annotations")
    return chains


def triples(rows):
    return [(fate_state.from_demo(r["before"]), fate_state.from_demo(r["after"]),
             r["text"], r["before"]["tick"]) for r in rows]


def positions(fs):
    from narrative.facts import REL_ID
    places = defaultdict(set)
    for subject, rel, obj, _ in fs.facts:
        if rel == REL_ID["at"]:
            places[fs.slots[subject]].add(fs.slots[obj])
    return places


class GameTravelRule:
    """Run the existing player-command travel parser on the same beat texts."""
    def __init__(self,rows):
        import subprocess
        source=Path("fate_demo/game.js").read_text(encoding="utf8")
        runner=source+"""
const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(rows.map(text=>travelOrder({present:['saber']},text))));
"""
        texts=sorted({r["text"] for r in rows})
        result=subprocess.run(["node","-e",runner],input=json.dumps(texts),capture_output=True,
                              text=True,encoding="utf8",check=True)
        self.orders=dict(zip(texts,json.loads(result.stdout)))

    def apply(self,state,text,clock):
        order=self.orders[text]
        if not order:
            return state, clock+1
        from narrative.facts import REL_ID
        out=state.copy()
        current=positions(state)
        for who in order["ids"]:
            if who=="saber" and current[who]!=current["shirou"]:
                continue
            out.facts=[f for f in out.facts if not (out.slots[f[0]]==who and f[1]==REL_ID["at"])]
            out.add(who,"at",order["place"],1,obj_kind="place")
        return out.canonical(),clock+1


def evaluate(net, chains, context=False):
    metrics = Counter()
    for chain in chains:
        rolled = fate_state.from_demo(chain[0]["before"])
        for i,r in enumerate(chain):
            old = fate_state.from_demo(r["before"])
            if i == 0 or chain[i-1]["turn"] != r["turn"]:
                rolled = old
            past = ([b["text"] for b in chain[max(0,i-3):i]],) if context else ()
            pred = net.apply(old,r["text"],r["before"]["tick"],*past)[0] if net else old
            rolled = net.apply(rolled,r["text"],r["before"]["tick"],*past)[0] if net else rolled
            gold = positions(fate_state.from_demo(r["after"]))
            prev, actual = positions(old), positions(pred)
            for who in r["before"]["people"]:
                if prev[who] != gold[who]:
                    metrics["moves"] += 1
                    metrics["correct_moves"] += actual[who] == gold[who]
                else:
                    metrics["stay"] += 1
                    metrics["false_moves"] += actual[who] != gold[who]
            if i+1 == len(chain) or chain[i+1]["turn"] != r["turn"]:
                metrics["turns"] += 1
                metrics["all_correct"] += positions(rolled) == gold
    return {k:metrics[k] for k in ("correct_moves","moves","false_moves","stay","all_correct","turns")}


def probes():
    import copy
    state = json.loads((DATA/"fate_probe.json").read_text(encoding="utf8"))["initial"]
    state["people"]["rin"]["place"] = "school_gate"
    cases = []
    for text, moved in [
        ("士郎和 Saber 离开仓库，一同抵达教会，凛留在学校。", ["shirou","saber"]),
        ("士郎独自抵达教会，Saber 继续守着仓库。", ["shirou"]),
        ("士郎问 Saber 要不要去教会，两个人还在仓库等答复。", []),
        ("士郎改变主意取消行程，和 Saber 留在仓库。", [])]:
        before = copy.deepcopy(state)
        changes = {who:{"place":"church"} for who in moved}
        cases.append([dict(before=before,after=apply_changes(before,changes),text=text,turn=0)])
    return cases


def main():
    chains = rebuild()
    flat = [r for chain in chains.values() for r in chain]
    (DATA/"fate_movement_chains.jsonl").write_text(
        "".join(json.dumps(r,ensure_ascii=False)+"\n" for r in flat),encoding="utf8")
    keys = sorted(chains)
    train_keys,val_key,test_key = keys[:-2],keys[-2],keys[-1]
    train = [r for k in train_keys for r in chains[k]]
    vector = TextVectorizer(dim=48,min_df=1).fit([r["text"] for r in train])
    net = Updater.train(triples(train),aliases=ALIASES,vectorizer=vector,epochs=12,
                        seed=0,val_triples=triples(chains[val_key]))
    net.vectorizer=vector
    dest=MODELS/"fate_updater_movement_pilot"
    net.save(str(dest))
    report={"split":{"train":train_keys,"validation":val_key,"test":test_key},
            "chain_sizes":{k:len(v) for k,v in chains.items()},"results":{}}
    for name in ["keep","game_travel_rule","fate_updater","fate_updater_v2","fate_updater_v3",dest.name]:
        if name=="game_travel_rule":
            model=GameTravelRule(chains[test_key]+[r for case in probes() for r in case])
        else:
            model=None if name=="keep" else Updater.load(str(MODELS/name))
        report["results"][name]={"chain":evaluate(model,[chains[test_key]]),
                                 "contrast":evaluate(model,probes())}
    report["notes"]="Original checkpoint training exposure unknown. Only the new pilot uses this split. Historical labels replayed on corrected positions."
    (dest/"movement_eval.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
