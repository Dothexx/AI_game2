import copy
import unittest

from narrative.tavern import Tavern
from tavern_server import Desk


class TavernTests(unittest.TestCase):
    def test_dispatch_reserves_reward_and_pay_releases_hero(self):
        g = Tavern(0)
        g.step("send/2/0")
        self.assertEqual(g.gold, 10)
        self.assertFalse(any(a.hero == 2 or a.kind == "send" and a.target == 0 for a in g.actions()))
        g.step("wait/-1/-1")
        h = g.heroes[2]
        self.assertEqual((h.level, h.owed, g.gold, g.material), (2, 2, 14, 4))
        self.assertEqual([a.kind for a in g.actions() if a.hero == 2], ["pay"])
        g.step("pay/2/-1")
        self.assertEqual((h.earnings, h.owed, g.gold), (2, 0, 14))
        self.assertTrue(any(a.hero == 2 and a.kind == "send" for a in g.actions()))

    def test_report_bonus_is_locked_until_return(self):
        g = Tavern(0)
        g.step("report/-1/-1")
        r = g.demand[0]
        i = max(range(6), key=lambda j: g.heroes[j].stats()[r])
        g.step("wait/-1/-1")
        g.step(f"send/{i}/{r}")
        self.assertFalse(g.priority(r))
        g.step("wait/-1/-1")
        self.assertEqual(g.gold, 17)

    def test_equipment_and_exchange_change_outcome(self):
        g = Tavern(0)
        before = g.heroes[4].stats()
        g.step("buy/-1/-1")
        g.step("barter/-1/-1")
        self.assertEqual((g.gold, g.material, g.stock), (9, 3, [2, 2]))
        g.step("equip/4/0")
        g.step("equip/4/1")
        self.assertEqual(g.heroes[4].stats(), (before[0]+1, before[1]+1, before[2]+3))
        self.assertFalse(any(a.kind == "equip" and a.hero == 4 for a in g.actions()))
        g.threat[2] = 15  # difficulty 7; base magic 5 would fail
        g.step("send/4/2")
        g.step("wait/-1/-1")
        self.assertEqual(g.heroes[4].level, 2)

    def test_failed_job_refunds_escrow_without_level(self):
        g = Tavern()
        g.step("send/4/0")
        g.step("wait/-1/-1")
        self.assertEqual((g.gold, g.heroes[4].level, g.heroes[4].owed), (12, 1, 0))

    def test_repair_and_invalid_actions(self):
        g = Tavern()
        g.wall = 8
        g.step("repair/-1/-1")
        self.assertEqual((g.wall, g.material), (10, 1))
        before = copy.deepcopy(vars(g))
        with self.assertRaises(ValueError):
            g.step("repair/-1/-1")
        self.assertEqual(vars(g), before)

    def test_idle_town_falls_and_stays_terminal(self):
        g = Tavern(23)
        while not g.result:
            g.step("wait/-1/-1")
        self.assertEqual((g.wall, g.actions()), (0, []))
        with self.assertRaises(ValueError):
            g.step("wait/-1/-1")

    def test_network_finishes_a_campaign(self):
        desk = Desk(372)
        while not desk.game.result:
            view = desk.view()
            self.assertEqual({a["id"] for a in view["actions"]}, {a.id for a in desk.game.actions()})
            desk.game.step(view["actions"][0]["id"])
        self.assertEqual(desk.game.tick, 30)
        self.assertGreater(desk.game.wall, 0)
        self.assertEqual(desk.view()["actions"], [])
