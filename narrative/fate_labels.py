"""Fate 场景的弱监督情绪转移。默认先生成 12 个场景，再训练实验网络。"""
import argparse
import json
import random
from pathlib import Path

import numpy as np

from .canon import parse_canon
from .llm import Client
from .features import text_signature

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/fate_emotion_labels.json"
MODEL = ROOT / "models/fate_emotion_transition.npz"
EMOTIONS = ["平静","警惕","焦虑","愤怒","悲伤","安心","惊讶","坚定"]
PROMPT = """你为视觉小说标注单步情绪转移。每个场景选一名在场人物和一件他直接经历或目击的事。
给出 actor，event（仅描述刺激，不能包含反应或情绪答案），before、after（从词表选择，允许保持），
quote（从该场景 text 原样摘录的短证据），reason（区分文本事实与推断）。
再给 hidden_after：反事实假设同一人物此前情绪相同，但没有经历、看到或听说该事件，本拍也无其他刺激。
这是合成对照，勿当作原作。输出 {"rows":[...]}，每个输入 id 恰好一条。
词表：平静、警惕、焦虑、愤怒、悲伤、安心、惊讶、坚定。"""

def annotate(scenes):
    rows = json.loads(DATA.read_text(encoding="utf8")) if DATA.exists() else []
    done = {r["id"] for r in rows}
    missing = [s for s in scenes if s["id"] not in done]
    client = Client(timeout=90) if missing else None
    for i in range(0,len(missing),4):
        batch = {s["id"]:s for s in missing[i:i+4]}
        inputs = [{"id":k,"text":s["text"]} for k,s in batch.items()]
        for attempt in range(3):
            try:
                result = client.json(PROMPT,json.dumps(inputs,ensure_ascii=False),max_tokens=2500)["rows"]
                if len(result)!=len(batch) or {r["id"] for r in result}!=set(batch):
                    raise ValueError("场景编号不匹配")
                for r in result:
                    if any(not isinstance(r.get(k),str) or not r[k].strip() for k in ("actor","event","quote","reason")):
                        raise ValueError("证据字段为空")
                    if r["quote"] not in batch[r["id"]]["text"] or any(r[k] not in EMOTIONS for k in ("before","after","hidden_after")):
                        raise ValueError("证据或词条无法核验")
                    r.update(model=client.model,route=batch[r["id"]]["route"],version=1)
                break
            except (ValueError,KeyError,TypeError):
                if attempt==2:
                    raise
        rows.extend(result)
        tmp=DATA.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        tmp.replace(DATA)
        print("saved scenes",len(rows),flush=True)
    return rows


def examples(rows):
    x,y,base=[],[],[]
    for r in rows:
        for witnessed,label in [(True,"after"),(False,"hidden_after")]:
            before=EMOTIONS.index(r["before"])
            x.append([*np.eye(len(EMOTIONS))[before],float(witnessed),
                      *text_signature(r["event"],32),*text_signature(r["actor"],8)])
            y.append(EMOTIONS.index(r[label]))
            base.append(before)
    return np.array(x),np.array(y),np.array(base)


def fit(rows):
    x,y,_=examples(rows)
    rng=np.random.default_rng(17)
    a=rng.normal(0,.15,(x.shape[1],20))
    b=rng.normal(0,.15,(20,len(EMOTIONS)))
    for _ in range(800):
        h=np.tanh(x@a)
        z=h@b
        p=np.exp(z-z.max(1,keepdims=True))
        err=(p/p.sum(1,keepdims=True)-np.eye(len(EMOTIONS))[y])/len(y)
        da=x.T@((err@b.T)*(1-h*h))
        b-=.2*(h.T@err+.001*b)
        a-=.2*(da+.001*a)
    return a,b


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes",type=int,default=12)
    args=parser.parse_args()
    scenes=parse_canon()
    if not 4<=args.scenes<=len(scenes):
        parser.error(f"场景数应在 4 至 {len(scenes)} 之间")
    random.Random(23).shuffle(scenes)
    selected=scenes[:args.scenes]
    ids={r["id"] for r in selected}
    rows=sorted((r for r in annotate(selected) if r["id"] in ids),key=lambda r:r["id"])
    random.Random(19).shuffle(rows)
    n=max(2,len(rows)//4)
    test,train=rows[:n],rows[n:]
    a,b=fit(train)
    x,y,base=examples(test)
    pred=(np.tanh(x@a)@b).argmax(1)
    print("held out scenes", [r["id"] for r in test])
    for label,idx in [("observed",slice(0,None,2)),("counterfactual",slice(1,None,2))]:
        print(label,"hits",sum(pred[idx]==y[idx]),"keep",sum(base[idx]==y[idx]),"of",len(test))
    np.savez(MODEL,a=a,b=b,emotions=EMOTIONS,train_ids=[r["id"] for r in train],
             test_ids=[r["id"] for r in test],schema_version=1)


if __name__=="__main__":
    main()
