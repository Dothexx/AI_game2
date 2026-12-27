"""Collect a small independent, synthetic Opus challenge for pending journeys."""
import json
from pathlib import Path
from narrative.llm import Client,load_env
from tools.movement_opus import OPUS

PATH=Path("data/fate_pending_journeys.json")
if __name__=="__main__" and not PATH.exists():
    prompt="""写8个独立的冬木游戏测试场景，每个恰好3拍。每场开始时Saber在warehouse、凛在school_gate。其余角色不动。
人物仅用Saber或凛；目的地只能用church(教会)、riverside(河岸)、forest(森林)。
前拍交代打算去何处，最后一拍借代词或省略主语表达实际抵达、推迟、取消之一；至少2场没有移动。
自然写作，适当加入旁人或另一地点干扰，不复用相同句式。生成时同时给出弱标签。
返回 {"scenes":[{"beats":[{"text":"...","changes":{}},{"text":"...","changes":{}},{"text":"...","changes":{"saber":"church"}}]}]}。
变化只记录本拍实际抵达新地点的人。"""
    obj=Client(env=load_env(".env"),timeout=120).json(prompt,"生成测试集。",model=OPUS,max_tokens=2500)
    assert len(obj["scenes"])==8
    for s in obj["scenes"]:
        assert len(s["beats"])==3
        for b in s["beats"]:
            assert b["text"] and isinstance(b["changes"],dict)
            assert all(w in ("saber","rin") and d in ("church","riverside","forest") for w,d in b["changes"].items())
    PATH.write_text(json.dumps(dict(model=OPUS,**obj),ensure_ascii=False,indent=2),encoding="utf8")
