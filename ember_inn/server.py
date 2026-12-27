"""Run with python ember_inn/server.py. Local single-player server."""
import argparse
import copy
import json
import os
import random
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from narrative.llm import Client, load_env, LlmError
import engine as g
import social

# 经营类动作：只要批次里含这些，整批原子提交，失败全部回滚，不再凭原句关键词判断
ECON={"stock","price","buy","sell","cook","gift","post","sponsor","invite","next","verifyRumor","mediate","force","bond","favor"}
# LLM 输出 kind 白名单：未知动作直接拒绝，不把非法输入透传给引擎
KINDS=ECON|{"talk","query","listen","intel","assist","message","unsupported"}

# 熔断按调用点分开：意图解析失败不牵连来客生成与目标分解；窗口 20 秒
_circuit={}
# 模型原始输出留痕：解析出意外动作时能直接回放定位是模型问题还是引擎问题
def log_ask(site,raw):
    try:
        with open(HERE/"server-asks.log","a",encoding="utf-8") as f:
            f.write(f"[{time.strftime('%m-%d %H:%M:%S')}] {site} {str(raw)[:2000]}\n")
    except OSError:pass

def ask(prompt,data,timeout=35,retries=1,site="intent"):
    if args.offline: raise ValueError("offline")
    if time.time()-_circuit.get(site,0)<20: raise ValueError("circuit open")
    client=Client(load_env(str(HERE.parent/".env")),timeout=timeout)
    try:
        raw=client.complete(prompt+" 只输出JSON对象。",json.dumps(data,ensure_ascii=False),
                            max_tokens=1200,retries=retries)
        if site=="intent":log_ask(site,raw)
        return json.loads(raw[raw.index("{"):raw.rindex("}")+1])
    except Exception as exc:
        # 只有模型链路故障才熔断；JSON 解析失败是单次输出问题，下一句照常解析
        if isinstance(exc,LlmError):_circuit[site]=time.time()
        # 失败原因落盘：模型链路出问题时能直接从日志定位，不用进程外复刻
        try:
            with open(HERE/"server-errors.log","a",encoding="utf-8") as f:
                f.write(f"[{time.strftime('%m-%d %H:%M:%S')}] ask({site}) {type(exc).__name__}: {str(exc)[:200]}\n")
        except OSError:pass
        raise

def guests(s):
    n=2 if s["day"]==1 else random.randint(1,2)
    # 名字查重连旧档一起算：换过名字的老客人不会以原名再世
    used={p["name"] for p in s["people"]}|{x["name"] for x in s.get("archive",[])}
    kinds=random.sample(range(3),n)
    stays=[random.choice([1,2,3,5]) for _ in kinds]
    try:
        cards=ask("为异世界余烬驿站随机创作成年旅客，依给出的职业顺序，每人一个具体、可在数日内推进的目的goal。goal只写一个行动目标，用单个短句（40字内），不要写以免/以便/从而等目的从句，不要逗号分号；细节留给对话展开。话题topic为12字内的短语。stay决定停留天数1-6。人名用2-3字原创中文名，不带姓氏后缀，不与used中的名字重复或近似。返回 {cards:[{name,goal,topic,stay}]}。",dict(roles=[g.TYPES[i][0] for i in kinds],used=sorted(used),seed=random.randrange(100000)),site="cast")["cards"]
        if len(cards)!=n or not all(all(isinstance(c[k],str) and c[k].strip() for k in ("name","goal","topic")) and type(c["stay"])==int for c in cards):raise ValueError()
        s["castMode"]="旅客由模型生成"
    except Exception:
        # 本地名册兜底：不重复抽名，按顺序取未用过的，杜绝同批撞名
        pool=[x for x in g.NAMES if x not in used]
        random.shuffle(pool)
        cards=[dict(name=pool[i%len(pool)] if pool else "旅人",goal=random.choice(["查访失踪的旧桥灯匠","参加银林的收获祭","寻找盐井商队的下落"]),topic=random.choice(["商路","药草","古代遗物"]),stay=t) for i,t in enumerate(stays)]
        s["castMode"]="旅客由本地名册生成"
    for k,c in zip(kinds,cards):
        # 名字收敛：超长或与在册者过近就弃用。优先模型名，其次本地名册，最后姓氏+字号组合；
        # 三级都要求与在册者互不包含，名册用尽也不叠"·2"后缀
        c["name"]=re.sub(r"\s+","",str(c["name"]))[:12]
        clash=lambda n:any(n in u or u in n for u in used)
        if not c["name"] or len(c["name"])>7 or clash(c["name"]):
            c["name"]=next((x for x in g.NAMES if x not in used and not clash(x)),None)
        if not c["name"]:
            surnames="沈顾陆苏秦江谢霍裴祁燕楚郁蔺"
            givens=["晚舟","听雨","拾遗","望舒","既明","南絮","北顾","沉璧","疏影","惊蛰","云归","雪见","青梧","长庚","少微","玉衡","紫苏","决明","南星","照野","栖梧","砚冰","听澜","拾穗","霜序","白露","谷雨","开阳","摇光","天璇"]
            combos=[a+b for a in surnames for b in givens if a+b not in used and not clash(a+b)]
            random.shuffle(combos)
            c["name"]=combos[0] if combos else "旅人"
        used.add(c["name"])
        goal=str(c["goal"])[:180]
        # 目的从句并入主句：目的状语不是独立步骤，避免分解出"以免失效"这类办不了的死任务
        goal=re.split(r"[，,；;。]|以免|以便|从而|好在|用来",goal)[0].strip() or str(c["goal"])[:180]
        c.update(type=k,stay=min(6,max(1,c["stay"])),goal=goal,topic=str(c["topic"])[:40])
    g.arrive(s,cards)
    social.arrive(s)

def local(s,p,t):
    if m:=re.fullmatch(r"查证传闻 (r[0-9]+)",t):return dict(kind="verifyRumor",key=m[1])
    if t in ("打听桌边传闻","私下打听桌边传闻","低声询问来历"):return dict(kind="listen")
    if t=="打听情报" and p.get("visitor"):return dict(kind="listen")
    if p.get("nature")=="construct":
        if re.fullmatch(r"(?:你)?(?:手上|现在|目前)?(?:有|在忙|在做|还有)(?:什么|哪些)(?:差事|任务|事情)?[啊呢？?。]*",t):
            ids={x["id"]:x["name"] for x in s["people"]}
            scene=s.get("helpScene") or {}
            current=ids.get(scene.get("guest")) if scene.get("actor")==p["id"] else None
            queue=[ids[guest] for actor,guest in s.get("helpQueue",[]) if actor==p["id"]]
            line=f"我正在照应{current}。" if current else "手上的任务签是空的。"
            return dict(kind="talk",line="掌柜，"+line+("接下来去找"+"、".join(queue)+"。" if queue else ""))
    m=re.fullmatch(r"(?:我让|请|让|叫|安排)?(酒馆执事魔偶|执事魔偶|魔偶|服务员|萝茵|你)(?:现在|可以)?(?:去|来)?(?:帮助|帮忙照应|帮一下|帮帮|帮|照应)(.+?)(?:了)?[。！!]?",t)
    if m and not re.search("别|如果|要是|能否|吗|[?？]",t):
        actor=p if m[1]=="你" else next((x for x in s["people"] if x.get("nature")=="construct"),None)
        if not actor:raise ValueError("执事魔偶眼下不在店里。")
        ids=[]
        for label in re.split(r"和|还有|以及|、|跟",m[2]):
            matches=[x for x in s["people"] if x["status"]=="在店" and label in (x["name"],x["role"],x["role"].removeprefix("游"))]
            if len(matches)>1:raise ValueError("请写明客人的名字。")
            if not matches:break
            ids.append(matches[0]["id"])
        else:return dict(kind="assist",actor=actor["id"],guest=ids[0],guests=ids)
    if p.get("helpResult") and re.fullmatch(r"(?:你的)?(?:问题|事情|事)(?:都)?(?:解决|处理好|办好)了吗[？?。]?",t):
        return dict(kind="query",subject="progress")
    if re.fullmatch(r"(?:(?:萝茵|缇娅|铜锤|服务员|掌柜)[，、])?(?:(?:收拾柜台|收拾桌椅|收工|关门)[，、]?)?(?:那就|今天|现在|可以)?打烊(?:吧|了|结算)?[。！!]?",t) and not re.search("别|不要|暂不|如果|能否|能不能|先不|不急",t):
        return dict(kind="next")
    if t=="打听近况" and p["status"]!="在店":return dict(kind="query",subject="whereabouts")
    if m:=re.fullmatch(r"托(.+?)跑一趟(.+)",t):
        friend=next((x for x in s["people"] if x["name"]==m[1] and x["status"]=="在店"),None)
        if not friend:raise ValueError("请点明一位在店的朋友。")
        return dict(kind="favor",target=friend["id"],place=m[2])
    if m:=re.fullmatch(r"邀请(.+?)接取(.+)",t):
        guest=next((x for x in s["people"] if x["name"]==m[1] and x["status"]=="在店"),None)
        job=next((j for j in s["jobs"] if j["task"]==m[2] and j["state"] in ("招募中","已约定")),None)
        if not guest or not job:raise ValueError("请点明在店的冒险者与公示板上仍在招募的委托。")
        return dict(kind="invite",place=job["place"],task=job["task"],guests=[guest["id"]])
    for r in s["intel"]:
        if t==f"悬赏12银，去{r['place']}{r['task']}":return dict(kind="post",place=r["place"],task=t.split("，去")[1],n=12,reasonable=True)
    return rule_action(t)

# 意图→动作的唯一正则表：按钮原句、离线降级、模型失败后的兜底共用这一张表，
# 语气词（吧/了/啊/呢）统一容忍，不再出现"多一个吧字就变闲聊"的三套覆盖面
def _rules():
    menu="|".join(list(g.MENU)+list(g.RECIPES));supply="|".join(g.SUPPLY)
    return [
        (r"打烊|打烊结算|结束营业",lambda m:dict(kind="next")),
        (r"打听情报|查看新情报",lambda m:dict(kind="intel")),
        (r"承接公会来函",lambda m:dict(kind="sponsor")),
        (r"居中调解",lambda m:dict(kind="mediate")),
        (r"亲自出手震住双方",lambda m:dict(kind="force")),
        (rf"采购\s*(\d+)\s*份?({supply})",lambda m:dict(kind="stock",n=int(m[1]),item=m[2])),
        (rf"({menu})定价\s*(\d+)\s*银?",lambda m:dict(kind="price",item=m[1],n=int(m[2]))),
        (r"出(\d+)银买(.+)",lambda m:dict(kind="buy",n=int(m[1]),item=m[2])),
        (r"卖出(\d+)份(.+)",lambda m:dict(kind="sell",n=int(m[1]),item=m[2])),
        (r"结为(朋友|师徒|爱人|仇人)",lambda m:dict(kind="bond",bond=m[1])),
        (rf"(?:请你(?:喝|吃)(?:一)?(?:杯|碗|份)|送你(?:一)?(?:杯|碗|份))({menu})",lambda m:dict(kind="gift",item=m[1],n=1)),
        (rf"做(\d+)份({menu})",lambda m:dict(kind="cook",n=int(m[1]),item=m[2])),
    ]
RULES=_rules()
def rule_action(t):
    core=re.sub(r"[吧了啊呢。！!]+$","",t.strip())
    for pat,build in RULES:
        if m:=re.fullmatch(pat,core):return build(m)
    return None

PROMPT="""你是异世界村庄酒馆的意图解析器。柜台对象 selected 默认是说话对象，点名其他在场者可用 target 填实际id（必须是id原值，不得填人名）。逐一识别明确要求的动作。多个独立动作使用actions数组，每项具有kind和可选target，按先后顺序；条件未满足的未来计划不可提前执行。纯询问、假设、否定只能读取或交谈；要求先报价再决定时不要执行交易。明确指派一位在店角色去帮助另一位，用kind=assist、actor与guest各填对应id；多个受助人全部按顺序放入guests数组；含糊时追问。指名招募、请工作人员去邀请指定客人接已有委托用invite(place,task,guests为冒险者id数组)。询问余额库存售价或采购报价用query(subject=ledger)，询问委托/队员用query(subject=jobs)，询问某人近况或工作结果用query(subject=progress,target)，关系用query(subject=bond,target)。传达具体信息用message(actor为传话人的id,guest为收信人id,message为转达原文)，请客、赠送已有库存或请喝一杯用gift(target收礼人,item,n默认1)，先使用成品资产，否则菜单按原料现做现送，已知库存外的东西不可凭空送出。明确试做菜品用cook(item,n消耗份数，招牌菜每种原料各耗n份)。招牌菜可price定价、打烊时按成品出售。收拾柜台、关门熄灯是明确打烊的叙述，不另列unsupported。未提供可执行机制的操作返回unsupported并说明限制，不得通过talk声称办妥。已承诺和已完成有区别。询问个人见闻、打听村里传闻、试探真实身份用listen(target)，问对方为什么在意某话题、来意或目的也用listen(target)，书记的公会公函用intel，两者有别。委托核实手记中的传闻用verifyRumor(key)。请已结为朋友/师徒/爱人的在店客人代跑一处情报地点用favor(target为该人id,place为情报地点)，这是交情专属的差事，不占公示位。talk须按voice行文；公开闲谈禁止编造情报、猜身份或代替listen揭密。性格触犯禁忌或粗暴重复盘问可填offended=true，普通礼貌提问不要冒犯。可选kind: talk,stock(采购suppliers中的原料和补给),price(调整菜单或招牌菜价格),buy(购买该人实际持有物),sell(把assets里的成品或物件卖给铜锤,item,n默认1),intel(向公会要情报),post(自拟委托),sponsor(代发来函),bond(主动提议关系),mediate,force(明确展现力量),next(明确结束营业)。物品名item必须逐字取自以下词表，不带类别前缀：采购原料=麦芽/菌菇/干粮/蹄铁/蜂蜜/盐/香料；菜单=麦酒/菌汤；招牌菜=蜜烤菌菇/香料炖汤/盐渍干粮；其余物件逐字取自assets或该人goods。数量与金额一律用字段n（正整数）：buy的n是出价银数，sell/cook/gift/stock的n是份数，post的n是赏金银数；不得改用price、amount、count等其他字段名。post的place可来自公会情报或在店人物来意里确实提过的地点。调查同一座桥的通行状况也属于桥上情报相关的委托。若交付就能完成某人objective中的外部步骤，同时填beneficiary=id与objectiveTask=原步骤逐字。填成果product(物件名或情报主题)、delivery(item或report)，填days(距离截止日几天，默认2)、recipient(明确交付第三人时填id，否则省略)、place、task(具体目标)、n赏金、reasonable布尔值，仅情报支持且目标具体可执行才true。bond必须填bond字段，值为朋友/师徒/爱人/仇人四选一；玩家没有明说想结为哪一种关系时用talk追问，不得自行猜测或代填。调解时side可填偏袒的一方id。talk时以对方身份写第一人称line，只用「」包裹说出口的话，禁止任何第三人称旁白（如"你盯着那本笔记"），不得出现对方自己的名字；优先回应具体问题，结合记忆；不得编造或声称执行移动、资金、委托或物品变化，不得擅知老板秘密。interested为是否切合其目的或有实质新意，重复套话为false；若该人因目的已尽不愿再聊可leave=true；detail仅为追加一个不改变已有经历的小习惯。禁止替玩家行动。"""
# 本地接待的固定问答：在线降级与离线共用，全部是不依赖模型的确定性回复
def local_fallback(s,p,t):
    if re.fullmatch(r"(?:你好|您好|早上好|晚上好|打个招呼|随便聊聊)[啊呀。！!]*",t):
        return dict(kind="talk",line=f"「掌柜好。我正想着{p['topic']}呢。」")
    if re.fullmatch(r"(?:最近|村里|你)?(?:有|听说过|听说)(?:什么|哪些)?(?:风声|传闻|消息)[吗呢？?。]*",t):
        return dict(kind="listen")
    if re.fullmatch(r"(?:查|查看|看看|查询)(?:账本|库存|余额|采购报价)[？?。]?",t):
        return dict(kind="query",subject="ledger")
    # 兜底是闲聊而不是报错：降级时客人照样应答，只是听不明白复杂指令，状态栏已注明本地接待
    return dict(kind="talk",line=f"「掌柜，我这会儿满脑子都是{p['topic']}。要说店里的安排，等我缓过神再细聊。」")

def interpret(s,p,t):
    a=local(s,p,t)
    if a:return a,p
    # 按钮话题句确定性应答：话题与来意由同一模型生成、经常互相矛盾（话题"避雨洞"来意"巡逻"），
    # 交给意图模型会串人、误判成打听；这里直接按来意第一人称作答，在线离线同一句
    if t.rstrip("？?。！!")=="你为什么这么在意"+p["topic"]:
        a=dict(kind="talk",interested=True,line=f"「我来这里，是想{p['goal']}。」")
        a["utterance"]=t
        return a,p
    # 离线不请求模型，直接走本地接待；状态栏如实标注，不显示"稍后重试"
    if args.offline:
        s["dialogMode"]="本地接待（离线模式）"
        a=local_fallback(s,p,t);a["utterance"]=t
        return a,p
    ctx=dict(selected={k:p.get(k) for k in ("name","id","role","temper","trust","bond","patience","topic","goal","goods","ask")}|{"memory":p.get("memory",[])[-3:]},voice=social.VOICES.get(p.get("temper")),notebook=s.get("notebook",[])[-12:],words=t,present=[{k:x[k] for k in ("name","id","role","topic","goal","goods","ask")} | {"objective":x.get("objective"),"recent":x.get("socialMemory",[])[-2:]} for x in s["people"] if x["status"]=="在店"],intel=s["intel"],event=s["event"],prices=s["prices"],stock=s["stock"],suppliers=g.supply(s),gold=s["gold"],assets=s["assets"],jobs=s["jobs"],news=s["log"][-8:],day=s["day"])
    try:
        a=ask(PROMPT,ctx,timeout=30,retries=1)
        if not isinstance(a.get("kind"),str) and not isinstance(a.get("actions"),list):raise ValueError()
        s["dialogMode"]="模型对话"
    except Exception as exc:
        # 链路故障或熔断已开：走本地接待，客人照样应答，状态栏注明原因；
        # 单次的输出格式意外：直接报错让玩家重试，不把状态栏谎报成"模型暂不可用"
        if not isinstance(exc,LlmError) and time.time()-_circuit.get("intent",0)>=20:
            raise ValueError("模型这次没有给出可执行的安排，请再递一次，或换用页面上的操作按钮。")
        wait=max(0,int(20-(time.time()-_circuit.get("intent",0))))
        s["dialogMode"]=f"本地接待（模型暂不可用，{wait}秒后重试）" if wait else "本地接待"
        a=local_fallback(s,p,t)
    a["utterance"]=t
    return a,p

# 物品词表：采购原料、菜单、招牌菜、职业装备；模型输出带类别前缀或夹带说明时按最长词收敛
ITEM_WORDS=sorted(set(g.SUPPLY)|set(g.MENU)|set(g.RECIPES)|{t[1] for t in g.TYPES},key=len,reverse=True)
ITEM_KINDS={"stock","price","buy","sell","cook","gift"}
def normalize_action(s,a,p):
    """把模型输出的动作收敛到引擎认识的样子：名字换id、字段别名归一、物品名取词表原词。"""
    if not isinstance(a,dict):return a
    kind=a.get("kind")
    # target 填了人名：在店者唯一命中才换成 id，重名或不在店交给执行层报错
    tgt=a.get("target")
    if isinstance(tgt,str) and tgt and not any(x["id"]==tgt for x in s["people"]):
        matches=[x for x in s["people"] if x["status"]=="在店" and (x["name"]==tgt or tgt in x["name"])]
        if len(matches)==1:a["target"]=matches[0]["id"]
    if kind=="bond":
        # 模型爱用 type/relationship 之类的字段名：值在四个关系词里就归到 bond
        if a.get("bond") not in ("朋友","师徒","爱人","仇人"):
            for v in a.values():
                if v in ("朋友","师徒","爱人","仇人"):a["bond"]=v;break
        if a.get("bond") not in ("朋友","师徒","爱人","仇人"):
            raise ValueError("请说清想结为哪种关系：朋友、师徒、爱人或仇人。")
    if kind=="buy":
        # 出价必须是正整数：模型把金额写进 price/amount，或把 n 当成件数（恒为1）时，取金额字段归到 n
        alt=next((a[k] for k in ("price","amount","bid","silver") if type(a.get(k))==int and a[k]>0),None)
        if alt is not None and (type(a.get("n"))!=int or a["n"]==1):a["n"]=alt
    if kind in ITEM_KINDS:
        item=a.get("item")
        if isinstance(item,str):
            item=item.strip()
            pool=(list(g.supply(s)) if kind=="stock" else list(g.MENU)+list(g.RECIPES) if kind in ("price","cook")
                  else [p.get("goods")] if kind=="buy" else list(s["assets"]) if kind=="sell"
                  else list(s["assets"])+list(g.MENU)+list(g.RECIPES)+list(g.SUPPLY))
            if item not in pool:
                hit=next((w for w in ITEM_WORDS if w and w in item and w in pool),None)
                if hit:a["item"]=hit
    return a

def prepare_goals(s,ids,request=None):
    # 带着明确指派时，未办的外部步骤也允许重新分解：模型恢复后差事能重新变得可办
    people=[p for p in s["people"] if p["id"] in ids and p.get("visitor")!="stranger"
            and (not g.goal_record(p)["steps"] or (request and any(st["mode"]=="external" and not st["done"] for st in g.goal_record(p)["steps"])))]
    if not people:return
    try:
        plans=ask("把每个既定来意分解成1-4个短行动，保留原目标每个部分。优先列店内两人免费可实际完成的service，例如晾药、清点、抄图、准备场地；需购物、找外出人物、情报未证实或旅行的步骤必须external。请按request中明确指定的地点、对象或步骤办理，保持原措辞。禁止凭空获得物资或虚构其他人的承诺。物品只认白名单：麦芽、菌菇、干粮、蹄铁、蜂蜜、盐、香料、麦酒、菌汤、蜜烤菌菇、香料炖汤、盐渍干粮；service只认店内动作：晾晒、烘干、抄录、整理、清点、翻译、核对、修补、缝补、清洗、准备场地、灌满水囊。白名单外的物品或动作一律external。按clauses数组的每一项逐一覆盖，clause为从0开始的整数下标。返回{plans:{人物id:[{clause,task,mode}]}}。",dict(people=[{k:p[k] for k in ("id","goal","role")} | {"clauses":g.goal_clauses(p["goal"])} for p in people],request=request),site="goals").get("plans",{})
    except Exception as exc:
        plans={}
        # 分解失败不静默：全部子句会退回原文（多为需外援），提示玩家可稍后重新指派再分解
        if isinstance(exc,LlmError):
            g.note(s,"大厅见闻","差事没能细分成店内可办的步骤（模型暂不可用），先按来意原文登记；稍后重新指派可再分解。")
    for p in people:g.prepare_card(p,plans.get(p["id"],[]) if isinstance(plans,dict) else [])

def answer(s,p,a):
    sub=a.get("subject")
    if sub=="progress":
        missions=[j for j in s["jobs"] if p["id"] in (j.get("party") or [j["worker"]])]
        return g.progress(p)+(" 公会记录："+ "；".join(j["task"]+" · "+j["state"] for j in missions) if missions else "")
    if sub=="bond":return f"{p['name']}和你是{p['bond']}。信赖 {p['trust']}。"
    if sub=="whereabouts":
        missions=[j for j in s["jobs"] if p["id"] in (j.get("party") or [j["worker"]])]
        latest=next((j for j in reversed(missions) if j["state"] in ("出勤","失踪","已折损","待签收")),None)
        if p["status"]=="出勤":
            return f"书记翻着出勤簿：{p['name']}正在执行「{latest['task'] if latest else '外勤'}」，预计第 {latest['due'] if latest else s['day']+1} 日回村。"
        if p["status"]=="失踪":
            return f"书记压低声音：{p['name']}一行在{latest['place'] if latest else '野外'}失去音讯，第 {latest.get('lostDay',s['day']) if latest else s['day']} 日起未归。公会已派人沿路搜寻，七日内仍有生还的可能。"
        if p["status"]=="罹难":
            return f"书记合上名册：{p['name']}的名字已列入讣闻。{latest['result'] if latest else ''}"
        if p["status"]=="离村":
            return f"{p['name']}已动身去{p['goal']}。"+("交情还在，办完事说不定会回来坐坐。" if p.get("regular") or p.get("objective",{}).get("history") else "山水有相逢。")
        return g.progress(p)
    if sub=="jobs":
        names={x["id"]:x["name"] for x in s["people"]}
        entries=[]
        for j in s["jobs"]:
            team="、".join(names[i] for i in (j.get("party") or [j["worker"]]) if i)
            fields=[j["task"],j["state"],f"{j['reward']}银",team or "尚无人接取",j.get("result","")]
            if j.get("paid"):
                fee=6 if j.get("sponsored") else max(3,j["reward"]//3)
                fields.append(("公会经办费" if j.get("sponsored") else "立单补贴")+f"{fee}银已入账")
            entries.append(" · ".join(filter(None,fields)))
        return "；".join(entries) or "公示板上尚无委托。"
    return f"账面 {s['gold']} 银。"+ "；".join(f"{k}存量{v}份，进价{cost}银" for k,cost in g.supply(s).items() for v in [s["stock"].get(k,0)])+"。菜单："+ "、".join(f"{k}{v}银" for k,v in s["prices"].items())+"。"

def execute(s,a,p,text):
    if not isinstance(a,dict):raise ValueError("动作格式有误，请重新描述。")
    here={x["id"]:x for x in s["people"] if x["status"]=="在店"}
    if a.get("target"):
        if a["target"] not in here:raise ValueError("无法确认对象，请写出在店人物姓名。")
        p=here[a["target"]]
    kind=a["kind"]
    if kind in ("price","post","buy","sell","invite","stock") and re.search(r"(?:\d|[一二三四五六七八九十百])\s*(?:枚)?金(?:币)?",text):
        raise ValueError("驿站只以银结算。请用银确认金额；已有委托的赏金可在公示板核对。")
    if kind=="buy" and type(a.get("n"))!=int:
        raise ValueError("请写明出价多少银，例如：出10银买"+str(p.get("goods") or "货物")+"。")
    if kind in ("talk","bond","listen") and p.get("restUntil",0)>s["day"]:return f"{p['name']}还在气头上，暂时不肯开口。"
    if kind=="listen":
        g.receive_guest(s,p)
        speech,hint=social.probe(s,p,text)
        # 打听有来有回：问出线索、揭破身份或答上来意，对方对驿站信赖+1（与交谈共用每日+2上限），
        # 蒙面客不再只能靠请客刷信赖；被挡回或没线索时不涨
        if speech:
            gain=p.setdefault("trustGain",{"day":s["day"],"n":0})
            if gain["day"]!=s["day"]:gain.update(day=s["day"],n=0)
            if gain["n"]<2:gain["n"]+=1;p["trust"]+=1
        # 打听不磨耐心：问正经事不该被请出门，耐心保持不变；被挡回也不额外惩罚
        # 只有人物台词进"按口吻说一遍"；旁白是写给玩家的提示，不参与改写
        if speech and not args.offline and p["status"]=="在店":
            try:
                voiced=ask("你是酒馆里的一位客人，以第一人称按voice性格把reply的信息用自己的口吻说给掌柜听。不添新情报、不猜身份、不声称执行任何操作、不用第三人称旁白，60字以内。返回{line}。",
                           dict(voice=social.VOICES.get(p.get("temper")),name=p["name"],words=text,reply=speech),
                           timeout=15,retries=1,site="listen").get("line")
                # 破音校验：模型写成旁白（提到自己的名字、"对方/他说"或对玩家的镜头描写）就退回模板台词
                if isinstance(voiced,str) and voiced.strip() and p["name"] not in voiced and not re.search(r"对方|他说|她说|朝隔桌|瞥了一眼|你(?:盯着|看着|望着|一直)",voiced):
                    speech=voiced.strip()[:180]
            except Exception:pass
        line=(speech+" "+hint).strip() if hint else speech
    elif kind=="verifyRumor":line=social.investigate(s,a.get("key"))
    elif kind=="query":line=answer(s,p,a)
    elif kind=="unsupported":raise ValueError("这件事目前无法直接执行。可以委派店内协助、传话、邀请冒险者或发布委托。")
    elif kind=="invite":line=g.invite(s,a)
    elif kind=="gift":
        item=a.get("item")
        n=g.checked_amount({"n":a.get("n",1)},"n")
        stored=min(n,s["assets"].get(item,0))
        needed=n-stored
        # 先用成品，不够就现做：菜单按原料，招牌菜按配方双原料
        raws=[g.MENU[item]] if item in g.MENU else list(g.RECIPES[item]) if item in g.RECIPES else [item]
        if any(s["stock"].get(r,0)<needed for r in raws):raise ValueError(f"店里没有足够的{item}。")
        if stored:
            s["assets"][item]-=stored
            if not s["assets"][item]:del s["assets"][item]
        # 资产够用时 needed=0，不再进扣原料循环，避免非食材资产 KeyError
        if needed>0:
            for r in raws:s["stock"][r]=s["stock"].get(r,0)-needed
        g.receive(p,item,n)
        # 送两种不同的东西才算两份人情：同一天请第二杯麦酒不涨信赖，请了酒再送菜才涨；
        # 每日至多+2，蒙面客"一杯酒一份菜"正好探出身份
        got=p.setdefault("giftKinds",{"day":s["day"],"items":[]})
        if got["day"]!=s["day"]:got.update(day=s["day"],items=[])
        if item not in got["items"] and len(got["items"])<2:
            got["items"].append(item);p["trust"]+=1
        # 收礼人按自己的性格回话，而不是只有一张库房回执
        reply={"开朗":"嘿，这杯我记下了！","急性子":"爽快。谢了。","腼腆":"……多谢。","多疑":"无功不受禄，你图什么？","风趣":"这可比传闻实在多了。","一丝不苟":"掌柜，任务签上又添一笔人情。"}.get(p.get("temper"),"承你的情。")
        line=f"你把{n}份{item}送给{p['name']}。{p['name']}：「{reply}」"
        p["socialMemory"]=(p.get("socialMemory",[])+[line])[-8:]
    elif kind=="cook":
        item=a.get("item")
        raws=[g.MENU[item]] if item in g.MENU else list(g.RECIPES[item]) if item in g.RECIPES else None
        if not raws:raise ValueError("厨房能做："+"、".join(list(g.MENU)+list(g.RECIPES))+(f"；不认得「{item}」" if item else ""))
        n=g.checked_amount(a,"n")
        if any(s["stock"].get(r,0)<n for r in raws):raise ValueError("厨房原料不足："+"、".join(raws))
        for r in raws:s["stock"][r]-=n
        s["assets"][item]=s["assets"].get(item,0)+n
        line=f"厨房用掉{'、'.join(f'{n}份{r}' for r in raws)}，做好{n}份{item}，已记入资产。"
    elif kind=="message":
        src=here.get(a.get("actor"));dst=here.get(a.get("guest"));msg=a.get("message")
        if not src or not dst or src==dst or not isinstance(msg,str) or not msg.strip():raise ValueError("请说明谁向谁转达什么。")
        line=f"{src['name']}向{dst['name']}转达：「{msg[:240]}」"
        for person in (src,dst):person["socialMemory"]=(person.get("socialMemory",[])+[line])[-8:]
    elif kind=="assist":
        targets=a.get("guests") or [a.get("guest")]
        prepare_goals(s,targets,text);line=g.assign_help(s,a.get("actor"),targets)
    elif kind=="sponsor":
        if s.get("sponsorDay")==s["day"] or s["published"]>=2:raise ValueError("今天没有空余的公会函件或公示位。")
        # 优先承接动作指定的情报，否则取第一条尚未代发的，避免隔天重复承接同一条
        idx=a.get("intelIndex")
        r=s["intel"][idx] if isinstance(idx,int) and 0<=idx<len(s["intel"]) else next((x for x in s["intel"] if not x.get("sponsored")),None)
        if not r:raise ValueError("暂无可承接的公会情报。")
        r["sponsored"]=True
        s["jobs"].append(dict(task=r["place"]+"："+r["task"],place=r["place"],reward=14,state="招募中",worker="",due=0,sponsored=True,deadline=s["day"]+3))
        s["published"]+=1;s["sponsorDay"]=s["day"];line="书记盖了印：赏金由公会承担，交付后驿站领 6 银经办费。"
    elif kind=="sell":
        item=a.get("item")
        if item not in s["assets"] or s["assets"][item]<=0:raise ValueError("库房里没有这件可出手的物件。")
        if item in g.MENU:raise ValueError("铜锤的驮队不收现成的酒汤：这些留给打烊时的客人，按菜单价零售。")
        n=g.checked_amount({"n":a.get("n",1)},"n")
        # 批发价与菜单价解耦：招牌菜按原料成本折算，驮队每日只收 10 份，堵死"自定价自回购"的套利
        quota=10-s.get("soldToday",0)
        if quota<=0:raise ValueError("铜锤的驮队今天装满了（每日收购 10 份），明日再来。")
        n=min(n,s["assets"][item],quota)
        unit=g.wholesale_price(s,item)
        s["assets"][item]-=n
        if not s["assets"][item]:del s["assets"][item]
        s["soldToday"]=s.get("soldToday",0)+n
        s["gold"]+=unit*n;s["cash"]+=unit*n;s.setdefault("cashEntries",[]).append(["售出"+item,unit*n])
        line=f"铜锤验过货，以每份 {unit} 银收下 {n} 份{item}，共 {unit*n} 银入账。驮队今日还可收 {quota-n} 份。"
        # 亏本清仓要当面说清：招牌菜批发价低于原料成本，别让玩家事后翻账才发现
        if item in g.RECIPES:
            cost=sum(g.supply(s)[r] for r in g.RECIPES[item])
            if unit<cost:line+=f"（批发每份比原料成本 {cost} 银少 {cost-unit} 银，是清仓出口；想赚钱请留到打烊按价签零售。）"
    else:
        a["utterance"]=text
        line=g.play(s,a,p)
    g.note(s,p["name"] if kind in ("talk","query","listen","gift","message") else "账房",line)
    return line

def drain_help(s):
    # 推进桌边差事设迭代上限：stage/stepIndex 的组合一旦不收敛，强制收场而不是持锁死循环
    for _ in range(40):
        if not s.get("helpScene"):return
        g.advance_help(s)
    s["helpScene"]=None
    g.note(s,"大厅见闻","桌边的差事盘根错节，萝茵把任务签归拢，请掌柜重新安排。")

def ambient(s,skip_goals=False):
    now=time.time()
    if now<s.get("nextEncounter",0):return False
    if social.chat(s):
        s["nextEncounter"]=now+45;return True
    visitors=[p for p in s["people"] if not p.get("visitor") and not p["staff"] and p["status"]=="在店"
              and p.get("encounterDay")!=s["day"] and (not p.get("objective",{}).get("steps")
              or (g.pending_step(p) or {}).get("mode")=="service")]
    # 心跳撮合不调模型：没有可办步骤的客人先跳过，等玩家显式指派时再分解，
    # 否则网络一抖就把来意原文固化成"永远需外援"的死任务
    if skip_goals:visitors=[p for p in visitors if p.get("objective",{}).get("steps")]
    staff=[p for p in s["people"] if p["staff"] and p["status"]=="在店" and p["bond"]!="仇人"]
    if not staff or not visitors:return False
    guest=min(visitors,key=lambda p:len(p.get("socialMemory",[])))
    actor=max(staff,key=lambda p:p.get("contacts",{}).get(guest["id"],0))
    if not skip_goals:prepare_goals(s,[guest["id"]])
    g.note(s,"大厅见闻",g.start_help(s,actor["id"],guest["id"]))
    s["helpScene"]["ambient"]=True
    guest["encounterDay"]=s["day"];s["nextEncounter"]=now+90
    return True

# 存档版本：读档时一次性补齐新字段，缺 deadline 的旧委托不再被默认值判成"恒过期"
SAVE_VERSION=g.SAVE_VERSION
def migrate(s):
    if s.get("version",1)>=SAVE_VERSION:return
    s["version"]=SAVE_VERSION
    s.setdefault("actionsUsed",0)
    resting={p["id"] for p in s["people"] if p.get("visitor")=="stranger"}
    for p in s["people"]:
        if p["id"] in resting:
            p.pop("objective",None)
            p.pop("helpResult",None)
            continue
        for step in p.get("objective",{}).get("steps",[]):
            if not g.valid_task(step.get("task")) and step.get("source"):
                step["task"]=step["source"]
    if resting:
        s["helpQueue"]=[pair for pair in s.get("helpQueue",[]) if pair[1] not in resting]
        if (s.get("helpScene") or {}).get("guest") in resting:
            s["helpScene"]=None
            nxt=g.next_valid_help(s)
            if nxt:g.note(s,"大厅见闻",g.start_help(s,*nxt))
    fixed=0
    for j in s["jobs"]:
        if j["state"] in ("招募中","已约定","出勤","养伤") and not j.get("deadline"):
            j["deadline"]=s["day"]+3;fixed+=1
    if fixed:g.note(s,"书记",f"整理旧公示板：{fixed} 件委托补记了截止日（第 {s['day']+3} 日）。")

def commit(s):
    # 原子提交：先写临时文件并落盘，再单向覆盖，任何时刻主存档都存在
    args.save.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.save.with_suffix(".tmp")
    with open(tmp,"w",encoding="utf-8") as f:
        f.write(json.dumps(s,ensure_ascii=False));f.flush();os.fsync(f.fileno())
    os.replace(tmp,args.save)
    # 每日快照：换日时留一份当天开局存档，误点打烊可以回到昨天；只保留最近五天
    snap_dir=args.save.parent/"snapshots"
    snap=snap_dir/f"{args.save.stem}.day-{s['day']}.json"
    if not snap.exists():
        snap_dir.mkdir(exist_ok=True)
        snap.write_text(json.dumps(s,ensure_ascii=False),encoding="utf-8")
        old_snaps=sorted(snap_dir.glob(f"{args.save.stem}.day-*.json"),key=lambda p:int(p.stem.rsplit("-",1)[1]))
        for old in old_snaps[:-5]:old.unlink()

def load_state():
    """读档带恢复：主档缺失时用未完成的临时文件恢复；再退回最近的日快照，绝不静默开新局。"""
    if args.save.exists():return json.loads(args.save.read_text(encoding="utf8"))
    tmp=args.save.with_suffix(".tmp")
    if tmp.exists():
        print("警告：主存档缺失，已用未完成的临时文件恢复。",file=sys.stderr,flush=True)
        s=json.loads(tmp.read_text(encoding="utf8"));commit(s);return s
    snaps=sorted((args.save.parent/"snapshots").glob(f"{args.save.stem}.day-*.json"),key=lambda p:int(p.stem.rsplit("-",1)[1]))
    if snaps:
        print(f"警告：主存档缺失，已回退到日快照 {snaps[-1].name}。",file=sys.stderr,flush=True)
        s=json.loads(snaps[-1].read_text(encoding="utf8"));commit(s);return s
    return None

class Handler(BaseHTTPRequestHandler):
    def send(self,code,data,mime="application/json"):
        if isinstance(data,dict) and "people" in data:
            # rumorTruth 是查证玩法的答案簿，绝不随状态页下发；结论已在手记的 status/finding 里
            data={k:v for k,v in data.items() if k not in ("rumorBook","rumorTruth")}
            data["suppliers"]=g.supply(data)
            data["actionLimit"]=g.DAILY_ACTIONS
            data["wholesale"]={k:g.wholesale_price(data,k) for k in dict.fromkeys([*g.RECIPES,*(t[1] for t in g.TYPES),*data["assets"]]) if k not in g.MENU}
            # 招牌菜的默认零售价一并下发：没定过价的菜按 12 银卖，玩家要能在价签上看到
            data["defaultDishPrice"]=12
            data["recipes"]=g.RECIPES
            data["people"]=[{k:v for k,v in p.items() if k!="knowledge" and (k!="hiddenRole" or p.get("revealed"))} for p in data["people"]]
        raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        try:
            self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store")
            if mime=="text/html":self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'")
            self.end_headers();self.wfile.write(raw)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
            pass  # 页面刷新或心跳抢跑会掐断旧连接，存档不受影响
    def do_GET(self):
        if self.path=="/api/state":
            with lock:return self.send(200,state)
        name=self.path.split("?")[0].lstrip("/") or "index.html"
        if name in ("index.html","style.css","app.js") or re.fullmatch(r"art/(hall|face(?:[0-9]|1[01]))\.webp",name):
            return self.send(200,(HERE/name).read_bytes(),{"html":"text/html; charset=utf-8","css":"text/css","js":"text/javascript","webp":"image/webp"}[name.split(".")[-1]])
        self.send_error(404)
    def do_POST(self):
        global state
        if self.path not in ("/api/turn","/api/pulse","/api/restart","/api/undo"):return self.send_error(404)
        if self.headers.get("Origin") not in (None,f"http://127.0.0.1:{args.port}",f"http://localhost:{args.port}"):return self.send_error(403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 0<n<12000:raise ValueError("输入太长。")
            d=json.loads(self.rfile.read(n))
            # 重开一局：只在结局之后开放；来客生成在锁外，重建存档瞬间完成
            if self.path in ("/api/restart","/api/undo"):
                if self.path=="/api/restart":
                    with lock:
                        if not state.get("ending"):return self.send(400,{"error":"这一局还没有结束。"})
                    s=g.opening();guests(s);social.arrive(s)
                else:
                    # 回到昨天：读取最近一份早于今天的日快照；打烊不再是一锤子买卖
                    snaps=sorted((args.save.parent/"snapshots").glob(f"{args.save.stem}.day-*.json"),key=lambda p:int(p.stem.rsplit("-",1)[1]))
                    prev=[p for p in snaps if int(p.stem.rsplit("-",1)[1])<state["day"]]
                    if not prev:return self.send(400,{"error":"还没有可回退的日快照。"})
                    s=json.loads(prev[-1].read_text(encoding="utf8"));migrate(s)
                with lock:
                    s["rev"]=state["rev"]+1;commit(s);state=s
                return self.send(200,state)
            # 乐观锁：锁内只做快照与校验，模型调用在锁外，页面与心跳不被一个回合卡住
            with lock:
                if d.get("rev")!=state["rev"]:return self.send(409,{"error":"存档已有更新，请刷新。"})
                base=state
                s=copy.deepcopy(base)
            if self.path=="/api/pulse":
                # 结局之后大厅安静下来：不再偶遇、不再推进差事
                if s.get("ending"):return self.send(200,state)
                if s.get("helpScene"):
                    # 心跳只推进一步：玩家开着页面不动时，原料不会在后台被整批花掉
                    g.advance_help(s)
                elif not ambient(s):return self.send(200,state)
                with lock:
                    if state["rev"]!=base["rev"]:return self.send(409,{"error":"存档已有更新，请刷新。"})
                    s["rev"]+=1;commit(s);state=s
                return self.send(200,state)
            # 回合主体在锁外执行：业务错误就地返回，程序异常交给外层统一记日志
            try:
                t=str(d.get("text","")).strip()
                if not 0<len(t)<=600:raise ValueError("请输入 1 到 600 个字。")
                # 三十日已结算：这一局的故事记完了，名册不再变动，重开一局再会
                if s.get("ending"):raise ValueError("这一局已在第 30 日打烊时结算。到日志页点「重新开始一局」，或翻阅记事本回味这段日子。")
                p=next((x for x in s["people"] if x["id"]==d.get("person")),None)
                if not p:raise ValueError("名册上没有这个人。")
                if p["status"]!="在店" and re.search(r"采购|定价|悬赏|发布|打烊|调解|结为|出手震住|承接公会|出\d+银买|卖出|请你|送你|做\d+份|查证传闻|帮助|邀请|买",t):
                    raise ValueError("这是柜台经营指令，请先回到柜台选一位在店的人再办理。")
                a,p=interpret(s,p,t)
                pid=p["id"]
                # 出勤、离村、失踪的人不能隔空对话；只能翻阅记事本或向书记打听近况
                if p["status"]!="在店" and a.get("kind") not in ("query","intel"):
                    acts=a.get("actions") or [a]
                    if not all(act.get("kind") in ("query","intel") for act in acts):
                        hint={"出勤":f"{p['name']}正在外执行委托，等他回店再谈。","失踪":f"{p['name']}在野外失去音讯，公会正在搜寻。","罹难":f"{p['name']}已经罹难，手记里留着他的名字。"}.get(p["status"],f"{p['name']}已经离村。")
                        raise ValueError(hint+"可以在记事本里翻阅档案，或点「打听近况」。")
                g.note(s,"你",t)
                actions=a.get("actions") or [a]
                if not isinstance(actions,list) or len(actions)>8:raise ValueError("一次最多处理八件事。")
                if not all(isinstance(act,dict) and act.get("kind") in KINDS for act in actions):raise ValueError("未能辨认全部动作，请重新描述。")
                first_business=next((i for i,act in enumerate(actions) if act["kind"] in ECON),len(actions))
                actions=[act for i,act in enumerate(actions) if i<first_business or act["kind"]!="talk"]
                actions=[normalize_action(s,act,p) for act in actions]
                # 归一化后逐条校验 target：名字对不上唯一在店者就明说，不再带着人名进引擎
                for act in actions:
                    tgt=act.get("target")
                    if tgt and not any(x["id"]==tgt and x["status"]=="在店" for x in s["people"]):
                        raise ValueError(f"无法确认对象「{tgt}」，请写出在店人物的完整姓名。")
                kinds=[act["kind"] for act in actions]
                if "next" in kinds[:-1]:raise ValueError("请先处理今天的事务，最后打烊。")
                # 一句话只按一次交谈结算：同一对象的多条 talk 合并成一条；不同对象各自保留，避免台词归属错乱
                talks=[i for i,act in enumerate(actions) if act["kind"]=="talk"]
                if len(talks)>1:
                    groups={}
                    for i in talks:groups.setdefault(actions[i].get("target") or pid,[]).append(i)
                    keep=set()
                    for tgt,idxs in groups.items():
                        first=actions[idxs[0]]
                        first["utterance"]=t
                        first["line"]=" ".join(str(actions[i].get("line","")).strip() for i in idxs if actions[i].get("line"))[:240]
                        first["interested"]=any(actions[i].get("interested") is True for i in idxs)
                        keep.add(idxs[0])
                    actions=[act for i,act in enumerate(actions) if act["kind"]!="talk" or i in keep]
                    kinds=[act["kind"] for act in actions]
                atomic=len(actions)==1 or bool(set(kinds)&ECON)
                # unsupported 只是模型的说明不是行动，与查询、打烊一样免费，
                # 不能出现"什么都没办成还扣一次行动"
                cost=sum(kind not in ("query","next","unsupported") for kind in kinds)
                if s.get("actionsUsed",0)+cost>g.DAILY_ACTIONS:
                    raise ValueError(f"今日行动已用 {s.get('actionsUsed',0)}/{g.DAILY_ACTIONS}，余量不够这组安排（需 {cost} 次）。查看账本与打烊免费，次日恢复行动。")
                receipts=[];done=[]
                try:
                    for act in actions:
                        if act["kind"]=="next":drain_help(s)
                        receipts.append(execute(s,act,p,t));done.append(act["kind"])
                except ValueError as error:
                    failed=len(receipts)
                    # 单动作直接报业务原因；多动作才说明"第几项、其余未执行"，句末标点去重
                    reason=str(error).rstrip("。！？")
                    if atomic:
                        if len(actions)==1:raise ValueError(reason) from error
                        raise ValueError(f"这组安排未提交。第{failed+1}项：{reason}。本次其余安排均未执行。") from error
                    # 非经营批次：回滚后按普通交谈把话递出去，并说明哪项没办成
                    s=copy.deepcopy(base)
                    p=next((x for x in s["people"] if x["id"]==pid),None)
                    g.note(s,"你",t)
                    if not p or p["status"]!="在店":raise ValueError(f"这组安排未提交。第{failed+1}项：{reason}") from error
                    if s.get("actionsUsed",0)>=g.DAILY_ACTIONS:raise ValueError(reason) from error
                    try:receipts=[execute(s,dict(kind="talk",utterance=t),p,t)+f"（第{failed+1}项没办成：{reason}）"]
                    except ValueError:raise ValueError(f"这组安排未提交。第{failed+1}项：{reason}") from error
                    done=["talk"]
                if "next" not in done:s["actionsUsed"]=s.get("actionsUsed",0)+sum(k not in ("query","unsupported") for k in done)
                s["lastReceipt"]=" ".join(receipts)
                # 收尾一律依据实际执行成功的动作，回滚后不会凭空打烊刷客人
                if "next" not in done and "assist" not in done:
                    if s.get("helpScene"):g.advance_help(s)
                    # 大厅偶遇只做本地撮合：目标分解留给玩家显式指派，心跳不再替玩家等模型
                    elif s["rev"]%6==4:ambient(s,skip_goals=True)
                if "next" in done:
                    social.reconcile(s);guests(s)
            except ValueError as e:return self.send(400,{"error":str(e)})
            # 提交前再核一次 rev：回合期间若有心跳落账，按冲突处理，不覆盖别人的更新
            with lock:
                if state["rev"]!=base["rev"]:return self.send(409,{"error":"店里情况有变，请再递一次。"})
                s["rev"]+=1;commit(s);state=s
            return self.send(200,s)
        except ValueError as e:return self.send(400,{"error":str(e)})
        except (KeyError,TypeError,IndexError,StopIteration,AttributeError):
            import traceback
            err=traceback.format_exc()
            try:
                with open(HERE/"server-errors.log","a",encoding="utf-8") as f:f.write(err+"\n")
            except OSError:pass
            print(err,file=sys.stderr,flush=True)
            return self.send(500,{"error":"柜台事务出了意外，已记入日志；存档未受影响，请再试一次。"})
        except Exception:
            # 未预料的异常记入日志再回 500，存档保持上一版，不再掐断连接让玩家看网络错误
            import traceback
            err=traceback.format_exc()
            try:
                with open(HERE/"server-errors.log","a",encoding="utf-8") as f:f.write(err+"\n")
            except OSError:pass
            print(err,file=sys.stderr,flush=True)
            return self.send(500,{"error":"柜台事务出了意外，已记入日志；存档未受影响，请再试一次。"})
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8789)
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--save",type=Path,default=HERE/"inn.save.json")
    args=parser.parse_args();lock=threading.Lock()
    # Windows 控制台默认 cp936，统一按 UTF-8 输出，避免中文横幅与日志乱码
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):stream.reconfigure(encoding="utf-8")
    state=load_state()
    if state is None:
        state=g.opening();guests(state);commit(state)
    else:
        migrate(state);commit(state)
    social.arrive(state);commit(state)
    print(f"余烬驿站 http://127.0.0.1:{args.port}",flush=True)
    # 端口独占：Windows 上 SO_REUSEADDR 会让第二个进程绑定同一端口各写一份存档，必须关掉
    class Inn(ThreadingHTTPServer):allow_reuse_address=False
    try:srv=Inn(("127.0.0.1",args.port),Handler)
    except OSError:
        print(f"端口 {args.port} 已被占用：已有一个驿站在跑。请直接用现有实例，或换一个 --port。",file=sys.stderr,flush=True)
        sys.exit(1)
    srv.serve_forever()

