"""Collect independent movement scenes and blind Opus labels. Run from repository root."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from narrative.fate_beat import apply_changes
from narrative.llm import Client, load_env
from tools.harvest_fate import post

DEST = Path("data/movement_opus")
OPUS = "claude-opus-5-5"
ORDERS = [
    ("train","我和 Saber 一起去学校门口见凛。"),
    ("train","Saber 留在仓库，我独自去教会找神父。"),
    ("train","我原打算去河岸，现在取消，大家都留在这里。"),
    ("train","我留在仓库，让 Saber 独自去教会。"),
    ("train","我和 Saber 一起出发，到商店街后分头找线索。"),
    ("validation","我先问 Saber 是否愿意去河岸，等她答复再动身。"),
    ("test","我先去学校门口，Saber 帮我看住仓库，不必跟来。"),
    ("test","我带 Saber 赶到河岸，两人一起查看岸边。"),
    ("test","我只是问去教会的路怎么走，现在不离开仓库。"),
    ("test","请 Saber 先去学校门口找凛，我留下等她的消息。"),
]
PROMPT = """你是独立的冬木游戏状态标注员。输入为起点、地点词典和依次发生的文字（含说话者），看不到导演的状态修改。
按顺序标注每一拍已经抵达新地点的人，changes 仅记录本拍位置确实变了的人。谈论或计划去某地、看向某方向、尚在途中、取消行程均不能提前写抵达。
可以用前文解决省略或代词，但不要替未提及的同伴移动。仅根据文本证据，不能从玩家指令推定成功。
返回 {"labels":[{"index":0,"changes":{"shirou":"church"},"reason":"简短依据"},...]}。编号从0开始，每拍恰好一条。"""


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)


def collect(item):
    index,(split,player)=item
    final=DEST/f"{index:02}.json"
    if final.exists():
        return
    source=DEST/f"{index:02}.director.json"
    base=json.loads(Path("data/fate_probe.json").read_text(encoding="utf8"))
    if not source.exists():
        result=post("/script",{**base,"player":player,"requiredArrival":None,"nextEvent":None})
        if not 3<=len(result["beats"])<=9:
            raise ValueError("Invalid beat count")
        save(source,dict(player=player,initial=base["initial"],beats=result["beats"]))
    raw=json.loads(source.read_text(encoding="utf8"))
    brief=[dict(who=b["who"],text=b["text"]) for b in raw["beats"]]
    state=raw["initial"]
    evidence=dict(places=base["places"],initial={k:p["place"] for k,p in state["people"].items()},beats=brief)
    client=Client(env=load_env(".env"),timeout=120)
    labels=client.json(PROMPT,json.dumps(evidence,ensure_ascii=False),model=OPUS,max_tokens=1700)["labels"]
    if [l["index"] for l in labels]!=list(range(len(brief))):
        raise ValueError("Incomplete annotation")
    rows=[]
    for beat,label in zip(brief,labels):
        changes={}
        for who,place in label["changes"].items():
            if who not in state["people"] or place not in base["places"]:
                raise ValueError("Unknown person or location")
            if state["people"][who]["place"]!=place:
                changes[who]={"place":place}
        after=apply_changes(state,changes)
        rows.append(dict(**beat,turn=0,before=state,after=after,people=changes,reason=label["reason"]))
        state=after
    save(final,dict(chain=index,split=split,model=OPUS,player=player,rows=rows))
    print("labeled",index,split,len(rows),flush=True)


if __name__=="__main__":
    DEST.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(collect,enumerate(ORDERS)))
