"""A position-only candidate scorer. Evaluate on entire held-out movement scenes."""
import json
import re
from pathlib import Path

import numpy as np

from narrative import fate_state
from narrative.facts import REL_ID
from narrative.features import text_signature
from narrative.updater import Updater
from tools.fate_movement_eval import GameTravelRule, evaluate, positions, rebuild
from tools.movement_opus import DEST

PEOPLE = {"shirou":["士郎","卫宫士郎"],"saber":["Saber","saber","剑士","阿尔托莉雅"],
          "rin":["凛","远坂"],"kotomine":["绮礼","神父","言峰"],"lancer":["枪兵","Lancer","库丘林"]}
PLACES = {"church":["教会","教堂"],"school_gate":["校门","学校","学园"],"riverside":["河岸","河边"],
          "warehouse":["仓库"],"shirou_house":["卫宫宅","士郎家"],"shopping_street":["商店街"],
          "forest":["森林"],"outside":["城外"],"cavern":["空洞"],"night_town":["街头","街上"]}
CUES = [r"走进|抵达|到达|踏入|来到|赶到|站在|走到|推开|站定|已经到",
        r"询问|要不要|是否|怎么走|要去|打算|准备|决定|如果|等到",
        r"不去|留下|留在|守住|看住|没动|没有离开|取消",
        r"并肩|两人|一同|一起|跟随|跟上",r"独自|一个人|单独",
        r"回到|返回",r"离开|出发|动身|前往|走向"]
MODEL=Path("models/fate_movement_pair")


def mentions(text,aliases):
    return any(a.lower() in text.lower() for a in aliases)


def features(text,who,dest,current,history=None):
    pieces=re.split(r"[，。；！？、]",text)
    people=[p for p in pieces if mentions(p,PEOPLE[who])]
    places=[p for p in pieces if mentions(p,PLACES[dest])]
    both=[p for p in people if p in places]
    colocated=[x for x in PEOPLE if x!=who and current.get(x)==current.get(who)]
    companion=any(mentions(text,PEOPLE[x]) for x in colocated)
    f=[bool(people),bool(places),bool(both),companion,who=="shirou",who=="saber",
       any(mentions(text,PLACES[p]) for p in current.get(who,set()) if p in PLACES)]
    for part in [text,"，".join(places),"，".join(people),"，".join(both)]:
        f.extend(bool(re.search(pattern,part)) for pattern in CUES)
    f+=text_signature(text,24)
    if history is not None:
        for lag in (1,2,3):
            last=history[-lag] if len(history)>=lag else ""
            actor=mentions(last,PEOPLE[who])
            place=mentions(last,PLACES[dest])
            f.extend([actor,place,actor and place])
    return f


class PairNet:
    def __init__(self,a,b,threshold):
        self.a,self.b,self.threshold=a,b,threshold

    def probabilities(self,x):
        hidden=np.tanh(np.c_[x,np.ones(len(x))]@self.a)
        return 1/(1+np.exp(-np.clip(np.c_[hidden,np.ones(len(x))]@self.b,-40,40)))

    def apply(self,state,text,clock,history=None):
        current=positions(state)
        keys=[(who,d) for who in current if who in PEOPLE for d in PLACES if d not in current[who]]
        if not keys:
            return state,clock+1
        probs=self.probabilities(np.array([features(text,w,d,current,history) for w,d in keys]))
        out=state.copy()
        winners={}
        for (w,d),p in zip(keys,probs):
            if p>=self.threshold and (w not in winners or p>winners[w][1]):
                winners[w]=(d,p)
        for w,(d,_) in winners.items():
            out.facts=[f for f in out.facts if not(out.slots[f[0]]==w and f[1]==REL_ID["at"])]
            out.add(w,"at",d,1,obj_kind="place")
        return out.canonical(),clock+1


def fit(rows,context=False):
    xs,ys=[],[]
    for r in rows:
        cur={w:{p["place"]} for w,p in r["before"]["people"].items()}
        for w in cur:
            if w not in PEOPLE:
                continue
            for d in PLACES:
                if d not in cur[w]:
                    xs.append(features(r["text"],w,d,cur,r["history"] if context else None))
                    ys.append(r["after"]["people"][w]["place"]==d)
    x=np.c_[xs,np.ones(len(xs))]; y=np.array(ys,dtype=float)
    rng=np.random.default_rng(64)
    a=rng.normal(0,.12,(x.shape[1],20)); b=rng.normal(0,.12,21)
    pos=np.flatnonzero(y);neg=np.flatnonzero(1-y)
    for _ in range(1100):
        idx=np.r_[rng.choice(pos,32),rng.choice(neg,160)]
        h=np.tanh(x[idx]@a); aug=np.c_[h,np.ones(len(idx))]
        p=1/(1+np.exp(-np.clip(aug@b,-40,40)))
        err=(p-y[idx])/len(idx)
        da=x[idx].T@((err[:,None]*b[:-1])*(1-h*h))
        a-=.12*(da+.0004*a);b-=.12*(aug.T@err+.0004*b)
    return PairNet(a,b,.5)


def main():
    files=sorted(DEST.glob("[0-9][0-9].json"))
    fresh=[json.loads(f.read_text(encoding="utf8")) for f in files]
    if len(fresh)!=10:
        raise ValueError("Collect all ten annotated scenes first")
    old=rebuild(); keys=sorted(old)
    train=[r for k in keys[:-2] for r in old[k]]
    val=[old[keys[-2]]]+[s["rows"] for s in fresh if s["split"]=="validation"]
    test=[s["rows"] for s in fresh if s["split"]=="test"]
    net=fit(train+[r for s in fresh if s["split"]=="train" for r in s["rows"]])
    # Reward a correct arrival; penalise moving an innocent bystander twice as much.
    ranked=[]
    for threshold in [.35,.5,.65,.8,.9,.97]:
        net.threshold=threshold
        m=evaluate(net,val)
        ranked.append((m["correct_moves"]-2*m["false_moves"],threshold))
    net.threshold=max(ranked)[1]
    MODEL.mkdir(exist_ok=True)
    np.savez(MODEL/"weights.npz",a=net.a,b=net.b,threshold=net.threshold)
    report={"model":"movement pair scorer","threshold":net.threshold,"fresh_scenes":
            {s["chain"]:dict(split=s["split"],beats=len(s["rows"])) for s in fresh},"results":{}}
    # Acceptance conditions for the ten player orders. A hold applies throughout
    # the scene, whereas an arrival is checked at handoff.
    expected=[
        ({"shirou":"school_gate","saber":"school_gate"},[]),
        ({"shirou":"church"},["saber"]),({},["shirou","saber"]),
        ({"saber":"church"},["shirou"]),
        ({"shirou":"shopping_street","saber":"shopping_street"},[]),
        ({},["shirou"]),({"shirou":"school_gate"},["saber"]),
        ({"shirou":"riverside","saber":"riverside"},[]),({},["shirou"]),
        ({"saber":"school_gate"},["shirou"]),
    ]
    failures=[]
    for scene in fresh:
        rows=scene["rows"]; arrivals,holds=expected[scene["chain"]]
        start=rows[0]["before"]["people"]; end=rows[-1]["after"]["people"]
        if (any(end[w]["place"]!=d for w,d in arrivals.items()) or
                any(r["after"]["people"][w]["place"]!=start[w]["place"] for r in rows for w in holds)):
            failures.append(scene["chain"])
    report["director_order_audit"]={"scenes":len(fresh),"failed_ids":failures,
                                    "judge":"position constraints against blind Opus annotations"}
    for name,model in [("keep",None),("local_rule",GameTravelRule([r for c in test+[old[keys[-1]]] for r in c])),
                       ("previous_pilot",Updater.load("models/fate_updater_movement_pilot")),("pair",net)]:
        report["results"][name]={k:evaluate(model,cs) for k,cs in [("fresh",test),("historical",[old[keys[-1]]])]}
    (MODEL/"eval.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report["results"],indent=2))


if __name__=="__main__":
    main()
