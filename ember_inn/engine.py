"""余烬驿站。所有交易、期限和关系在这里结算。"""
import random
import re
from uuid import uuid4

SUPPLY = {"麦芽": 2, "菌菇": 3, "干粮": 2, "蹄铁": 5, "蜂蜜": 4, "盐": 2, "香料": 3}
MENU = {"麦酒": "麦芽", "菌汤": "菌菇"}
# 招牌菜：双原料现做，售价更高，也是送礼请客的好选择
RECIPES = {"蜜烤菌菇": ("菌菇", "蜂蜜"), "香料炖汤": ("菌菇", "香料"), "盐渍干粮": ("干粮", "盐")}
# 店内免费可办的差事白名单：目标分解只认这些动作，杜绝"换取炉灰"之类办不到的死任务
SERVICE_OK = "晾|烘干|抄录|抄图|整理|清点|翻译|核对|修补|缝补|清洗|准备|打扫|灌满|查看|确认|登记|包扎|晾晒"
# 传闻不再一次发完：旧桥开局已知，其余按调查进度逐步解锁，查证属实的传闻也会开新地点
RUMORS = [
    ("旧桥", "旧桥的引路灯灭了，送盐的车队正在等人查探。", "带回引路灯的灯芯"),
    ("银林", "银林长出一圈会唱歌的蘑菇，药师想知道源头。", "采回一枚银林菌种"),
    ("钟塔", "废钟塔连续三夜报错潮时，渡船已经停航。", "查明钟塔错时的缘故"),
    ("盐井", "盐井的绞盘在无人时自行转动，井主悬赏线索。", "取得盐井的符文拓片"),
    ("雾岭", "雾岭的界碑一夜之间换了朝向，猎户不敢再走夜路。", "拓回雾岭界碑的刻文"),
    ("蜂崖", "蜂崖的野蜂绕着旧神龛打转，养蜂人疑心有人动了香炉。", "查明蜂崖神龛的异动"),
    ("苔窖", "村东苔窖的石门缝里渗出温水，窖主的存货泡了大半。", "探明苔窖温水的来源"),
]
ATTENDANT = ("萝茵","酒馆执事魔偶","照料炉火，把掌柜交办的差事逐件办妥","胸前的黄铜记事牌")
ATTENDANT_DETAIL = "榉木身躯靠胸口的炉心符文驱动。每接一件差事，就把一枚黄铜签拨到围裙左侧；办妥才拨回来。"
STAFF = [("缇娅","公会书记","村里的委托和酬金","旧桥"),("铜锤","原料供应商","让驮队平安过桥","商路"),ATTENDANT]
TYPES = [("巡林客","月纹罗盘"),("游骑士","琥珀护腕"),("炼金师","雾光瓶")]
NAMES = ["芮尔","赫珀","雁青","洛温","辛萝","斐恩","墨翎","乌珀","温岚",
         "岚舟","栖梧","砚冰","照野","听澜","拾穗","望舒","既白","南絮","北顾",
         "沉璧","疏影","惊蛰","谷雨","白露","霜序","云归","雪见","青梧","赤霄",
         "长庚","少微","天璇","玉衡","开阳","摇光","紫苏","决明","南星"]
def person(name,role,goal,topic,face,until=None):
    return dict(id=uuid4().hex[:12],name=name,role=role,goal=goal,topic=topic,face=face,
                until=until,staff=face<3,status="在店",trust=0,bond="初识",level=1,gear="旅行便装",
                goods="",ask=0,patience=3,detail="",memory=[],visits=0)

def restore_attendant(s):
    for p in s["people"]:
        if p["staff"] and p["name"]==ATTENDANT[0] and p.get("nature")!="construct":
            _,role,goal,topic=ATTENDANT
            p.update(role=role,goal=goal,topic=topic,nature="construct",temper="一丝不苟",detail=ATTENDANT_DETAIL,gear="围裙与黄铜任务签")
            if p.get("objective",{}).get("goal")=="调出母亲的菌汤":p.pop("objective")

SAVE_VERSION=3
# 每日行动预算：经营与社交各占一次，多动作批次逐项计数。实测 10 次会在午后就锁死
# 打听/查证/挂单，玩家后半天只能干等；16 次容得下完整的备货+社交+公会流程，仍挡住无限刷
DAILY_ACTIONS=16

def opening():
    s=dict(day=1,rev=0,gold=85,stock={"麦芽":8,"菌菇":5},supply=dict(SUPPLY),prices={"麦酒":5,"菌汤":7},
           assets={},people=[],jobs=[],intel=[],event=None,shown=[],published=0,exposure=0,log=[],cash=0,
           version=SAVE_VERSION,actionsUsed=0,soldToday=0,debt=0,stats={})
    for i,row in enumerate(STAFF):
        s["people"].append(person(*row,i))
    restore_attendant(s)
    note(s,"营业","雨敲着铜铃。缇娅把公会印章推到柜台边：「会长，旧桥封了。听听今天进门的人怎么说。」")
    learn(s,0)
    return s

def supply(s):
    """供货单随存档走：银林菌种试种成活后菌菇长期降价，读档不回弹。"""
    return s.setdefault("supply",dict(SUPPLY))

def note(s,who,line):
    s["log"].append([s["day"],who,line])
    # 日志封顶：只保留最近三百条，避免响应体与页面随天数无限膨胀
    if len(s["log"])>300:del s["log"][:-300]

def learn(s,i=None):
    known={x["place"] for x in s["intel"]}
    done=sum(j["state"]=="已交付" for j in s["jobs"])
    # 每交付两件委托，书记才从公会档案里调出一处新地点，情报与世界进度挂钩
    limit=min(len(RUMORS),2+done//2)
    row=RUMORS[i] if i is not None else next((r for r in RUMORS[:limit] if r[0] not in known),None)
    if row and row[0] not in known:
        s["intel"].append(dict(place=row[0],text=row[1],task=row[2]))
        return row[1]
    if limit<len(RUMORS):
        return f"书记合上信笺：再办妥 {2-done%2} 件委托，公会才会开放下一处地点的档案。"
    return "书记翻过最后一张信笺，暂时没有新的地点情报。"

def daily_event(s):
    """每日柜台风波：从当天在店的人里挑一对，场景文案逐日轮换。"""
    if s.get("event"):return
    # 出手震住之后三日无人敢闹事：曝光的正反馈，隐藏实力与亮出实力各有取舍
    if s.get("peaceUntil",0)>s["day"]:return
    here=[p for p in s["people"] if not p["staff"] and not p.get("visitor") and p["status"]=="在店"]
    if len(here)<2:return
    a,b=random.sample(here,2)
    scenes=[
        f"{a['name']}和{b['name']}同时拿出了寄存牌，都说窗边的干燥货架该归自己。",
        f"{a['name']}在地图上标出了避雨洞，{b['name']}却认出那是自己的私藏营地。两人都要求你保管地图。",
        f"{a['name']}称有人在行囊上画了追踪印，{b['name']}认为那只是商队记号。两人要求公会裁决。",
    ]
    text=scenes[s["day"]%len(scenes)]
    if s["exposure"]>=2:
        text=f"{a['name']}听说了你的本事，要求你替商队护货。{b['name']}挡在柜台前，质问是谁泄了口风。"
    s["event"]=dict(a=a["id"],b=b["id"],text=text)
    note(s,"柜台风波",text)

def arrive(s,profiles):
    for i,card in enumerate(profiles):
        face=3+int(card["type"])%3
        role,goods=TYPES[face-3]
        p=person(card["name"],role,card["goal"],card["topic"],face,s["day"]+card["stay"])
        p.update(goods=goods,ask=random.randint(9,16),gear=["苔纹短披","旅团胸甲","药草挎包"][face-3])
        s["people"].append(p)
        note(s,"门铃",f"{p['name']}收起雨披，在柜台边坐下。")
    daily_event(s)

def checked_amount(a,key):
    v=a.get(key)
    if type(v)!=int or not 1<=v<=999: raise ValueError("请写明 1 至 999 之间的整数。")
    return v

def spend(s,n,reason):
    if s["gold"]<n: raise ValueError(f"需要 {n} 银，目前只有 {s['gold']} 银。")
    s.setdefault("cashEntries",[]).append([reason,-n])
    s["gold"]-=n
    s["cash"]-=n

def book(s,amount,label):
    """账期重置后的入账也写进当日明细，避免退款落到下一天变成无明细的 carry。"""
    s["gold"]+=amount;s["cash"]+=amount
    s.setdefault("cashEntries",[]).append([label,amount])

def receive_guest(s,p):
    if p["staff"] or p["status"]!="在店" or p["id"] in s["shown"]:return
    if len(s["shown"])>=3:raise ValueError("今天已接待三组客人，交谈与打听共用名额。可以找今天接待过的人续谈。")
    s["shown"].append(p["id"])

def wholesale_price(s,item):
    if item in RECIPES:return sum(supply(s)[r] for r in RECIPES[item])-1
    if item in MENU:return None
    if item in [t[1] for t in TYPES]:return 6
    # 委托交付物按"悬赏的一半"回收：赏金越高物件越值钱，12 银单的凭据不该只值 4 银
    return max(5,next((j["reward"]//2 for j in s["jobs"] if j.get("parcel")==item),5))

def play(s,a,p):
    k=a["kind"]
    if k=="next": return settle(s)
    if p["status"]!="在店": raise ValueError("这位客人已经离开柜台。")
    item=a.get("item","")
    if k=="stock":
        prices=supply(s)
        if item not in prices: raise ValueError(f"供货单上没有「{item}」。可采购："+ "、".join(prices))
        n=checked_amount(a,"n"); cost=prices[item]*n; spend(s,cost,"采购"+item); s["stock"][item]=s["stock"].get(item,0)+n
        return f"铜锤送来 {n} 份{item}，收下 {cost} 银。"
    if k=="price":
        if item not in MENU and item not in RECIPES: raise ValueError("价签只认菜单与招牌菜："+"、".join(list(MENU)+list(RECIPES)))
        n=checked_amount(a,"n")
        # 价签有市场区间：低过成本没赚头，高过区间没人买，直接拦下并说明
        if not 2<=n<=20: raise ValueError("价签请定在 2 到 20 银之间：太低亏本，太高今晚一份也卖不出去。")
        s["prices"][item]=n
        return f"萝茵换了价签：{item}每份 {n} 银。"
    if k=="buy":
        if not p["goods"] or item!=p["goods"]: raise ValueError("对方没有这件待售的货物。")
        bid=checked_amount(a,"n")
        if bid<max(1,p["ask"]-max(0,p["trust"])//2): return f"「这价我还舍不得出手。」{p['name']}把{item}收回桌边。"
        spend(s,bid,"买入"+item); s["assets"][item]=1+s["assets"].get(item,0); p["goods"]=""
        # 照顾生意也是人情：买入当日信赖+1（与交谈共用每日+2上限），装备不再是纯亏的陷阱
        gain=p.setdefault("trustGain",{"day":s["day"],"n":0})
        if gain["day"]!=s["day"]:gain.update(day=s["day"],n=0)
        if gain["n"]<2:gain["n"]+=1;p["trust"]+=1
        return f"{p['name']}收下 {bid} 银，把{item}交给你：「掌柜照顾生意，这份情我记着。」"
    if k=="intel": return learn(s)
    if k=="favor":
        # 朋友专属：交情到了，肯替你跑一趟腿；不占公示位，但每天只肯跑一次
        if p["bond"] not in ("朋友","师徒","爱人"):raise ValueError("这份交情还没到能托付差事的地步。先结为朋友吧。")
        if s.get("favorDay")==s["day"]:raise ValueError(f"{p['name']}今天已经替你跑过一趟，明日再托付。")
        r=next((r for r in s["intel"] if r["place"]==a.get("place")),None)
        if not r:raise ValueError("请指明公会情报里的一处地点。")
        if any(j["state"] in ("招募中","已约定","出勤") and j["place"]==r["place"] and p["id"] in (j.get("party") or [j["worker"]]) for j in s["jobs"]):
            raise ValueError(f"{p['name']}在那边已有差事在身。")
        s["favorDay"]=s["day"];p["status"]="出勤"
        s["jobs"].append(dict(task=f"{p['name']}代跑：{r['place']}核实见闻",place=r["place"],reward=0,state="出勤",worker=p["id"],
                              due=s["day"]+2,deadline=s["day"]+3,favor=True,delivery="report",product=f"{r['place']}见闻回执",source=r["text"]))
        return f"{p['name']}一口应下：「{r['place']}的事包在我身上，两日后回。」（不占公示位，赏金由交情抵）"
    if k=="post":
        if s["published"]>=2: raise ValueError("今日两个公示位已用完。")
        r=next((r for r in s["intel"] if r["place"]==a.get("place")),None)
        place=a.get("place")
        if not r and isinstance(place,str) and len(place)>=2:
            # 客人来意里提到的地点也能立委托，地点名从原话里截出来
            for x in s["people"]:
                if x["status"]=="在店" and place in x["goal"]:
                    r=dict(place=place,text=x["name"]+"的来意："+x["goal"])
                    break
        if not r:raise ValueError("目前没有该地点的可靠线索。已知："+ "、".join(x["place"] for x in s["intel"]))
        task=str(a.get("task","")).strip()[:80]
        if not task or a.get("reasonable") is not True: raise ValueError("委托需要与已知地点的情报有关，并写清可交付的目标。")
        # 同一地点同一目标已有未完结的委托：直接拦下，杜绝公会函与自挂单重复悬赏
        core=task.removeprefix(r["place"]).lstrip("：: ").strip()
        for j in s["jobs"]:
            if j["place"]==r["place"] and j["state"] in ("招募中","已约定","出勤","待签收","养伤"):
                old=j["task"].removeprefix(r["place"]).lstrip("：: ").strip()
                if old==core or (core and (core in old or old in core)):
                    raise ValueError(f"「{j['task']}」已在{j['state']}，同一件事不必重复悬赏。")
        if r["place"] not in task:task=r["place"]+"："+task
        days=a.get("days",2)
        if type(days)!=int or not 1<=days<=7:raise ValueError("请指定未来一至七天的交期。")
        recipient=a.get("recipient")
        if recipient and not any(p["id"]==recipient and p["status"]=="在店" for p in s["people"]):
            raise ValueError("交付对象不在店。")
        n=checked_amount(a,"n")
        if n<5: raise ValueError("公会最低悬赏为 5 银。")
        spend(s,n,"委托赏金托管");s["published"]+=1
        s["jobs"].append(dict(task=task,place=r["place"],reward=n,state="招募中",worker="",due=0))
        job=s["jobs"][-1]
        owner=next((x for x in s["people"] if x["id"]==a.get("beneficiary")),None)
        if owner and any(step["mode"]=="external" and not step["done"] and step["task"]==a.get("objectiveTask") for step in goal_record(owner)["steps"]):
            job["fulfills"]=[owner["id"],a["objectiveTask"]]
        job.update(source=r["text"],deadline=s["day"]+days,recipient=recipient)
        job["delivery"]="item" if a.get("delivery")=="item" else "report"
        job["product"]=str(a.get("product") or task)[:80]
        return f"公会封存 {n} 银赏金，张贴「{task}」。打烊时在店的冒险者会挑选委托。"
    if k in ("mediate","force"):
        e=s["event"]
        if not e: raise ValueError("眼下店内平静。")
        pair=[next((p for p in s["people"] if p["id"]==i),None) for i in (e["a"],e["b"])]
        if not all(pair):
            s["event"]=None;return "当事人已经离店，这场风波自行散了。"
        if k=="force":
            s["exposure"]+=1
            for x in pair:x["trust"]-=1
            # 曝光有代价也有回报：见识过力量的人要价更高，但再没人敢在店里闹事
            for x in pair:x["ask"]+=2
            s["peaceUntil"]=s["day"]+3
            msg="你单手举起整张橡木长桌，两人立即退开。窗边的谈话停了，有人记住了这件事。见识过这一手的人要价更高了——不过往后三日，店里没人再敢起争执。"
        else:
            side=a.get("side")
            for x in pair:x["trust"]+=(-2 if side in [v["id"] for v in pair] and x["id"]!=side else 1)
            s["stats"]=s.get("stats",{});s["stats"]["mediated"]=s["stats"].get("mediated",0)+1
            msg="你听完双方的理由，给出了裁定。"+("受委屈的一方冷着脸走开了几步。" if side in [v["id"] for v in pair] else "他们同意各让一步。")
        s["event"]=None
        return msg
    if k not in ("talk","bond"): raise ValueError("请说清要和谁交谈，或打算如何经营。")
    if p.get("hurtUntil",0)>s["day"] and p["visits"]>=1:
        p["patience"]=0
        return "「抱歉，伤口还疼，改日再聊。」对方欠了欠身，先回房歇着了。"
    receive_guest(s,p)
    if p["patience"]<=0: raise ValueError("对方今天已告辞休息，明日若还在店可再谈。")
    if k=="bond":
        bond=a.get("bond")
        threshold={"朋友":3,"师徒":5,"爱人":8,"仇人":0}.get(bond)
        if threshold is None: raise ValueError("请说清想结为哪种关系：朋友、师徒、爱人或仇人。")
        if p["trust"]<threshold and bond!="仇人": return "「等我们再熟一些，我会认真考虑。」"
        p["bond"]=bond
        if bond=="仇人":
            p["trust"]=-5
            if not p["staff"]:p["until"]=s["day"]+1
        elif not p["staff"]:
            # 交情再深也有自己的旅程：多住些日子，但总会辞行，之后作为老主顾偶尔回来
            p["until"]=s["day"]+{"朋友":5,"师徒":6,"爱人":8}[bond]
            p["regular"]=True
        return f"你与{p['name']}成为{bond}。"+("对方把行囊挪进客房，答应多住些日子——但旅程总有下一站。" if not p["staff"] and bond!="仇人" else "")
    # 重复话术按规范化前180字比对当日记忆，避免截断或换标点绕过；没有具体话术时不判重
    norm=lambda x:re.sub(r"[\s，。！？、,.!?]","",str(x))[:180]
    ut=norm(a.get("utterance",""))
    interested=a.get("interested") is True and (not ut or not any(norm(row[0])==ut for row in p["memory"]))
    p["visits"]+=1
    # 每人每天信赖净增最多 +2，关系要靠多天往来积累，不能一天刷到爱人
    gain=p.setdefault("trustGain",{"day":s["day"],"n":0})
    if gain["day"]!=s["day"]:gain.update(day=s["day"],n=0)
    add=int(interested) and gain["n"]<2
    if add:gain["n"]+=1
    p["trust"]+=int(add)
    p["patience"]=min(5,p["patience"]+(1 if interested else -1))
    line=a["line"].strip()[:240] if isinstance(a.get("line"),str) else ""
    # 台词清洗：模型爱在引号前带"某某：「…」"的说话人前缀，或漏掉收尾引号，这里统一修整
    line=re.sub(r"^[^「]{0,24}[：:]\s*(?=「)","",line).strip()
    if line.count("「")>line.count("」"):line+="」"
    # 破音校验：台词应是第一人称。系统报告腔（结论：/细节：等标签式行文）与
    # "某某说/对方如何/你盯着"的旁白一律退回保底旁白句，不再冒充人物台词
    if not line or p["name"] in line or re.search(r"(?:结论|细节|分析|理由|方案|建议|综上)\s*[:：]|结论已定|综上所述|推理过程",line) or re.search(r"对方(朝|把|想|说|看)|他(?:说|朝|把)|她(?:说|朝|把)|你(?:盯着|看着|望着|问起|一直)",line):
        line=f"{p['name']}听你说完，又把话题带回了{p['topic']}。"
    # 离店日每天最多延长一次
    if interested and not p["staff"] and p["until"] is not None and p["trust"]>=3 and p["until"]<s["day"]+9 and p.get("extendDay")!=s["day"]:
        p["until"]+=1;p["extendDay"]=s["day"]
        line+=" 对方把车票改到了晚一天。"
    if not p["detail"] and (p["trust"]>=2 or p["level"]>1):
        p["detail"]=str(a.get("detail") or f"把每次与人约定的事记在随身手册里。")[:100]
    if a.get("leave") is True and p["visits"]>=3 and not p["staff"]:p["patience"]=0
    if p.get("temper")=="急性子" and (a.get("offended") is True or (not interested and p["visits"]>=2 and p["patience"]<=1)):
        p["restUntil"]=s["day"]+2;p["patience"]=0
        line="「够了。你想问的我已经听明白了。」对方把杯子重重搁下，转过身去。"
    if p.get("temper")=="腼腆" and p["trust"]<2 and not re.search("悄悄|低声|私下|小声",a.get("utterance","")):
        first=re.split(r"(?<=[。！？])",line)[0]
        # 截首句后补上收尾引号，不再留半句悬着的「
        if first.count("「")>first.count("」"):first+="」"
        line=first
    if not p["patience"]:line+=" 对方合起行囊，今天的谈话告一段落。"
    p["memory"]=(p["memory"]+[[str(a.get("utterance",""))[:180],line]])[-8:]
    return line

def settle(s):
    gold_before=s["gold"]
    # 打烊前的全部收支在开头定格：结算中途会清空当日明细，先留存才能在报表里逐项列出
    prior_entries=list(s.get("cashEntries",[]))
    sales=[]; income=0
    crowd=min(4,sum(p["status"]=="在店" for p in s["people"])//2)
    for food,ingredient in MENU.items():
        price=s["prices"][food]
        demand=max(0,8+crowd-price)
        qty=min(s["stock"][ingredient],demand)
        s["stock"][ingredient]-=qty;income+=qty*price;sales.append(f"{food} {qty} 份")
    # 招牌菜按当日备好的成品出售，现做现卖，定价越高销量越少
    for dish in RECIPES:
        price=s["prices"].get(dish,12)
        qty=min(s["assets"].get(dish,0),max(0,11+crowd-price))
        if qty:
            s["assets"][dish]-=qty;income+=qty*price;sales.append(f"{dish} {qty} 份")
            if not s["assets"][dish]:del s["assets"][dish]
    # 成品当晚过期：卖不完的招牌菜打烊倒掉，逼玩家看客流定产量
    spoiled=[(d,n) for d,n in s["assets"].items() if d in RECIPES and n>0]
    spoil_note=""
    if spoiled:
        loss=sum(n*s["prices"].get(d,12) for d,n in spoiled)
        for d,_ in spoiled:del s["assets"][d]
        spoil_note=f" 卖不完的招牌菜倒掉了（{'、'.join(f'{d}{n}份' for d,n in spoiled)}），折损约 {loss} 银。"
    s["gold"]+=income
    fee=min(s["gold"],5);spend(s,fee,"维护")
    report=f"售出{'、'.join(sales)}，收入 {income} 银，灯油与维护 {fee} 银，打烊前其他净收支 {sum(n for _,n in prior_entries):+d} 银。"+spoil_note
    if s["event"]:report+=" 无人出面调解，两位当事人对驿站的信赖各减一。"
    for p in s["people"]:
        if s["event"] and p["id"] in [s["event"]["a"],s["event"]["b"]]:p["trust"]-=1
    # 招募中、已约定、养伤中的人都已有约在身，不能再被别的委托挑走
    reserved={i for j in s["jobs"] if j["state"] in ("招募中","已约定","养伤") for i in (j.get("party") or [j["worker"]]) if i}
    for j in s["jobs"]:
        if j["state"] in ("招募中","已约定"):
            # 交期是硬约束：截止日当天必须已经出发，当晚还没人接就注销
            if j.setdefault("deadline",s["day"]+3)<=s["day"]:
                j["state"]="已过期"
                if not j.get("sponsored"):
                    book(s,j["reward"],"无人出发退款")
                    report+=f" 「{j['task']}」无人及时出发，退还赏金 {j['reward']} 银。"
                else:
                    report+=f" 「{j['task']}」无人及时出发，公会来函注销了。"
                continue
            candidates=[p for p in s["people"] if not p["staff"] and not p.get("visitor") and p["status"]=="在店" and p["bond"]!="仇人" and p["id"] not in reserved and p.get("hurtUntil",0)<=s["day"]]
            team=[p for p in s["people"] if p["id"] in j.get("party",[]) and available(s,p,exclude=j)]
            if j.get("party"):
                if len(team)!=len(j["party"]):
                    j.pop("party");j["state"]="招募中";report+=" 有队员无法赴约，委托重新招募。";continue
                for member in team:member["status"]="出勤"
                # 行程至少走一晚：due 从 day+2 起算（换日后即次日之后），杜绝"出发即归来"当晚走完全程
                j.update(state="出勤",worker=team[0]["id"],due=min(j.get("deadline",s["day"]+2),s["day"]+2))
                report+=" "+ "、".join(member["name"] for member in team)+f"按约出发执行「{j['task']}」。"
            elif candidates:
                p=max(candidates,key=lambda x:(j["place"] in x["goal"],x["trust"],x["level"]))
                p["status"]="出勤";j.update(state="出勤",worker=p["id"],due=min(j.get("deadline",s["day"]+2),s["day"]+2))
                report+=f" {p['name']}揭走了「{j['task']}」。"
        # 失踪未过头七：还有三成机会带伤挣扎回来，在驿站养伤后再出发
        if j["state"]=="失踪" and s["day"]-j.get("lostDay",0)<7 and random.random()<0.3:
            team=[x for x in s["people"] if x["id"] in (j.get("party") or [j["worker"]]) and x["status"]=="失踪"]
            for member in team:
                # 生还离店日以当天和伤愈日为基数，避免旧离店日导致当晚就被清走
                member.update(status="在店",hurtUntil=s["day"]+2,until=max(member["until"] or 0,s["day"],s["day"]+2)+3)
            j.update(state="养伤",due=s["day"]+2,result=f"{'、'.join(x['name'] for x in team)}带伤从{j['place']}挣扎回村，在驿站养伤两日再出发。")
            report+=" "+j["result"]
        if j["state"]=="养伤" and j["due"]<=s["day"]:
            team=[x for x in s["people"] if x["id"] in (j.get("party") or [j["worker"]])]
            if all(x["status"]=="在店" for x in team):
                # 复出时截止日已到或已过：直接作废退款，不再让过期行程出发交付
                if s["day"]>=j.get("deadline",s["day"]+2):
                    j.update(state="已过期",result=f"养好伤时「{j['task']}」的截止日已过，公会注销了这单差事。")
                    for member in team:
                        member.update(status="在店",hurtUntil=s["day"]+1)
                        if member["until"]:member["until"]=max(member["until"],s["day"]+1)
                    if not j.get("sponsored"):book(s,j["reward"],"养伤过期退款")
                    report+=" "+j["result"]+(" 托管赏金已退还。" if not j.get("sponsored") else "")
                else:
                    for member in team:member["status"]="出勤"
                    j.update(state="出勤",due=min(j.get("deadline",s["day"]+2),s["day"]+2,s["day"]+1),result="伤养好了，队伍重新出发。")
                    report+=" "+ "、".join(x["name"] for x in team)+"伤愈，重新出发执行「"+j["task"]+"」。"
            else:
                j.update(state="已折损",result="有队员伤重难行，委托只好作废。")
                if not j.get("sponsored"):book(s,j["reward"],"伤重折损退款")
                report+=" "+j["result"]
    s.update(day=s["day"]+1,cash=0,cashEntries=[],published=0,shown=[],event=None,soldToday=0,actionsUsed=0)
    for p in s["people"]:
        p["patience"]=3;p["visits"]=0
        if p.get("hurtUntil",0)>s["day"]:p["patience"]=1
        if p["until"] and p["until"]<=s["day"] and p["status"]=="在店":
            p.update(status="离村",gone=s["day"]);report+=f" {p['name']}为{p['goal']}动身离村。"
    for j in s["jobs"]:
        if j["state"]=="出勤" and j["due"]<=s["day"]:
            p=next((x for x in s["people"] if x["id"]==j["worker"]),None)
            if not p:
                j.update(state="已折损",result="经办人不在名册上，委托只好作废。")
                if not j.get("sponsored"):book(s,j["reward"],"委托折损退款")
                report+=" "+j["result"];continue
            team=[x for x in s["people"] if x["id"] in (j.get("party") or [p["id"]])]
            # 出勤有风险：等级和准备降低风险，出事会延期、负伤，极少数一去不返
            risk=max(0.05,0.22-0.03*max(x["level"] for x in team))
            # 传闻接入风险：已查实属实的危险传闻抬高该地点失踪率，已辟谣的则降低
            verdict=next((e["status"] for e in s.get("notebook",[]) if e["place"]==j["place"] and e["status"] in ("属实","已辟谣")),None)
            if verdict=="属实":risk+=0.08
            elif verdict=="已辟谣":risk=max(0.03,risk-0.06)
            roll=random.random()
            if roll<risk*0.18:
                j.update(state="失踪",lostDay=s["day"],result=f"{p['name']}一行在{j['place']}失去音讯，逾期未归。")
                for member in team:
                    member.update(status="失踪",gone=s["day"])
                report+=f" 「{j['task']}」逾期无人归来：{'、'.join(x['name'] for x in team)}在{j['place']}失踪了。托管赏金封存待查。"
                note(s,"公会讣闻",j["result"]);continue
            if roll<risk*0.55:
                j["due"]=s["day"]+1
                hurt=random.choice(team)
                hurt["hurtUntil"]=s["day"]+2
                j["result"]=f"队伍在{j['place']}遇险，{hurt['name']}负伤，行程延后一天。"
                report+=" "+j["result"];continue
            # 交期是硬约束：行程一旦越过截止日，委托作废，不能无限拖下去
            if j["due"]>j.get("deadline",j["due"]):
                j.update(state="已过期",result=f"行程越过{j['place']}委托的截止日，公会注销了这单差事。")
                for member in team:
                    member.update(status="在店",hurtUntil=s["day"]+2)
                    if member["until"]:member["until"]=max(member["until"],s["day"]+1)
                if not j.get("sponsored"):book(s,j["reward"],"委托过期退款")
                report+=" "+j["result"]+(" 托管赏金已退还。" if not j.get("sponsored") else "")
                continue
            for member in team:
                member.update(level=member["level"]+1,status="在店",gear="公会铭纹护具")
                if member["until"]:member["until"]=max(member["until"],s["day"]+1)
            if j.get("sponsored") and not j.get("delivery"):
                canonical=next((r for r in RUMORS if r[0]==j["place"]),None)
                if canonical and canonical[2] in j["task"]:
                    item={"旧桥":"引路灯的灯芯","银林":"银林菌种","盐井":"盐井的符文拓片"}.get(canonical[0])
                    if item:j.update(delivery="item",product=item)
            # 采回银林菌种后，菌菇有了新货源，进价应声回落
            if j["place"]=="银林" and "菌" in j["task"] and not s.get("sporeFound"):
                s["sporeFound"]=True;supply(s)["菌菇"]=2
                note(s,"商路","银林菌种在村边试种成活，铜锤把菌菇进价降到 2 银。")
            if j.get("delivery")=="item":
                asset=j["product"];j["result"]=f"{p['name']}带回{asset}，已存入库房。"
            else:
                asset=j["task"]+"·交付凭据"
                j["result"]=f"{p['name']}已从{j['place']}回来，提交「{j.get('product',j['task'])}」的书面回执。"
            j["parcel"]=asset;j["state"]="待签收"
        if j["state"]=="待签收":
            p=next((x for x in s["people"] if x["id"]==j["worker"]),None)
            if not p:
                j.update(state="已折损",result="经办人不在名册上，委托只好作废。")
                if not j.get("sponsored"):book(s,j["reward"],"委托折损退款")
                report+=" "+j["result"];continue
            asset=j["parcel"]
            recipient=next((x for x in s["people"] if x["id"]==j.get("recipient")),None)
            if recipient and recipient["status"]!="在店":
                j.setdefault("waitSince",s["day"])
                # 收件人罹难、失踪，或离村超过三天：货物入库结清，不再永久卡死
                if recipient["status"] in ("罹难","失踪") or s["day"]-j["waitSince"]>=3:
                    s["assets"][asset]=1+s["assets"].get(asset,0)
                    j["result"]=f"{recipient['name']}未能签收，{asset}转入驿站库房。"
                else:
                    j["result"]=f"{asset}暂存公会，等待{recipient['name']}签收。"
                    continue
            elif recipient and recipient["status"]=="在店":
                receive(recipient,asset,1)
                j["result"]=f"{p['name']}将{asset}交给{recipient['name']}，当面签收。"
            else:s["assets"][asset]=1+s["assets"].get(asset,0)
            if "fulfills" in j:
                owner_id,task=j["fulfills"]
                owner=next((x for x in s["people"] if x["id"]==owner_id),None)
                if owner:
                    obj=goal_record(owner)
                    for step in obj["steps"]:
                        if step["task"]==task and not step["done"]:
                            step["done"]=True;obj["history"].append(task)
                    owner["helpResult"]=progress(owner)
            j["state"]="已交付";j["paidDay"]=s["day"]
            if j.get("favor"):
                p["trust"]+=1
                report+=f" {p['name']}办妥了代跑的差事，把回执拍在柜台上：「说两日就两日。」（信赖+1）"
            else:
                report+=f" {p['name']}交付「{j['task']}」，领取托管赏金 {j['reward']} 银，得到新护具。"
    # 经办费在交付循环之后入账：公会来函固定 6 银；自挂委托按赏金三成补贴，
    # 公会长为村子立单不再是一笔纯亏的投资
    for j in s["jobs"]:
        if j["state"]=="已交付" and not j.get("paid") and not j.get("favor"):
            fee=6 if j.get("sponsored") else max(3,j["reward"]//3)
            book(s,fee,"公会经办费" if j.get("sponsored") else "公会立单补贴");j["paid"]=True
            report+=f" 「{j['task']}」结清，{'公会经办费' if j.get('sponsored') else '立单补贴'} {fee} 银入账。"
            note(s,"公会",f"「{j['task']}」结清，{'公会经办费' if j.get('sponsored') else '立单补贴'}{fee}银已记入第{s['day']}日账本。")
    # 失踪七日仍无音讯，公会宣告罹难；名册上的人就此除名
    for j in s["jobs"]:
        if j["state"]=="失踪" and s["day"]-j.get("lostDay",s["day"])>=7:
            j.update(state="已折损",result=f"七日搜寻无果，公会宣告{j['place']}一行罹难。托管赏金转作抚恤。")
            for x in s["people"]:
                if x["id"] in (j.get("party") or [j["worker"]]) and x["status"]=="失踪":
                    x.update(status="罹难",gone=s["day"])
            report+=" "+j["result"];note(s,"公会讣闻",j["result"])
    for p in s["people"]:
        if p["status"]!="在店" or s["day"]%3:continue
        if p["bond"]=="师徒":
            p["level"]+=1;report+=f" 晨练后，{p['name']}的技艺升至 {p['level']} 级。"
        elif p["bond"] in ("朋友","爱人"):
            gift="麦芽" if p["bond"]=="朋友" else "菌菇"
            s["stock"][gift]+=2;report+=f" {p['name']}替你照看库房，送来了两份{gift}。"
    # 老主顾回头：结下关系的人偶尔回来小住，按交情带不同的回头礼，之后仍会辞行
    for p in s["people"]:
        if p["status"]=="离村" and p.get("regular") and p.get("bond")!="仇人" and random.random()<0.25:
            p.update(status="在店",until=s["day"]+random.randint(2,4),patience=3,visits=0)
            if p["bond"]=="朋友":
                if p.get("topic"):
                    # 朋友带回一条见闻：话题必须是像地名的短词才立情报，抽象话题只留在对话里，
                    # 免得"异火提炼"这类主题混进地点簿再被挂成委托
                    topic=p["topic"]
                    if len(topic)<=6 and not re.search(r"的|关于|争议|理论|如何|为何|是否|采集|提炼|追踪|修复|配制|实验|记录|配方|代价|方法|技巧",topic) and not any(r["place"]==topic for r in s["intel"]):
                        s["intel"].append(dict(place=topic,text=f"{p['name']}折回时捎来的见闻：{topic}一带最近不太平。",task="核实见闻"))
                        report+=f" {p['name']}办完了事又折回驿站，给你带回一条{topic}的见闻。"
                    else:
                        p["socialMemory"]=(p.get("socialMemory",[])+[f"{p['name']}折回驿站小住，在柜台边聊起{topic}的近况。"])[-8:]
                        report+=f" {p['name']}办完了事又折回驿站，在柜台边聊起{topic}的近况。"
                else:
                    report+=f" {p['name']}办完了事又折回驿站小住。"
            elif p["bond"]=="师徒":
                s["stock"]["麦芽"]=s["stock"].get("麦芽",0)+2
                report+=f" {p['name']}回来探望，顺手替你备了两份麦芽，还指点了几句手艺。"
            elif p["bond"]=="爱人":
                s["stock"]["蜂蜜"]=s["stock"].get("蜂蜜",0)+1
                p["socialMemory"]=(p.get("socialMemory",[])+[f"{p['name']}一进门就先到柜台找你，把路上的事细细说了一遍。"])[-8:]
                report+=f" {p['name']}回来了，捎来一份蜂蜜，在柜台边陪你说了许久的话。"
            else:
                gift=random.choice(("蜂蜜","香料","盐"))
                s["stock"][gift]=s["stock"].get(gift,0)+1
                report+=f" {p['name']}办完了事又折回驿站，捎来一份{gift}作谢礼。"
    # 大厅床位有限：住满后，萍水相逢又没聊过的人次日结账走人，名册不再无限膨胀
    guests=[p for p in s["people"] if not p["staff"] and p["status"]=="在店"]
    for p in sorted(guests,key=lambda x:(x["trust"],x.get("regular",False),len(x.get("memory",[])))):
        if len([q for q in guests if q["status"]=="在店"])<=9+s.get("bedBonus",0):break
        if p.get("regular") or p["trust"]>0 or p.get("memory") or any(p["id"] in (q.get("party") or [q["worker"]]) for q in s["jobs"] if q["state"] in ("招募中","已约定","出勤","待签收","养伤")):continue
        p.update(status="离村",until=None,gone=s["day"])
        report+=f" 客房住满了，{p['name']}结清账目，另寻宿处去了。"
    # 名册瘦身与关系解耦：没结契的离村者七天后归入旧档，只留摘要；结契的老主顾保留完整档案等待回头
    archive=s.setdefault("archive",[])
    keep=[]
    for p in s["people"]:
        gone_days=s["day"]-p.get("gone",s["day"])
        if p["status"]=="离村" and not p.get("regular") and gone_days>7:
            archive.append(dict(name=p["name"],role=p["role"],gone=p.get("gone"),bond=p["bond"],trust=p["trust"],
                                history=p.get("objective",{}).get("history",[])[-3:]))
            continue
        keep.append(p)
    s["people"]=keep
    if len(archive)>60:del archive[:-60]
    # 季账：每十日一季，季末收一笔随规模上涨的房租修缮；钱不够就欠账，下一季连本带利补收
    if s["day"]%10==0:
        rent=40+10*(s["day"]//10-1)+s.get("debt",0)
        paid=min(s["gold"],rent)
        if paid:spend(s,paid,"季末房租修缮")
        s["debt"]=rent-paid
        season=s["day"]//10
        delivered=sum(1 for j in s["jobs"] if j["state"]=="已交付" and j.get("paidDay",0)>(season-1)*10)
        if s["debt"]:
            report+=f" 第{season}季结算：房租修缮应缴 {rent} 银，只凑出 {paid} 银，欠下 {s['debt']} 银，下一季连本补收。"
        elif delivered>=3:
            s["bedBonus"]=s.get("bedBonus",0)+1
            report+=f" 第{season}季结算：房租修缮 {rent} 银。本季交付 {delivered} 件，公会拨了一笔修缮款，床位 +1。"
        else:
            report+=f" 第{season}季结算：房租修缮 {rent} 银。本季交付 {delivered} 件（满 3 件可获床位升级）。"
        note(s,"季账",f"第{season}季结束，房租修缮应缴{rent}银，实缴{paid}银，本季交付{delivered}件。")
    # 明细在全部收支落定后统一生成：打烊前的采购/托管/查证逐项列出，
    # 加上结算中新产生的维护、退款、经办费、房租，逐项可查，与合计必然相符
    day_entries=[["酒水零售",income]]+prior_entries+s.get("cashEntries",[])
    detail="、".join(f"{name}{amount:+d}" for name,amount in day_entries if amount)
    if detail:report+=" 明细："+detail+"。"
    # 当日合计按金币实际变化计算：季账、退款、经办费全部包含在内，账实必然相符
    report+=f" 当日合计净收支 {s['gold']-gold_before:+d} 银。"
    # 明日预告：以打烊后的状态为准——还在路上的队伍归期、未派出的委托死线、尚未辞行的停留期
    due_jobs=[f"{j['task']}（第 {j['deadline']} 日截止）" for j in s["jobs"] if j["state"] in ("招募中","已约定")]
    leaving=[f"{p['name']}（停留至第 {p['until']} 日）" for p in s["people"] if p["status"]=="在店" and p["until"]]
    returning=[f"{j['task']}（预计第 {j['due']} 日归来）" for j in s["jobs"] if j["state"] in ("出勤","失踪","养伤")]
    forecast=[]
    if returning:forecast.append("在途："+ "、".join(returning[:4]))
    if due_jobs:forecast.append("待派："+ "、".join(due_jobs[:4]))
    if leaving:forecast.append("停留："+ "、".join(leaving[:6]))
    if forecast:s["forecast"]="；".join(forecast)
    # 情报随交付进度自动更新：书记把新地点的线索送上门，不再挂在一个按钮后面
    intel_count=len(s["intel"])
    new_intel=learn(s)
    if len(s["intel"])>intel_count:report+=" 书记送来新线索："+new_intel
    # 三季将尽：第29日打烊时按交情、交付与讣闻拼一段结局，给一局游戏一个收尾
    if s["day"]==30 and not s.get("ending"):
        bonds=[p["name"]+"（"+p["bond"]+"）" for p in s["people"] if p["bond"] not in ("初识","仇人")]
        archived_bonds=[x["name"]+"（"+x["bond"]+"）" for x in s.get("archive",[]) if x["bond"] not in ("初识","仇人")]
        dead=[p["name"] for p in s["people"] if p["status"]=="罹难"]
        delivered=sum(1 for j in s["jobs"] if j["state"]=="已交付")
        stats=s.get("stats",{})
        ending=f"三十日过去，余烬驿站的灯还亮着。你一共交付了 {delivered} 件委托，库房剩 {s['gold']} 银。"
        ending+=f"这三十日里，你调解了 {stats.get('mediated',0)} 场风波，查实了 {stats.get('verified',0)} 条传闻，{s['exposure']} 次亮出真正的实力。"
        ending+=("与你结下交情的人："+ "、".join(bonds+archived_bonds)+"。" if bonds or archived_bonds else "这一段日子，你大多是独自守着柜台。")
        ending+=("公会讣闻栏上留着这些名字："+ "、".join(dead)+"。" if dead else "所幸名册上没有人永远缺席。")
        # 评级：把交付、结余、交情与讣闻折成一个总分，告诉玩家这一局玩得如何
        points=[
            (f"交付 {delivered} × 2",delivered*2),
            (f"结余 {s['gold']} 银，每满 20 银",s["gold"]//20),
            (f"交情 {len(bonds+archived_bonds)} × 3",len(bonds+archived_bonds)*3),
            (f"调解 {stats.get('mediated',0)} × 1",stats.get("mediated",0)),
            (f"查实 {stats.get('verified',0)} × 2",stats.get("verified",0)*2),
            ("出手 0 次" if not s["exposure"] else f"出手 {s['exposure']} × 2",s["exposure"]*2),
            ("讣闻 0 人" if not dead else f"讣闻 {len(dead)} × −4",-len(dead)*4),
            ("无欠账" if not s.get("debt",0) else f"欠账 {s['debt']} 银，每满 10 银",-(s.get("debt",0)//10)),
        ]
        # 零值项不再显示"+0 分"：没发生的事直说没发生
        fmt=lambda label,value:f"{label}：{'0 分' if not value else format(value,'+d')+' 分'}"
        score=sum(value for _,value in points)
        grade="S · 雨栖村因你而不同" if score>=60 else "A · 一方信赖的会长" if score>=40 else "B · 站稳脚跟的掌柜" if score>=22 else "C · 灯还亮着，路还长"
        ending+=f" 公会评级：{grade}（{score} 分）。雨还会再下，路还会再通。驿站的故事，暂且记到这里。"
        ending+="\n"+"\n".join(fmt(label,value) for label,value in points)
        s["ending"]=ending;note(s,"季账",ending);report+=" "+ending
    return report


def next_valid_help(s):
    """出队时跳过双方任一已不在店的条目，避免对合法的新指派抛旧队列的错。"""
    tasks=s.get("helpQueue",[])
    here={x["id"] for x in s["people"] if x["status"]=="在店"}
    while tasks:
        actor,guest=tasks.pop(0)
        if actor in here and guest in here and actor!=guest:
            return actor,guest
        note(s,"大厅见闻","排队的差事因当事人离店而作废。")
    return None

def assign_help(s,actor,targets):
    if not isinstance(targets,list) or not targets:raise ValueError("请指明要帮助谁。")
    here={x["id"]:x for x in s["people"] if x["status"]=="在店"}
    if actor not in here or any(t not in here or t==actor for t in targets):
        raise ValueError("请指定不同的在店人物。")
    if any(here[t].get("visitor")=="stranger" for t in targets):raise ValueError("蒙面客只想等雨停，没有托付差事。可以私下问问来历。")
    if here[actor]["bond"]=="仇人" and here[actor].get("nature")!="construct":return f"{here[actor]['name']}摇头拒绝了。"
    tasks=s.setdefault("helpQueue",[])
    scene=s.get("helpScene") or {}
    added=[]
    for t in targets:
        pair=[actor,t]
        if (scene.get("actor"),scene.get("guest"))!=(actor,t) and pair not in tasks:
            tasks.append(pair);added.append(here[t]["name"])
    if not added:return "差事已经在安排中。"
    line="已安排："+ "、".join(added)+"。"
    if scene:
        line+=f"大厅正在办理另一件差事，新安排从等候队列第 {len(tasks)-len(added)+1} 位起。 "
    else:
        nxt=next_valid_help(s)
        if nxt:line+=start_help(s,*nxt)
    return line

def goal_record(person):
    """The original purpose stays on the card. Track concrete work separately."""
    return person.setdefault("objective",dict(goal=person["goal"],steps=[],history=[]))

def pending_step(person):
    return next((step for step in goal_record(person)["steps"] if not step["done"]),None)

def progress(person):
    if person.get("visitor")=="stranger":return "这位客人只是暂时避雨，没有托付差事。"
    obj=goal_record(person)
    history=obj["history"]
    done="；".join(history) or "暂无已完成步骤"
    pending=[step["task"] for step in obj["steps"] if not step["done"]]
    return f"来意是{obj['goal']}。已办：{done}。"+("待办："+ "；".join(pending)+"。" if pending else ("登记的事项已办妥。" if history else "还需当面确认下一步。"))

def valid_task(task):
    if not isinstance(task,str):return False
    task=task.strip().strip("。；;").strip()
    if task.lower() in {"service","external","inventory","fit"}:return False
    return len(task)>=4 or task=="抄图"


def prepare_card(person,plan):
    if person.get("visitor")=="stranger":return
    obj=goal_record(person)
    # 已有步骤且没有新计划：不重复分解。带着新计划重新指派时，未办的外部步骤允许重分解，
    # 模型恢复后差事能从"永远需外援"变回可办；已办步骤原样保留，不重复办理
    redo=bool(obj["steps"]) and bool(plan)
    if obj["steps"] and not redo:return
    kept=[st for st in obj["steps"] if st["done"]] if redo else []
    obj["steps"]=[]
    # 统一按子句分解：库存子句绑定到采购同一本账，其余子句保留模型计划；
    # 模型越界（虚构物品或动作）的步骤退回子句原文，不再产出永远办不到的死任务
    goal=obj["goal"]
    clauses=goal_clauses(goal)
    for idx,clause in enumerate(clauses):
        # 重分解时跳过已办妥的子句，避免同一件事登记两遍
        if redo and any(st.get("source")==clause for st in kept):continue
        if "换蹄铁" in clause:
            obj["steps"].append(dict(task="托供应商联络蹄匠，用已交付的蹄铁为坐骑换装",source=clause,mode="fit",item="蹄铁",done=False))
            continue
        stock=next((item for item in ("干粮","蹄铁") if item in clause),None)
        if stock:
            n=3 if stock=="干粮" and re.search("三天|3天|三日",clause) else 1
            obj["steps"].append(dict(task=f"交付{n}份{stock}",source=clause,mode="inventory",item=stock,n=n,done=False))
            if "水" in clause:obj["steps"].append(dict(task="从厨房水桶灌满水囊",source=clause,mode="service",done=False))
            continue
        bound=[entry for entry in (plan if isinstance(plan,list) else [])
               if isinstance(entry,dict) and entry.get("clause")==idx and entry.get("mode") in ("service","external")
               and valid_task(entry.get("task"))]
        if not bound:
            physical=re.search(SERVICE_OK,clause)
            outside=re.search("外出|驿站打听|前往|购买|买到|铁匠|换蹄铁|补满|追踪",clause)
            bound=[dict(task=clause,mode="service" if physical and not outside else "external")]
        for entry in bound:
            task=entry["task"].strip().rstrip("。；;")[:160]
            mode=entry["mode"]
            if mode=="service" and not re.search(SERVICE_OK,task):
                task,mode=clause,"external"
            obj["steps"].append(dict(task=task,source=clause,mode=mode,done=False))
    if redo:obj["steps"]=kept+obj["steps"]
    obj["steps"].sort(key=lambda x:x["mode"]=="external")
    sync_received(person)

def receive(person,item,n):
    bag=person.setdefault("received",{})
    bag[item]=bag.get(item,0)+n
    sync_received(person)

def sync_received(person):
    obj=person.get("objective",{})
    for step in obj.get("steps",[]):
        if step["mode"]=="inventory" and not step["done"] and person.get("received",{}).get(step["item"],0)>=step["n"]:
            step["done"]=True
            # 交付即办妥：同步写入办事记录，避免历史与步骤状态脱节
            if step["task"] not in obj["history"]:obj["history"].append(step["task"])

def goal_clauses(goal):
    # "并"作连词才切分：排除"合并/吞并/兼并/归并"与"并不/并非/并未/并没/并列/并入/排并/存并/肩并"等词内用字
    parts=[c.strip() for c in re.split(r"[,，；;。]|并且|(?<![合吞兼归])并(?![不非未没列入排存肩])|(?:然后|接着|顺便|再)(?=[去查找补换打听准备购买前往追踪晾抄清核修缝洗灌])",goal) if c.strip()] or [goal]
    return [re.sub(r"^(并|并且|然后|接着|顺便|再)","",c).strip() for c in parts]


def available(s,p,exclude=None):
    """队员可用性：在店、非仇人、伤愈、且没有挂在其他待出发/在办委托上。"""
    if p["staff"] or p.get("visitor") or p["status"]!="在店" or p["bond"]=="仇人":return False
    if p.get("hurtUntil",0)>s["day"]:return False
    for j in s["jobs"]:
        if j is exclude:continue
        if j["state"] in ("招募中","已约定","养伤","出勤") and p["id"] in (j.get("party") or [j.get("worker")]):
            return False
    return True

def invite(s,a):
    jobs=[j for j in s["jobs"] if j["state"] in ("招募中","已约定") and j["place"]==a.get("place")]
    if len(jobs)>1:jobs=[j for j in jobs if j["task"]==a.get("task")]
    if len(jobs)!=1:raise ValueError("请指定公示板上一件仍在招募的委托。")
    j=jobs[0]; party=a.get("guests")
    if not isinstance(party,list) or not party:raise ValueError("请点明要邀请哪位冒险者。")
    party=list(dict.fromkeys(party))
    people={p["id"]:p for p in s["people"] if not p["staff"] and not p.get("visitor") and p["status"]=="在店"}
    if any(i not in people for i in party):raise ValueError("队员必须是仍在店内的冒险者。")
    if any(people[i]["bond"]=="仇人" for i in party):return "有人拒绝了邀约，队伍没有登记。"
    if any(not available(s,people[i],exclude=j) for i in party):
        raise ValueError("有人负伤未愈或已答应了别的委托，无法同时接下两件差事。")
    j.update(party=party,state="已约定")
    return "已确认同行："+ "、".join(people[i]["name"] for i in party)+f"。打烊时出发执行「{j['task']}」，托管赏金共 {j['reward']} 银。"

def start_help(s,actor,guest):
    people={x["id"]:x for x in s["people"] if x["status"]=="在店"}
    if actor not in people or guest not in people or actor==guest:
        raise ValueError("需要两位不同的在店人物。")
    if s.get("helpScene"):raise ValueError("大厅里已有一件正在处理的差事。")
    a,b=people[actor],people[guest]
    if a["bond"]=="仇人" and a.get("nature")!="construct":return f"{a['name']}摇头：「这件事你找别人吧。」"
    s["helpScene"]=dict(actor=actor,guest=guest,stage=0)
    if a.get("nature")=="construct":return f"萝茵拨过一枚黄铜签：「记下了，掌柜。先去{b['name']}那桌。」木指合拢，轻轻一响。"
    return f"{a['name']}应了一声，穿过大厅，在{b['name']}桌边停下。"

def advance_help(s):
    scene=s.get("helpScene")
    if not scene:return
    a,b=(next((x for x in s["people"] if x["id"]==scene[k]),None) for k in ("actor","guest"))
    if not a or not b:
        s["helpScene"]=None;return
    obj=goal_record(b)
    if not obj["steps"]:prepare_card(b,[])
    remaining=[st for st in obj["steps"] if not st["done"]]
    def deficit(st):
        return max(0,st["n"]-b.get("received",{}).get(st["item"],0))
    def possible(st):
        if st["done"]:return False
        if st["mode"]=="fit":return not scene.get("ambient") and (b.get("received",{}).get(st["item"],0)>0 or s["stock"].get(st["item"],0)>0)
        return st["mode"]=="service" or (st["mode"]=="inventory" and not scene.get("ambient") and s["stock"].get(st["item"],0)>=deficit(st))
    step=next((st for st in remaining if possible(st)),remaining[0] if remaining else None)
    if scene["stage"] and scene.get("stepIndex") is not None:step=obj["steps"][scene["stepIndex"]]
    if any(x["status"]!="在店" for x in (a,b)):
        line="一方已离开，桌边的差事只好暂且搁下。"
        s["helpScene"]=None
    elif scene["stage"]==0:
        task=step["task"] if step else "核对之前办妥的事项"
        line=f"{b['name']}请{a['name']}一起查看这件事：{task}。"
        scene["stage"]=1
        scene["stepIndex"]=obj["steps"].index(step) if step else None
    else:
        if not step:
            line=f"{b['name']}翻过办事记录，确认登记过的步骤都已完成。"
        elif step["mode"]=="inventory" and not possible(step):
            line=f"需要掌柜安排交付{step['n']}份{step['item']}，库房现有{s['stock'].get(step['item'],0)}份。"
        elif step["mode"]=="fit" and not possible(step):
            line="还不能换装，先由掌柜安排材料交付。"
        elif step["mode"]=="external":
            line=f"{a['name']}办到这里遇到阻碍：「{step['task']}」需要外部物资、情报或出勤，店内帮忙无法办妥。"
        else:
            if step["mode"]=="fit":
                # 换装材料：客人已收下的优先，否则从库房取一份，与采购同一本账
                if b.get("received",{}).get(step["item"],0)>0:b["received"][step["item"]]-=1
                else:s["stock"][step["item"]]-=1
                b.setdefault("fitted",[]).append(step["item"])
            if step["mode"]=="inventory":
                item,n=step["item"],deficit(step)
                s["stock"][item]-=n
                receive(b,item,n)
            if not step["done"]:
                step["done"]=True
                obj["history"].append(step["task"])
                # 帮忙有回报：每办妥一步，客人对驿站的信赖加一，并按性格道谢
                b["trust"]+=1
                thanks={"开朗":"嘿，这份人情我记下了！","急性子":"爽快，谢了。","腼腆":"……多谢，真的。","多疑":"这份情我记着，日后还。","风趣":"这可比炉火还暖。","一丝不苟":"掌柜，任务签上再添一笔。"}.get(b.get("temper"),"承你的情。")
                line=f"{a['name']}和{b['name']}办妥了「{step['task']}」。{b['name']}：「{thanks}」（信赖+1）"
            else:
                line=f"「{step['task']}」已经办妥，{a['name']}和{b['name']}复核了一遍。"
            for x,y in ((a,b),(b,a)):
                ties=x.setdefault("contacts",{})
                ties[y["id"]]=ties.get(y["id"],0)+1
        b["helpResult"]=progress(b) if obj["history"] else line
        upcoming=pending_step(b)
        if any(possible(st) for st in obj["steps"] if not st["done"]):
            scene["stage"]=0
            line+=" 两人接着办理下一项。"
        else:
            s["helpScene"]=None
            # 来意全部办妥：客人留一份谢礼再上路，投入有始有终
            if obj["steps"] and obj["history"] and not upcoming and not b["staff"] and not b.get("farewellGift"):
                b["farewellGift"]=True
                s["stock"]["盐"]=s["stock"].get("盐",0)+1
                line+=f" {b['name']}把一份盐留在柜台上作谢礼：「来意都办妥了，我也该继续赶路了。」"
            if upcoming and upcoming["mode"]=="inventory":
                line+=f" 待掌柜安排：{upcoming['item']}需{upcoming['n']}份，库房现有{s['stock'].get(upcoming['item'],0)}份。"
            if upcoming and upcoming["mode"]=="external" and step is not upcoming:
                line+=" 下一项需要外援："+upcoming["task"]+"。"
    for x in (a,b):x["socialMemory"]=(x.get("socialMemory",[])+[line])[-4:]
    note(s,"大厅见闻",line)
    if not s.get("helpScene") and s.get("helpQueue"):
        nxt=next_valid_help(s)
        if nxt:note(s,"大厅见闻",start_help(s,*nxt))

