"""来客性格、同桌传话和可查证的传闻。"""
import random
import re
import engine as g

VOICES={
 "一丝不苟":"榉木与黄铜制的执事魔偶。称玩家掌柜，遣词简短温和，喜欢用炉温和记事签描述感受；按真实队列汇报。旧对话提及的母亲是旧设定，不沿用人类身世。",
 "开朗":"热络，喜欢问对方一句、招呼旁桌，少讲大道理。",
 "急性子":"短句，直截了当；不耐重复盘问，开心时也爽快。",
 "腼腆":"当众回答很短，信任或私聊时才把观察讲细。",
 "多疑":"先问消息出处，用亲眼所见与听人转述区分可信度。",
 "风趣":"喜欢用生活里的小事打比方，遇到严肃的事会收住玩笑。",
 "沉稳":"先给结论，再补一个可核实的细节。"}
LOCALS=[
 ("面包师","等最后一炉面包出炉，顺便听人闲聊","焦糖面包","面粉袋的蓝线"),
 ("渡船人","坐下来暖暖手，等河雾散去","渡口水位","旧铜船票"),
 ("绣娘","等雨停，给围巾补两针","染线的颜色","双股银线"),
 ("磨坊主","趁雨歇核对水轮的账目","风轮坡的刻痕","袖口的麦麸"),
 ("巡夜人","交完夜巡的班，喝口热的再走","苇灯巷的灯火","腰间的铜哨"),
 ("赶车人","等商队凑齐人手再出发","石鸦渡的水情","鞭梢的红绳")]
MASKS=[("灰斗篷旅人","旧桥测绘员","袖口有测距绳磨过的凹痕"),("背匣客","巡回修钟师","箱扣里卡着一枚黄铜齿轮"),("蒙面过客","盐路信使","封蜡上压着盐穗纹")]
CLAIMS=[("石鸦渡","渡口的缆绳上系着三条蓝布","船工挂的是报水位的蓝布","绳上是寻常渔网，没有蓝布"),
        ("苇灯巷","有人深夜在巷尾点灯收空药瓶","药师在灯下清点回收的瓶子","灯是巡夜人提的，巷尾无人收瓶"),
        ("风轮坡","磨坊外新刻了商队的路标","赶车人留下了改道标记","那道刻痕是磨工搬石时碰出的")]
def arrive(s):
    g.restore_attendant(s)
    if s.get("socialDay")==s["day"]:return
    # 过路客的性格池排除魔偶专属的"一丝不苟"，避免村民被写成执事魔偶
    temper_pool=[k for k in VOICES if k!="一丝不苟"]
    for p in s["people"]:
        if "temper" not in p:
            p["temper"]=("沉稳","急性子","开朗")[p["face"]] if p["staff"] else random.choice(temper_pool)
    # 过路的村民与蒙面客停留一两天，雨一停就该上路
    for p in s["people"]:
        if p.get("visitor") and p["status"]=="在店" and p["until"] and p["until"]<=s["day"]:
            p.update(status="离村",gone=s["day"]);g.note(s,"门铃",f"{p['name']}看看天色，起身结账走了。")
    s["socialDay"]=s["day"];s.setdefault("notebook",[])
    # 传闻簿清理：只清无人持有且无在办调查的旧条目。有人持有的线索绝不清，
    # 否则闲聊传播与打听会拿着悬空的线索 id 崩溃；不设条数硬顶，在店线索本就有限
    book=s.setdefault("rumorBook",{})
    held={k for p in s["people"] for k in p.get("knowledge",{})}
    active={e["id"] for e in s["notebook"] if e["status"] in ("待查","调查中")}
    for k in list(book):
        if k not in held and k not in active:del book[k]
    # 同一句传闻的真假按文本固定，不会今天属实明天辟谣
    truth_map=s.setdefault("rumorTruth",{})
    place,line,positive,negative=random.choice(CLAIMS)
    truth=truth_map.setdefault(line,random.choice([False,True]))
    clue=dict(id=f"r{s['day']}",place=place,line=line,truth=truth,positive=positive,negative=negative)
    rumor_pending=any(c["line"]==line and c.get("id") in {e["id"] for e in s["notebook"] if e["status"]=="待查"} for c in s.get("rumorBook",{}).values())
    admitted=False
    for hidden in (False,True):
        # 蒙面客按日轮换：同一天进店的都是同一身份会互相穿帮，线索也各不相同
        i=(s["day"]+int(hidden))%len(MASKS)
        if hidden:
            role,identity,mark=MASKS[i];goal="坐在靠门的位置，等一阵雨过去";topic="旅途见闻"
        else:
            i=random.randrange(len(LOCALS))
            role,goal,topic,mark=LOCALS[i]
        # 撞名就换下一个候选，不再往名字后面叠"·2暮"这种越滚越长的尾巴
        used={x["name"] for x in s["people"]}|{x["name"] for x in s.get("archive",[])}
        pool=["艾棠","佟叶","榛子","露禾","薄冬","砾石","阿芙","白榆","青葙","半夏","石南","晚照"]
        random.shuffle(pool)
        name=next((n for n in pool if n not in used),None)
        if not name:continue
        # 大厅里的过路人不超过四位，避免名册越积越长
        if sum(1 for x in s["people"] if x.get("visitor") and x["status"]=="在店")>=4:continue
        p=g.person(name,role,goal,topic,(9+i if hidden else 6+i)%12,s["day"]+random.randint(1,2))
        p.update(visitor="stranger" if hidden else "local",temper=random.choice(temper_pool),mark=mark,knowledge={clue["id"]:p["id"]})
        if hidden:p["hiddenRole"]=identity
        s["people"].append(p);g.note(s,"门铃",f"{name}在窗前坐下。你留意到{mark}。")
        admitted=True
    # 只有实际有人入店才登记传闻；同句已在待查则不重复生成，避免无人持有的空传闻
    if admitted and not rumor_pending:
        book[clue["id"]]=clue
    g.daily_event(s)

def chat(s):
    here=[p for p in s["people"] if p["status"]=="在店"]
    speakers=[p for p in here if p.get("temper")=="开朗" and p.get("chatDay")!=s["day"]]
    if not speakers or len(here)<2:return False
    a=random.choice(speakers);b=random.choice([p for p in here if p!=a]);a["chatDay"]=s["day"]
    line=f"{a['name']}往旁边挪了张凳子：「{b['name']}，过来坐！我刚听你提到{b['topic']}，后来呢？」"
    for source,listener in ((a,b),(b,a)):
        for key,origin in source.get("knowledge",{}).items():
            # 线索必须还在传闻簿里才传播：离店归档者可能带着旧线索回来，簿里已清掉的不聊
            if key in s["rumorBook"] and key not in listener.get("knowledge",{}):
                listener.setdefault("knowledge",{})[key]=origin
                line+=f" 两人低声聊起{s['rumorBook'][key]['place']}。"
                # 传闻传播要有出口：聊出的线索自动记入手记并标明旁听来源，
                # 玩家不用碰运气再找那个人打听一次
                if not any(e["id"]==key for e in s["notebook"]):
                    c=s["rumorBook"][key]
                    s["notebook"].append(dict(id=key,place=c["place"],text=c["line"],sources=[origin],heard=[source["name"]+"（旁听）"],status="待查"))
                    line+=" 这条线索已记入你的手记。"
                break
    for p in (a,b):p["socialMemory"]=(p.get("socialMemory",[])+[line])[-8:]
    g.note(s,"大厅见闻",line);return True

def j_place(s,p):
    return next((j["place"] for j in s["jobs"] if p["id"] in (j.get("party") or [j["worker"]]) and j["state"] in ("失踪","出勤")),"外面")

def probe(s,p,text):
    """返回 (人物台词, 系统旁白)：只有台词进"按口吻说一遍"，写给玩家的提示不再被当成台词。"""
    if p["status"]=="失踪":return "",f"{p['name']}还没从{j_place(s,p)}回来，公会正在打听音讯。"
    if p["status"]=="罹难":return "",f"{p['name']}的名字已经上了公会的讣闻栏。你合上手记，没有再问。"
    if p.get("restUntil",0)>s["day"] or p["patience"]<=0:return "","对方把杯子转了半圈，今天已经不愿再谈。"
    private=bool(re.search("低声|私下|悄悄|小声|僻静",text))
    if p.get("temper")=="腼腆" and not private and p["trust"]<2:return "「这儿……听得太清楚了。」","对方朝隔桌瞥了一眼，把话咽了回去。"
    if p.get("temper")=="多疑" and not private and p["trust"]<2:return "「你替谁打听的？」","对方把椅子往里收了收，示意换个地方说。"
    if re.search("身份|来历|是谁",text) and p.get("hiddenRole"):
        if p["trust"]<2:return "",f"对方避开了你的目光。你能看清的只有{p['mark']}。（送一份酒菜信赖+1，或私下打听一次+1，到 2 就肯透露身份）"
        p["revealed"]=True
        return f"「我确实是{p['hiddenRole']}。你看得很仔细，这份眼力我认了。」",""
    # 问来意/为什么在意：直接答自己的目标，不能拿一条不相干的传闻搪塞。
    # 话题与来意经常措辞不同，问话题也算问来意
    if re.search(r"为什么|为何|来意|目的|打算|想做|在意|关心|惦记|执着",text) or (p.get("topic") and p["topic"] in text):
        return f"「我来这里，是想{p['goal']}。」",""
    # 只认还在传闻簿里的线索：归档回头的老客人可能带着已清理的旧线索
    known={k:v for k,v in p.get("knowledge",{}).items() if k in s["rumorBook"]}
    if not known:return "「这事我没有亲耳听说。」","窗边坐着几位村民，或许他们知道些什么。"
    noted={e["id"] for e in s["notebook"]}
    # 同地点多条传闻时优先问出尚未记入手记的那条，避免中间的永远问不到
    by_place=[k for k in known if s["rumorBook"][k]["place"] in text]
    fresh=[k for k in by_place if k not in noted]
    key=(fresh or by_place or [k for k in known if k not in noted] or list(known))[-1]
    clue=s["rumorBook"][key];origin=known[key]
    entry=next((e for e in s["notebook"] if e["id"]==key),None)
    if not entry:
        entry=dict(id=key,place=clue["place"],text=clue["line"],sources=[],heard=[],status="待查");s["notebook"].append(entry)
    if origin not in entry["sources"]:entry["sources"].append(origin)
    if p["name"] not in entry["heard"]:entry["heard"].append(p["name"])
    phrase={"急性子":"就一句，听好。","腼腆":"你靠近点……","多疑":"我只说我听到的。","风趣":"这话可比淡酒有味。","开朗":"嘿，这你问对人了！"}.get(p.get("temper"),"记准地点。")
    return f"「{phrase}{clue['place']}那边，{clue['line']}。」",("这是转述，已记入手记。" if origin!=p["id"] else "这条口述已记入手记。")

def investigate(s,key):
    entry=next((e for e in s.get("notebook",[]) if e["id"]==key),None)
    if not entry or entry["status"]!="待查":raise ValueError("需要一条尚未调查的口述。")
    if s["published"]>=2:raise ValueError("今日公示位已满。")
    g.spend(s,8,"传闻查证");s["published"]+=1;entry["status"]="调查中"
    s["jobs"].append(dict(task="实地查证："+entry["text"],place=entry["place"],reward=8,state="招募中",worker="",due=0,rumor=key,deadline=s["day"]+3))
    return "公会已张贴实地调查，托管赏金8银。"
def reconcile(s):
    for job in s["jobs"]:
        if job.get("rumor") and job["state"]=="已交付":
            entry=next(e for e in s["notebook"] if e["id"]==job["rumor"])
            if entry["status"]!="调查中":continue
            c=s["rumorBook"][entry["id"]];entry["status"]="属实" if c["truth"] else "已辟谣"
            entry["finding"]=c["positive"] if c["truth"] else c["negative"]
            job["result"]=entry["finding"];g.note(s,"调查回报",entry["finding"])
            if c["truth"] and not any(r["place"]==c["place"] for r in s["intel"]):s["intel"].append(dict(place=c["place"],text=entry["finding"],task="取回现场记录"))
            s["stats"]=s.get("stats",{});s["stats"]["verified"]=s["stats"].get("verified",0)+1
        elif job.get("rumor") and job["state"] in ("已折损","已过期","已撤销"):
            entry=next((e for e in s["notebook"] if e["id"]==job["rumor"]),None)
            if entry and entry["status"]=="调查中":
                # 查证任务没办成：手记回退为待查，退还查证费，可重新张贴
                entry["status"]="待查";g.book(s,8,"查证未果退款")
                g.note(s,"调查回报",f"「{entry['text']}」的查证未能办妥，8银查证费已退还，可重新张贴。")
