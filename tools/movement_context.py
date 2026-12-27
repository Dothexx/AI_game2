"""Paired counterfactual benchmark: who arrived where, given identical final text?
Run python -m tools.movement_context. No game weights are overwritten.
"""
import json
from itertools import product
from pathlib import Path

import numpy as np

from narrative.fate_beat import apply_changes
from tools.fate_movement_eval import evaluate, rebuild
from tools.movement_opus import DEST
from tools.train_movement_pair import fit, PEOPLE, PLACES
from narrative.journey import resolve
from narrative.facts import REL_ID

# Entire wording families are exclusive to each split.
SCRIPTS={
    "train":[("{actor}准备独自前往{place}。","路上静悄悄的。","她已经抵达。"),
             ("目的地是{place}，{actor}接下了差事。","雨渐渐停了。","她走到了约好的地方。"),
             ("{actor}打算去{place}。","她看了眼表。","她取消行程，留在原地。")],
    "validation":[("{actor}领到了去{place}的任务。","半晌过去了。","她终于抵达目的地。")],
    "test":[("约定在{place}碰头，只有{actor}准备赴约。","暮色逐渐变深。","她到了。"),
            ("{actor}接过写着{place}的纸条，准备亲自跑一趟。","街灯亮起来。","她推开了目的地的大门。"),
            ("{actor}本来想去{place}。","一阵铃声响起。","她没有动身。")]
}
ACTORS={"saber":"Saber","rin":"凛"}
DESTINATIONS={"church":"教会","riverside":"河岸","forest":"森林"}


def cases(split):
    initial=json.loads(Path("data/fate_probe.json").read_text(encoding="utf8"))["initial"]
    chains=[]
    for number,script in enumerate(SCRIPTS[split]):
        hold=number==2
        for (actor,name),(dest,place) in product(ACTORS.items(),DESTINATIONS.items()):
            state=initial
            rows=[]
            for i,line in enumerate(script):
                text=line.format(actor=name,place=place)
                target={actor:{"place":dest}} if i==2 and not hold else {}
                after=apply_changes(state,target)
                rows.append(dict(before=state,after=after,text=text,turn=0))
                state=after
            chains.append(rows)
    return chains


def with_history(chains):
    for chain in chains:
        for i,row in enumerate(chain):
            yield dict(row,history=[b["text"] for b in chain[max(0,i-3):i]])


class PendingJourneyReader:
    def __init__(self,net):
        self.net=net

    def apply(self,state,text,clock,history):
        resolved=resolve(history,text,PEOPLE,PLACES)
        if resolved is None:
            return self.net.apply(state,text,clock)
        who,place=resolved
        result=state.copy()
        result.facts=[f for f in result.facts if not(result.slots[f[0]]==who and f[1]==REL_ID["at"])]
        result.add(who,"at",place,1,obj_kind="place")
        return result.canonical(),clock+1


def blind_cases():
    source=json.loads(Path("data/fate_pending_journeys.json").read_text(encoding="utf8"))
    cases=[]
    for s in source["scenes"]:
        state=json.loads(Path("data/fate_probe.json").read_text(encoding="utf8"))["initial"]
        state["people"]["rin"]["place"]="school_gate"
        rows=[]
        for beat in s["beats"]:
            after=apply_changes(state,{w:{"place":d} for w,d in beat["changes"].items()})
            rows.append(dict(turn=0,text=beat["text"],before=state,after=after))
            state=after
        cases.append(rows)
    return cases


def main():
    old=rebuild()
    keys=sorted(old)
    fresh=[json.loads(p.read_text(encoding="utf8")) for p in sorted(DEST.glob("[0-9][0-9].json"))]
    def fresh_split(split):
        return [x["rows"] for x in fresh if x["split"]==split]
    train=[old[k] for k in keys[:-2]]+fresh_split("train")+cases("train")
    val=[old[keys[-2]]]+fresh_split("validation")+cases("validation")
    tests={"paired":cases("test"),"opus":fresh_split("test"),"historical":[old[keys[-1]]]}
    tests["opus_new"]=blind_cases()
    dest=Path("models/fate_movement_context")
    dest.mkdir(exist_ok=True)
    report={}
    for context in (False,True):
        name="history3" if context else "single"
        model=fit(list(with_history(train)),context=context)
        best=[]
        for t in (.35,.5,.65,.8,.9,.97):
            model.threshold=t
            score=evaluate(model,val,context=context)
            best.append((score["correct_moves"]-2*score["false_moves"],t))
        model.threshold=max(best)[1]
        report[name]={"threshold":model.threshold,**{k:evaluate(model,v,context=context) for k,v in tests.items()}}
        if not context:
            reader=PendingJourneyReader(model)
            report["pending_plus_single"]={k:evaluate(reader,v,context=True) for k,v in tests.items()}
        if context:
            report[name]["paired_without_history"]=evaluate_masked(model,tests["paired"])
        np.savez(dest/(name+".npz"),a=model.a,b=model.b,threshold=model.threshold)
    (dest/"eval.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report,indent=2))


def evaluate_masked(model,chains):
    class Masked:
        def apply(self,state,text,clock):
            return model.apply(state,text,clock,[])
    return evaluate(Masked(),chains)


if __name__=="__main__":
    main()
