"""Regression tests for state shared by the counter, autonomous characters and guild."""
import copy
import json
import random
import sys
import threading
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parent/"ember_inn"))
import engine as g
import server


class InnTest(unittest.TestCase):
    def setUp(self):
        # 固定随机种子：出勤风险、来客与谢礼等掷骰在回归里保持确定，避免偶发波动
        random.seed(20261202)
        self.s=g.opening()
        g.arrive(self.s,[dict(type=i,name=n,goal="核对航图，寻找失传海图",topic="海图",stay=4)
                         for i,n in enumerate(("宁舟","晏西","阿澄"))])
        self.staff=self.s["people"][2]
        self.guests=self.s["people"][3:]

    def test_unseen_goal_survives_reload_and_is_shared(self):
        for p in self.guests[:2]:
            g.prepare_card(p,[dict(clause=0,task="抄录航线",mode="service"),dict(clause=1,task="取回海图",mode="external")])
        g.assign_help(self.s,self.staff["id"],[p["id"] for p in self.guests[:2]])
        g.advance_help(self.s)
        s=json.loads(json.dumps(self.s))
        while s.get("helpScene"):g.advance_help(s)
        for p in s["people"][3:5]:
            self.assertIn("抄录航线",p["objective"]["history"])
            self.assertEqual(g.pending_step(p)["task"],"取回海图")
            self.assertEqual(p["contacts"][self.staff["id"]],1)
        pid=s["people"][3]["id"]
        g.assign_help(s,self.staff["id"],[pid])
        while s.get("helpScene"):g.advance_help(s)
        self.assertEqual(s["people"][3]["contacts"][self.staff["id"]],1)

    def test_reserved_team_finishes_one_escrow(self):
        p=self.staff
        for reward in (7,13):
            g.play(self.s,dict(kind="post",place="旧桥",task=f"旧桥任务{reward}",reasonable=True,n=reward),p)
        team=[p["id"] for p in self.guests[:2]]
        g.invite(self.s,dict(place="旧桥",task="旧桥任务13",guests=team))
        g.settle(self.s)
        self.assertEqual(self.s["jobs"][0]["worker"],self.guests[-1]["id"])
        # 行程至少走一晚：出发当晚仍是出勤，不会"出发即归来"
        self.assertEqual([p["status"] for p in self.guests],["出勤"]*3)
        g.settle(self.s)
        g.settle(self.s)
        self.assertEqual([p["level"] for p in self.guests],[2]*3)
        self.assertEqual(sum(self.s["assets"].values()),2)
        g.settle(self.s)
        self.assertEqual(sum(self.s["assets"].values()),2)

    def test_external_step_is_resolved_by_delivery(self):
        p=self.guests[0]
        g.prepare_card(p,[dict(clause=0,task="核对航图",mode="service"),dict(clause=0,task="抄图",mode="service"),dict(clause=1,task="取回海图",mode="external")])
        g.assign_help(self.s,self.staff["id"],[p["id"]])
        while self.s.get("helpScene"):g.advance_help(self.s)
        self.assertEqual(len(p["objective"]["history"]),2)
        g.play(self.s,dict(kind="post",place="旧桥",task="旧桥取回海图",n=10,reasonable=True,beneficiary=p["id"],objectiveTask="取回海图",delivery="item",product="失传海图"),p)
        g.settle(self.s);g.settle(self.s)
        self.assertEqual(self.s["assets"]["失传海图"],1);self.assertIsNone(g.pending_step(p))
        self.assertIn("已办妥",g.progress(p))

    def test_supplies_need_real_stock_and_handover_once(self):
        guest=self.guests[0];guest["goal"]="替坐骑换蹄铁，补满三天的干粮和水"
        g.prepare_card(guest,[])
        def help_once():
            g.assign_help(self.s,self.staff["id"],[guest["id"]])
            while self.s.get("helpScene"):g.advance_help(self.s)
        help_once()
        self.assertNotIn("received",guest)
        g.play(self.s,dict(kind="stock",item="干粮",n=3),self.staff)
        help_once();help_once()
        self.assertEqual(guest["received"],{"干粮":3});self.assertEqual(self.s["stock"]["干粮"],0)
        self.assertEqual(self.s["gold"],79)
        self.assertIn("从厨房水桶灌满水囊",guest["objective"]["history"])

    def test_partial_model_plan_covers_every_original_clause(self):
        guest=self.guests[0];guest["goal"]="找房间晾晒药材，并向驿站打听盐价"
        g.prepare_card(guest,[dict(clause=1,task="去驿站问盐价",mode="external")])
        g.assign_help(self.s,self.staff["id"],[guest["id"]])
        while self.s.get("helpScene"):g.advance_help(self.s)
        self.assertEqual(guest["objective"]["history"],["找房间晾晒药材"])
        self.assertEqual(g.pending_step(guest)["task"],"去驿站问盐价")

    def test_ambient_help_cannot_give_away_stock(self):
        guest=self.guests[0];guest["goal"]="补足三天的干粮和水，给坐骑换蹄铁"
        g.prepare_card(guest,[])
        g.play(self.s,dict(kind="stock",item="干粮",n=3),self.staff)
        g.start_help(self.s,self.staff["id"],guest["id"])
        self.s["helpScene"]["ambient"]=True
        while self.s.get("helpScene"):g.advance_help(self.s)
        self.assertEqual(self.s["stock"]["干粮"],3)
        g.play(self.s,dict(kind="stock",item="蹄铁",n=1),self.staff)
        g.assign_help(self.s,self.staff["id"],[guest["id"]])
        while self.s.get("helpScene"):g.advance_help(self.s)
        self.assertEqual(guest["fitted"],["蹄铁"])
        self.assertIsNone(g.pending_step(guest))

    def test_gifts_and_assistance_use_one_inventory(self):
        guest=self.guests[0];guest["goal"]="补满三天的干粮和水"
        g.play(self.s,dict(kind="stock",item="干粮",n=3),self.staff)
        server.execute(self.s,dict(kind="gift",n=2,item="干粮"),guest,"先给你两份")
        g.prepare_card(guest,[]);g.assign_help(self.s,self.staff["id"],[guest["id"]])
        while self.s.get("helpScene"):g.advance_help(self.s)
        self.assertEqual(guest["received"]["干粮"],3)
        self.assertEqual(self.s["stock"]["干粮"],0)
        self.assertEqual(guest["objective"]["history"].count("交付3份干粮"),1)
        self.assertIsNone(g.pending_step(guest))

    def test_specified_recipient_must_be_present_to_sign(self):
        guest=self.guests[0]
        g.play(self.s,dict(kind="post",place="旧桥",task="取铆钉",reasonable=True,n=8,days=1,
                           recipient=guest["id"],product="铆钉",delivery="item"),self.staff)
        guest["status"]="离村";g.settle(self.s)
        job=self.s["jobs"][0]
        self.assertEqual(job["state"],"待签收")
        self.assertNotIn("铆钉",self.s["assets"])
        guest.update(status="在店",until=None)
        g.settle(self.s);g.settle(self.s)
        self.assertEqual(guest["received"]["铆钉"],1)
        self.assertEqual(job["state"],"已交付")

    def test_idle_scene_and_time_limit(self):
        with patch.object(server,"args",SimpleNamespace(offline=True),create=True):
            self.assertTrue(server.ambient(self.s))
            while self.s.get("helpScene"):g.advance_help(self.s)
            self.assertFalse(server.ambient(self.s))

    def test_limits_trade_event_and_relationship(self):
        s=self.s;p=self.guests[0]
        with self.assertRaises(ValueError):g.play(s,dict(kind="stock",item="麦芽",n=100),p)
        self.assertEqual(s["gold"],85)
        item=p["goods"];g.play(s,dict(kind="buy",item=item,n=p["ask"]),p)
        self.assertEqual(s["assets"][item],1)
        with self.assertRaises(ValueError):g.play(s,dict(kind="buy",item=item,n=20),p)
        g.play(s,dict(kind="force"),p)
        with self.assertRaises(ValueError):g.play(s,dict(kind="force"),p)
        self.assertEqual(s["exposure"],1)
        for j,x in enumerate(self.guests):g.play(s,dict(kind="talk",interested=True,utterance=f"问候{j}"),x)
        g.arrive(s,[dict(type=0,name="第四人",goal="饮酒",topic="酒",stay=1)])
        with self.assertRaises(ValueError):g.play(s,dict(kind="talk"),s["people"][-1])
        # 每日信赖净增上限 +2：force 扣 1 后第一天净 +1，跨天再聊满 +2 才到朋友门槛 3
        for i in range(6):g.play(s,dict(kind="talk",interested=True,utterance=str(i)),p)
        self.assertEqual(p["trust"],1)
        s["day"]+=1
        for i in range(3):g.play(s,dict(kind="talk",interested=True,utterance=f"次日{i}"),p)
        self.assertEqual(p["trust"],3)
        g.play(s,dict(kind="bond",bond="朋友"),p)
        # 知己也有自己的路：结契只延长停留，不再永远钉在店里
        self.assertEqual(p["until"],s["day"]+5)
        self.assertTrue(p.get("regular"))
        g.settle(s)
        self.assertEqual(s["people"][-1]["status"],"离村")

    def test_multi_action_failure_keeps_talk_and_rolls_back(self):
        # 解析器把闲聊拆成多个动作时，一项办不成应回滚并按交谈递话，而不是整句报错
        with tempfile.TemporaryDirectory() as tmp,ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as srv:
            server.state=copy.deepcopy(self.s)
            server.args=SimpleNamespace(offline=True,save=Path(tmp)/"save.json",port=srv.server_port)
            server.lock=threading.Lock()
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            def send():
                data=json.dumps(dict(rev=0,person=self.guests[0]["id"],text="随便聊聊今晚吃什么")).encode()
                try:return urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/api/turn",data).status
                except urllib.error.HTTPError as err:
                    err.close();return err.code
            try:
                # 经营类批次（stock+cook）整组原子：一项办不成全部回滚并报错，不再静默退成闲聊
                actions=[dict(kind="stock",item="麦芽",n=2),dict(kind="cook",item="菌汤",n=100)]
                with patch.object(server,"interpret",return_value=(dict(actions=actions),self.guests[0])):
                    self.assertEqual(send(),400)
                self.assertEqual(server.state["gold"],85)
                self.assertEqual(server.state["stock"]["麦芽"],8)
                # 非经营批次（交谈+传话）一项办不成时回滚并按交谈递话
                actions=[dict(kind="talk",interested=True,line="嗯。"),dict(kind="message",actor=self.staff["id"],guest="不在场的人",message="捎句话")]
                with patch.object(server,"interpret",return_value=(dict(actions=actions),self.guests[0])):
                    self.assertEqual(send(),200)
                self.assertEqual(server.state["gold"],85)
                self.assertTrue(server.state["lastReceipt"])
            finally:srv.shutdown()

    def test_multi_action_atomic_and_stale_retry(self):
        with tempfile.TemporaryDirectory() as tmp,ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as srv:
            server.state=copy.deepcopy(self.s)
            server.args=SimpleNamespace(offline=True,save=Path(tmp)/"save.json",port=srv.server_port)
            server.lock=threading.Lock()
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            def send():
                data=json.dumps(dict(rev=0,person=self.staff["id"],text="采购2份麦芽，再做100份菌汤")).encode()
                try:return urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/api/turn",data).status
                except urllib.error.HTTPError as err:
                    err.close();return err.code
            try:
                actions=[dict(kind="stock",item="麦芽",n=2),dict(kind="cook",item="菌汤",n=100)]
                with patch.object(server,"interpret",return_value=(dict(actions=actions),self.staff)):
                    self.assertEqual(send(),400);self.assertEqual(server.state,self.s)
                    actions[1]["n"]=1
                    self.assertEqual(send(),200);self.assertEqual(send(),409)
                self.assertEqual(server.state["gold"],81)
                self.assertEqual(server.state["assets"],{"菌汤":1})
                self.assertEqual(server.state,json.loads(server.args.save.read_text("utf8")))
            finally:srv.shutdown()
    def test_wholesale_decoupled_and_capped(self):
        # B3：招牌菜批发价与菜单价解耦，驮队每日限 10 份，菜单酒汤不收
        s=self.s;s["gold"]=500
        g.play(s,dict(kind="price",item="蜜烤菌菇",n=20),self.staff)
        g.play(s,dict(kind="stock",item="菌菇",n=20),self.staff)
        g.play(s,dict(kind="stock",item="蜂蜜",n=20),self.staff)
        server.execute(s,dict(kind="cook",item="蜜烤菌菇",n=20),self.staff,"做20份蜜烤菌菇")
        before=s["gold"]
        server.execute(s,dict(kind="sell",item="蜜烤菌菇",n=20),self.staff,"卖出20份蜜烤菌菇")
        # 批发价 = 菌菇3+蜂蜜4-1 = 6 银，与定价 20 无关；只收 10 份
        self.assertEqual(s["gold"]-before,60)
        self.assertEqual(s["assets"]["蜜烤菌菇"],10)
        with self.assertRaises(ValueError):
            server.execute(s,dict(kind="sell",item="蜜烤菌菇",n=1),self.staff,"卖出1份蜜烤菌菇")
        server.execute(s,dict(kind="cook",item="麦酒",n=2),self.staff,"做2份麦酒")
        with self.assertRaises(ValueError):
            server.execute(s,dict(kind="sell",item="麦酒",n=1),self.staff,"卖出1份麦酒")

    def test_self_posted_job_earns_subsidy(self):
        # B4：自挂委托交付后有公会补贴，不再是纯亏投资
        s=self.s
        g.play(s,dict(kind="post",place="旧桥",task="旧桥取灯芯",reasonable=True,n=12),self.staff)
        for _ in range(3):g.settle(s)
        self.assertEqual(s["jobs"][0]["state"],"已交付")
        self.assertTrue(s["jobs"][0]["paid"])
        self.assertTrue(any("立单补贴" in l[2] for l in s["log"]))

    def test_listen_counts_reception_and_probe_split(self):
        # B6：打听计入接待额度；B7：probe 返回台词与旁白两段
        import social
        s=self.s
        s["shown"]=[p["id"] for p in self.guests]
        newcomer=dict(type=0,name="新客",goal="饮酒",topic="酒",stay=2)
        g.arrive(s,[newcomer]);p=s["people"][-1]
        with patch.object(server,"args",SimpleNamespace(offline=True),create=True):
            with self.assertRaises(ValueError):
                server.execute(s,dict(kind="listen"),p,"打听桌边传闻")
        speech,hint=social.probe(s,self.guests[0],"打听桌边传闻")
        self.assertIsInstance(speech,str);self.assertIsInstance(hint,str)

    def test_favor_for_friends_only(self):
        # B8：朋友可代跑情报地点，不占公示位，每日一次
        s=self.s;p=self.guests[0];p["bond"]="朋友";p["trust"]=3
        line=g.play(s,dict(kind="favor",place="旧桥"),p)
        self.assertIn("包在我身上",line)
        self.assertTrue(any(j.get("favor") for j in s["jobs"]))
        self.assertEqual(p["status"],"出勤")
        self.assertEqual(s["published"],0)
        with self.assertRaises(ValueError):
            g.play(s,dict(kind="favor",place="旧桥"),self.guests[1])

    def test_force_keeps_peace_and_migration_fixes_deadline(self):
        # B2：出手后三日无风波；A5：缺 deadline 的旧委托迁移补记
        s=self.s
        g.play(s,dict(kind="force"),self.guests[0])
        self.assertEqual(s["peaceUntil"],s["day"]+3)
        s["event"]=None;g.daily_event(s)
        self.assertIsNone(s["event"])
        s["jobs"].append(dict(task="旧单",place="旧桥",reward=14,state="招募中",worker="",due=0,sponsored=True))
        s.pop("version")
        server.migrate(s)
        self.assertEqual(s["jobs"][-1]["deadline"],s["day"]+3)
        self.assertEqual(s["version"],server.SAVE_VERSION)

    def test_offline_action_not_silently_talk(self):
        # A6：降级时含动作意图却没匹配上，明说办不了；语气词容忍
        with patch.object(server,"args",SimpleNamespace(offline=True),create=True):
            a,_=server.interpret(self.s,self.staff,"做2份蜜烤菌菇吧")
            self.assertEqual(a["kind"],"cook")
            with self.assertRaises(ValueError):
                server.interpret(self.s,self.staff,"把蜜烤菌菇定价15银")

    def test_goal_fallback_and_masked_guest_migration(self):
        guest,masked=self.guests[:2]
        g.prepare_card(guest,[dict(clause=0,task=" external。",mode="external")])
        self.assertEqual(guest["objective"]["steps"][0]["task"],"核对航图")
        masked.update(visitor="stranger",objective=copy.deepcopy(guest["objective"]))
        self.s.update(version=2,helpScene=dict(guest=masked["id"],actor=self.staff["id"]))
        server.migrate(self.s)
        with patch.object(server,"ask",side_effect=AssertionError):
            server.prepare_goals(self.s,[masked["id"]])
        self.assertNotIn("objective",masked)
        self.assertIsNone(self.s["helpScene"])
        with self.assertRaisesRegex(ValueError,"等雨停"):
            g.assign_help(self.s,self.staff["id"],[masked["id"]])

    def test_visitor_shares_reception_and_prices_follow_supplier(self):
        guest=self.guests[0]
        guest["visitor"]="local"
        with patch.object(server,"args",SimpleNamespace(offline=True),create=True):
            server.execute(self.s,dict(kind="listen"),guest,"打听桌边传闻")
            g.play(self.s,dict(kind="talk"),guest)
        self.assertEqual(self.s["shown"],[guest["id"]])
        self.s["supply"]["菌菇"]=1
        self.assertEqual(g.wholesale_price(self.s,"蜜烤菌菇"),4)

    def test_budget_and_unwanted_talk_through_api(self):
        with tempfile.TemporaryDirectory() as tmp,ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as srv:
            server.state=copy.deepcopy(self.s)
            server.state["actionsUsed"]=g.DAILY_ACTIONS-1
            server.args=SimpleNamespace(offline=True,save=Path(tmp)/"save.json",port=srv.server_port)
            server.lock=threading.Lock()
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            def send(text):
                data=json.dumps(dict(rev=server.state["rev"],person=self.staff["id"],text=text)).encode()
                with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/api/turn",data) as response:
                    return json.load(response)
            try:
                actions=[dict(kind="price",item="菌汤",n=6),dict(kind="talk",line="结论已定",interested=True)]
                with patch.object(server,"ask",return_value=dict(actions=actions)):
                    reply=send("把菌汤定价六银")
                self.assertEqual(reply["prices"]["菌汤"],6)
                self.assertEqual(reply["actionsUsed"],g.DAILY_ACTIONS)
                self.assertNotIn("结论已定",str(reply))
                self.assertEqual(reply["people"][2]["memory"],[])
                rev=reply["rev"]
                with self.assertRaises(urllib.error.HTTPError) as error:send("采购2份麦芽")
                error.exception.close()
                self.assertEqual(server.state["rev"],rev)
                self.assertEqual(send("查看库存")["actionsUsed"],g.DAILY_ACTIONS)
                self.assertEqual(send("打烊")["actionsUsed"],0)
            finally:srv.shutdown()

    def test_undo_restores_yesterday(self):
        # A4/B10：日快照 + /api/undo 回到昨天
        with tempfile.TemporaryDirectory() as tmp,ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as srv:
            server.state=copy.deepcopy(self.s)
            server.args=SimpleNamespace(offline=True,save=Path(tmp)/"save.json",port=srv.server_port)
            server.lock=threading.Lock()
            server.commit(server.state)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            base=f"http://127.0.0.1:{srv.server_port}"
            def post(path,body):
                try:
                    r=urllib.request.urlopen(base+path,json.dumps(body).encode(),timeout=30)
                    return r.status,json.loads(r.read())
                except urllib.error.HTTPError as err:
                    data=json.loads(err.read());err.close();return err.code,data
            try:
                code,data=post("/api/turn",dict(rev=0,person=self.staff["id"],text="打烊结算"))
                self.assertEqual(code,200);self.assertEqual(data["day"],2)
                code,data=post("/api/undo",{})
                self.assertEqual(code,200);self.assertEqual(data["day"],1)
                self.assertEqual(data["gold"],85)
            finally:srv.shutdown()

if __name__=="__main__":unittest.main()
