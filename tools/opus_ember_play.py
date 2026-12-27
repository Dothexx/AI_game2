"""Opus plays through the same HTTP endpoints as the local single-player UI."""
import argparse,json,sys,threading,tempfile,shutil,types,urllib.request,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ember_inn"))
import server
from narrative.llm import Client,load_env
from http.server import ThreadingHTTPServer
ROOT=server.HERE.parent
def run(label):
    with tempfile.TemporaryDirectory() as tmp:
        save=Path(tmp)/"state.json"
        shutil.copy(server.HERE/"inn.social.save.json",save)
        server.state=json.loads(save.read_text(encoding="utf8"))
        srv=ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        port=srv.server_port
        server.args=types.SimpleNamespace(port=port,offline=False,save=save)
        server.lock=threading.Lock()
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        def http(path,body=None):
            req=urllib.request.Request(f"http://127.0.0.1:{port}/api/"+path,data=json.dumps(body).encode() if body else None)
            try:return json.load(urllib.request.urlopen(req,timeout=100))
            except urllib.error.HTTPError as e:return json.load(e)
        c=Client(load_env(str(ROOT/".env")),timeout=100)
        def opus(prompt,data):
            for limit in (2800,4200):
                try:return c.json(prompt,json.dumps(data,ensure_ascii=False),model="claude-opus-5-5",max_tokens=limit)
                except (ValueError,RuntimeError):
                    if limit==4200:raise
        history=[]
        def view(s):
            return dict(day=s["day"],gold=s["gold"],prices=s["prices"],stock=s["stock"],assets=s["assets"],jobs=s["jobs"],event=(s["event"] or {}).get("text"),people=[[p["name"],p["role"],p["goal"],p["status"],p.get("helpResult"),p["goods"],p["ask"],p["bond"]] for p in s["people"]])
        report_path=ROOT/"models"/("ember_opus_"+label+".json")
        topics=["一条命令让店员帮两位客人的具体来意、分别追问进度、点名邀请一位接下已存在的旧桥委托、查询谁将出勤", "亲自测试：只询价不扣款、实际采购并调价、求交友、议价买客人的货、尝试用武力处理现场冲突（若平静应拒绝）", "用已知银林或旧桥线索发布一份明确有物品交付的自拟委托；单独打烊两次；询问经办费和任务结果；找归来的客人聊这次收获"]
        if label in ("replay","acceptance","verified","release"):
            prior=json.loads((ROOT/"models/ember_opus_final.json").read_text(encoding="utf8"))
            topics=["重放"]
        for topic in topics:
            s=http("state")
            if label in ("replay","acceptance","verified","release"):
                sample=prior["history"]
                actions=[h["move"] for h in sample[:3]]
                # Guest rosters differ after day changes. Use the corresponding present traveller.
                guest=next(p for p in s["people"] if not p["staff"])
                actions.append(dict(name=guest["name"],text=f"我请你喝一杯麦酒，交个朋友。另外你的{guest['goods']}我出6银买。"))
                actions.extend([dict(name="缇娅",text="打烊结算")]*2)
                if label in ("acceptance","verified","release"):
                    actions=[dict(name="铜锤",text="采购3份干粮"),dict(name="铜锤",text="采购1份蹄铁"),sample[0]["move"],sample[1]["move"],dict(name="缇娅",text="请确认塞奥执行旧桥灯芯委托，按公示的十四银办理。"),dict(name="萝茵",text="萝茵，收拾柜台，今天打烊。"),dict(name="缇娅",text="打烊结算")]

            else:
                actions=opus("你是实际操控酒馆的Opus玩家。本段设计5个动作。用自然中文，选在店人物。仅在主题要求跨日时打烊。返回{moves:[{name:选中人姓名,text:输入}]}。",dict(passName=label,topic=topic,view=view(s),previous=history[-3:]))["moves"]
            for move in actions[:8]:
                here=[p for p in s["people"] if p["status"]=="在店"]
                p=next((x for x in here if x["name"]==move["name"]),here[0])
                before=view(s);idx=len(s["log"])
                out=http("turn",dict(person=p["id"],rev=s["rev"],text=move["text"]))
                err=out.get("error")
                if not err:s=out
                while s.get("helpScene"):s=http("pulse",{"rev":s["rev"]})
                after=view(s)
                history.append(dict(move=move,error=err,lines=s["log"][idx:],changes={k:v for k,v in after.items() if v!=before[k]}))
                report_path.write_text(json.dumps(dict(history=history),ensure_ascii=False,indent=2),encoding="utf8")
                print(move["text"],err or "OK",flush=True)
        summary=[dict(action=h["move"],error=h["error"],result=[l[2] for l in h["lines"] if l[1]!="你"],changed=list(h["changes"])) for h in history]
        review=c.complete("简短中文复盘。只报实际观测到的问题和通过项。",json.dumps(summary,ensure_ascii=False),model="claude-opus-5-5",max_tokens=2800)
        report_path=ROOT/"models"/("ember_opus_"+label+".json")
        report_path.write_text(json.dumps(dict(history=history,review=review),ensure_ascii=False,indent=2),encoding="utf8")
        print(review,flush=True);srv.shutdown();srv.server_close()
if __name__=="__main__":run(sys.argv[1])

