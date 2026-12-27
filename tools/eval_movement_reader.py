"""Blind prefix-only semantic extraction. Cache predictions separately from weak labels."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from narrative.llm import Client
from narrative.fate_beat import apply_changes
from tools.movement_context import blind_cases
from tools.train_movement_pair import PEOPLE, PLACES

DEST=Path("models/fate_movement_context/semantic")
PROMPT="""你是位置事件抽取器。current 是刚发生的一拍；history 仅供消解其中的代词、省略和地名。
抽取 current 中本拍确实已经抵达新地点的人。前拍意向、问路、延期、取消、仍在途中都不能当作抵达。
只返回 JSON {"moves":[{"who":"角色ID","to":"地点ID","evidence":"current 内的原文短句"}]}。
没有证据返回空数组。角色和地点必须来自输入词典。"""


def read_scene(item):
    i,chain=item
    file=DEST/f"{i:02}.json"
    if file.exists():
        return
    client=Client(timeout=90)
    state=chain[0]["before"]; history=[]; predictions=[]
    for row in chain:
        text=row["text"]
        query=dict(current=text,history=history[-3:],positions={w:p["place"] for w,p in state["people"].items()},
                   people=PEOPLE,places=PLACES)
        result=client.json(PROMPT,json.dumps(query,ensure_ascii=False),max_tokens=500)
        changes={}
        for m in result["moves"]:
            if m["who"] not in PEOPLE or m["to"] not in PLACES or not m["evidence"] or m["evidence"] not in text or m["who"] in changes:
                raise ValueError("Invalid evidence or movement")
            changes[m["who"]]={"place":m["to"]}
        state=apply_changes(state,changes)
        history.append(text)
        predictions.append(dict(text=text,moves=result["moves"],positions={w:p["place"] for w,p in state["people"].items()}))
    file.write_text(json.dumps(dict(model=client.model,beats=predictions),ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    DEST.mkdir(exist_ok=True,parents=True)
    chains=blind_cases()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(read_scene,enumerate(chains)))
    moves=hits=false=stay=turns=0
    for i,chain in enumerate(chains):
        pred=json.loads((DEST/f"{i:02}.json").read_text(encoding="utf8"))["beats"]
        prev={w:p["place"] for w,p in chain[0]["before"]["people"].items()}
        for b,r in zip(pred,chain,strict=True):
            gold={w:p["place"] for w,p in r["after"]["people"].items()}
            for w,d in gold.items():
                if d!=r["before"]["people"][w]["place"]:
                    moves+=1
                    hits+=b["positions"][w]==d and prev[w]!=d
                else:
                    stay+=1
                    false+=prev[w]!=b["positions"][w]
            prev=b["positions"]
        turns+=prev==gold
    report=dict(correct_moves=hits,moves=moves,false_moves=false,stay=stay,all_correct=turns,turns=len(chains))
    (DEST/"eval.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(report)
