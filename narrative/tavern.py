"""雾渡镇工会。一个行动占一班，委托出发时锁定难度、实力和报酬。"""
from dataclasses import dataclass, field
import random

DAYS = 10
SHIFTS = ("早班", "午班", "晚班")
REGIONS = ("北门隘口", "枯木林", "灰塔遗址")
JOBS = ("护送守军", "追踪兽群", "封印裂隙")
ATTRS = ("武力", "追踪", "术法")
ROSTER = (
    ("苔羽", "精灵弓箭手", (2, 5, 1)),
    ("榛枝", "精灵德鲁伊", (1, 4, 4)),
    ("赤岩", "兽人战士", (5, 2, 1)),
    ("莱昂", "人类剑士", (4, 3, 1)),
    ("伊芙", "人类法师", (1, 2, 5)),
    ("白榆", "人类牧师", (3, 1, 4)),
)
SLOTS = ("武器", "护符")
GEAR = ("精钢武具", "守望护符")
KINDS = ("report", "send", "pay", "equip", "buy", "barter", "repair", "wait")
GROUP = dict(zip(KINDS, ("情报", "派遣", "结算", "装备", "交换", "交换", "城防", "值守")))


@dataclass(frozen=True)
class Action:
    kind: str
    hero: int = -1
    target: int = -1

    @property
    def id(self):
        return f"{self.kind}/{self.hero}/{self.target}"


@dataclass
class Mission:
    region: int
    due: int
    strength: int
    difficulty: int
    priority: bool


@dataclass
class Hero:
    name: str
    role: str
    base: tuple
    level: int = 1
    gear: list = field(default_factory=lambda: [False, False])
    mission: Mission | None = None
    owed: int = 0
    earnings: int = 0

    def stats(self):
        return tuple(x + self.level - 1 + int(self.gear[0]) +
                     int(self.gear[1] and i == 2) * 2 for i, x in enumerate(self.base))


class Tavern:
    def __init__(self, seed=0):
        rng = random.Random(seed)
        self.threat = [rng.randrange(2, 5) for _ in REGIONS]
        self.demand = [rng.randrange(3) for _ in range(DAYS)]
        self.heroes = [Hero(*row) for row in ROSTER]
        self.tick = 0
        self.wall = 10
        self.gold = 12
        self.stock = [1, 1]
        self.material = 3
        self.read_day = -1
        self.result = ""
        self.log = ["援军将在第十天夜里抵达。守住雾渡镇，每班可办理一件事务。"]

    @property
    def day(self):
        return min(DAYS, self.tick // len(SHIFTS) + 1)

    def priority(self, region):
        return self.read_day == self.day and region == self.demand[self.day - 1]

    def difficulty(self, region):
        return 2 + self.threat[region] // 3

    def open_regions(self):
        taken = {h.mission.region for h in self.heroes if h.mission}
        return [i for i in range(3) if i not in taken]

    def actions(self):
        if self.result:
            return []
        actions = [Action("wait")]
        if self.read_day != self.day:
            actions.append(Action("report"))
        if self.gold >= 3:
            actions.append(Action("buy"))
        if self.material >= 2:
            actions.append(Action("barter"))
            if self.wall < 10:
                actions.append(Action("repair"))
        regions = self.open_regions()
        for i, h in enumerate(self.heroes):
            if h.mission:
                continue
            if h.owed:
                actions.append(Action("pay", i))
                continue
            actions.extend(Action("equip", i, j) for j in range(2)
                           if self.stock[j] and not h.gear[j])
            if self.gold >= 2:
                actions.extend(Action("send", i, r) for r in regions)
        return actions

    def describe(self, a):
        h = self.heroes[a.hero] if a.hero >= 0 else None
        r = a.target
        if a.kind == "send":
            return f"{h.name} · {JOBS[r]}（{REGIONS[r]}，实力 {h.stats()[r]} / 难度 {self.difficulty(r)}）"
        if a.kind == "equip":
            return f"将{GEAR[r]}交给{h.name}"
        if a.kind == "pay":
            return f"向{h.name}支付已预留的 {h.owed} 金"
        return {"wait": "留守前台，等候回报", "report": "拆阅今日工会急函",
                "buy": "付 3 金换 2 份建材", "barter": "交 2 份建材换武具、护符各一件",
                "repair": "用 2 份建材修复 4 点城防"}[a.kind]

    def step(self, action_id):
        options = {a.id: a for a in self.actions()}
        if action_id not in options:
            raise ValueError("当前无法办理该事务")
        a = options[action_id]
        h = self.heroes[a.hero] if a.hero >= 0 else None
        r = a.target
        events = [self.describe(a)]
        if a.kind == "report":
            self.read_day = self.day
            r = self.demand[self.day - 1]
            events.append(f"工会急需「{JOBS[r]}」：本日受理，成功额外补助 3 金。")
        elif a.kind == "send":
            self.gold -= 2
            h.mission = Mission(r, self.tick + 2, h.stats()[r], self.difficulty(r), self.priority(r))
            events.append("预留酬金 2 金，两班后归队。")
        elif a.kind == "pay":
            h.earnings += h.owed
            h.owed = 0
        elif a.kind == "equip":
            self.stock[r] -= 1
            h.gear[r] = True
        elif a.kind == "buy":
            self.gold -= 3
            self.material += 2
        elif a.kind == "barter":
            self.material -= 2
            self.stock = [n + 1 for n in self.stock]
        elif a.kind == "repair":
            self.material -= 2
            self.wall = min(10, self.wall + 4)

        prefix = f"第{self.day}天 · {SHIFTS[self.tick % 3]}"
        self.tick += 1
        for hero in self.heroes:
            m = hero.mission
            if not m or m.due != self.tick:
                continue
            hero.mission = None
            if m.strength >= m.difficulty:
                hero.level += 1
                hero.owed = 2
                subsidy = 4 + 3 * m.priority
                self.gold += subsidy
                self.material += 1
                self.threat[m.region] = max(0, self.threat[m.region] - 5)
                events.append(f"{hero.name}完成{JOBS[m.region]}，升至 {hero.level} 级。危机 −5，工会拨 {subsidy} 金、建材 +1，酬金待领。")
            else:
                self.gold += 2
                events.append(f"{hero.name}失利归队，预留的 2 金退回。")
        if self.tick % 3 == 0:
            night = self.tick // 3
            growth = 1 + (night >= 5) + (night >= 9)
            self.threat = [x + growth for x in self.threat]
            damage = sum(max(0, x - 6) for x in self.threat)
            self.wall = max(0, self.wall - damage)
            events.append(f"入夜，各地危机 +{growth}，城防损失 {damage}。")
            if not self.wall:
                self.result = "城门失守，小镇被攻破。"
            elif night == DAYS:
                self.result = "援军抵达，雾渡镇守住了！"
        self.log.append(prefix + "｜" + " ".join(events))
