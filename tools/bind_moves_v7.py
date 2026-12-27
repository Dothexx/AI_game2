"""v7 绑定正文：句式骨架和 v6 不共用，留出集按骨架切开。

    python -m tools.bind_moves_v7
    python -m tools.bind_moves_v7 --limit 8

规格在本地写好。训练和留出用两套提示词、两套插入句。
标注员看不到规格。只保留与规格一致、且骨架不撞车的拍。
"""

from __future__ import annotations

import argparse
import json
import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from narrative.llm import Client, load_env
from tools.bind_moves import LABEL, PEOPLE, PLACES, load_templates, state_of
from tools.train_fate_updater import ALIASES

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "movement_bind_v7"
OLD = ROOT / "data" / "movement_bind" / "kept.jsonl"
OPUS = "claude-opus-5-5"
NAME = {
    "shirou": "士郎", "saber": "Saber", "rin": "远坂凛",
    "lancer": "Lancer", "kotomine": "言峰绮礼",
}
ARRIVE = ("抵达", "到了", "回到", "赶到", "走进", "来到", "出现在", "进了")
STAY = ("留在", "守着", "还在", "没走", "继续待在", "仍在")
TRAIN_N = {"A": 240, "B": 180, "C": 300, "D": 160, "E": 320}
HOLD_N = {"A": 60, "B": 45, "C": 75, "D": 40, "E": 80}
TRAIN_OBJECTS = (
    "外套", "油灯", "木门", "雨丝", "夜风", "长剑", "地图", "铜钥", "信封", "绷带",
    "火把", "茶杯", "窗纸", "靴印", "灰尘", "烛台", "绳结", "斗篷", "手甲", "发带",
    "药瓶", "干粮", "水壶", "火盆", "木箱", "铁钉", "破布", "手套", "披肩", "号角",
    "铃铛", "棋子", "书页", "墨迹", "瓦片", "蛛网",
)
TRAIN_ACTS = (
    "在脚边停住", "被风掀起", "没人去碰", "映着光", "轻轻响了一下", "掉在地上",
    "还是湿的", "被随手放下", "遮住了半边", "晃了一下", "沾着泥", "静静躺着",
)
HOLD_OBJECTS = (
    "石阶", "栏杆", "蒲团", "香灰", "花瓶", "帘子", "坐垫", "木梳", "镜子", "披风",
    "酒壶", "灯油", "炭盆", "席子", "屏风", "笔架", "砚台", "伞骨", "香囊", "算盘",
)
HOLD_ACTS = (
    "被人看了一眼", "没有人提起", "静静立着", "积了一层灰",
    "映出人影", "微微摇晃", "放在一旁", "已经凉了",
)
E_MARK = {"question": "？", "plan": "打算", "cancel": "取消", "negate": "不去", "enroute": "途中"}

GEN_TRAIN = """你写冬木手记的一拍，两到三句。只使用规格里给出的人名和地名。
移动的人必须用规格里的 arrive_verb，不要换成别的抵达说法。
留下的人必须用规格里的 stay_verb，写出他的名字和地点。
order 为 stay_first 时，留下的那句放在抵达的那句前面；为 move_first 时相反。
leave 不为空时，正文里要有「离开」和 leave 的地名，这个地名是出发地。
distractor 不为空时，提到这个地名，但不能写成任何人到达那里。
aside 必须原样出现，它不改变地点。
没有 arrive 的拍，谁都还没到新地点，禁止使用抵达、到了、回到、赶到、走进、来到、出现在、进了。
不要写成「已经抵达……仍留在」。
返回 JSON {"lines":[{"id":"...","text":"..."}]}，id 与输入一致。"""

GEN_HOLD = """你写冬木手记的一拍，两到三句，中间夹一句不改变地点的话。只使用规格里给出的人名和地名。
移动的人必须用规格里的 arrive_verb。留下的人必须用 stay_verb，写出名字和地点。
order 为 stay_first 时，留下的那句在抵达之前。
leave 不为空时写出「离开」和那个出发地。distractor 只是被提到，没有人到达。
aside 必须原样出现。
没有 arrive 的拍禁止使用抵达、到了、回到、赶到、走进、来到、出现在、进了。
不要写成「已经抵达……仍留在」。
返回 JSON {"lines":[{"id":"...","text":"..."}]}，id 与输入一致。"""


def surfaces(place: str) -> tuple:
    """互相包含的别名只留较长的，短名另外判断，避免「学校」套进「学校门口」。"""
    aliases = list(ALIASES[place])
    kept = []
    for alias in sorted(aliases, key=len, reverse=True):
        if any(alias in other and alias != other for other in kept):
            continue
        kept.append(alias)
    short = [alias for alias in aliases if alias not in kept]
    return tuple(kept + short)


def appears(text: str, word: str, place: str) -> bool:
    scrubbed = text
    for alias in sorted(ALIASES[place], key=len, reverse=True):
        if alias != word and word in alias:
            scrubbed = scrubbed.replace(alias, "\0")
    return word in scrubbed


def skeleton(text: str) -> str:
    """人名换成 <P>，地名换成 <L>。剩下的字串用来切开训练和留出。"""
    pairs = []
    for display in NAME.values():
        pairs.append((display, "<P>"))
    for who in PEOPLE:
        for alias in ALIASES[who]:
            if alias not in ("他", "她"):
                pairs.append((alias, "<P>"))
    for place in PLACES:
        for alias in ALIASES[place]:
            pairs.append((alias, "<L>"))
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    hits = []
    occupied = []
    for alias, token in pairs:
        start = 0
        while True:
            index = text.find(alias, start)
            if index < 0:
                break
            end = index + len(alias)
            if any(not (end <= left or index >= right) for left, right in occupied):
                start = index + 1
                continue
            occupied.append((index, end))
            hits.append((index, end, token))
            start = end
    hits.sort()
    parts = []
    cursor = 0
    for index, end, token in hits:
        parts.append(text[cursor:index])
        parts.append(token)
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def load_banned() -> set:
    banned = set()
    for line in OLD.read_text(encoding="utf-8").splitlines():
        if line.strip():
            banned.add(skeleton(json.loads(line)["text"]))
    probe = ROOT / "data" / "probes" / "move_probes.jsonl"
    for line in probe.read_text(encoding="utf-8").splitlines():
        if line.strip():
            banned.add(skeleton(json.loads(line)["text"]))
    return banned


def aside_pool(split: str) -> list:
    objects = TRAIN_OBJECTS if split == "train" else HOLD_OBJECTS
    acts = TRAIN_ACTS if split == "train" else HOLD_ACTS
    pool = [f"{obj}{act}。" for obj in objects for act in acts]
    return pool * 3


def word_for(place: str, index: int) -> str:
    options = surfaces(place)
    return options[index % len(options)]


def make_specs(templates: dict) -> list:
    rng = random.Random(11)
    counts = Counter()
    specs = []
    pools = {"train": aside_pool("train"), "hold": aside_pool("hold")}
    rng.shuffle(pools["train"])
    rng.shuffle(pools["hold"])
    plan = []
    for form, count in TRAIN_N.items():
        plan.extend((form, "train") for _ in range(count))
    for form, count in HOLD_N.items():
        plan.extend((form, "hold") for _ in range(count))
    stay_first_left = {"train": 480, "hold": 120}
    leave_left = {"train": 200, "hold": 50}
    distract_left = {"train": 240, "hold": 60}
    for index, (form, split) in enumerate(plan):
        people = ["shirou", *rng.sample([who for who in PEOPLE if who != "shirou"], 2 if form in ("B", "C") else 1)]
        if form == "D" and rng.random() < 0.4:
            people = people[:2]
        elif form == "A":
            people = people[:2]
        elif form == "E":
            people = people[:2]
        dests = []
        if form == "C":
            dests = [pick(counts), pick(counts, dests)]
        elif form != "E":
            dests = [pick(counts)]
        stay_place = pick(counts, dests, assign=False) if form in ("A", "B", "C") else None
        origin = pick(counts, dests + ([stay_place] if stay_place else []), assign=False)
        distractor = None
        if form != "E" and distract_left[split] > 0:
            distractor = pick(counts, dests + [stay_place, origin], assign=False)
            distract_left[split] -= 1
        leave = form == "D" or (form in ("A", "B", "C") and leave_left[split] > 0)
        if leave and form != "D":
            leave_left[split] -= 1
        order = "move_first"
        if form in ("A", "B", "C") and stay_first_left[split] > 0:
            order = "stay_first"
            stay_first_left[split] -= 1
        mover_n = 2 if form in ("B", "C", "D") and len(people) > 2 or (form == "D" and len(people) == 2) else 1
        if form == "B":
            movers, stayer = people[:2], people[2]
        elif form == "C":
            movers, stayer = people[:2], people[2]
        elif form == "A":
            if rng.random() < 0.5:
                movers, stayer = [people[0]], people[1]
            else:
                movers, stayer = [people[1]], people[0]
        elif form == "D":
            movers, stayer = people[:2] if len(people) > 1 and mover_n == 2 else [people[0]], None
            if len(people) == 1:
                movers = [people[0]]
        else:
            movers, stayer = [], None
        before = {}
        after = {}
        for who in movers:
            before[who] = origin
            after[who] = dests[0] if form != "C" else dests[movers.index(who) if who in movers else 0]
        if form == "C":
            after[movers[0]] = dests[0]
            after[movers[1]] = dests[1]
            before[movers[0]] = origin
            before[movers[1]] = origin
        if stayer:
            before[stayer] = stay_place
            after[stayer] = stay_place
        if form == "E":
            here, there = pick(counts, assign=False), pick(counts, assign=False)
            while there == here:
                there = pick(counts, [here], assign=False)
            before = {people[0]: here, people[1]: there}
            after = dict(before)
            stay_place = None
            origin = here
            distractor = there
        arrive_verb = ARRIVE[counts["arrive"] % len(ARRIVE)] if form != "E" else None
        if form != "E":
            counts["arrive"] += 1
        stay_verb = STAY[counts["stay"] % len(STAY)] if stayer else None
        if stayer:
            counts["stay"] += 1
        aside = pools[split].pop()
        item = {
            "split": split, "form": form, "order": order,
            "arrive_verb": arrive_verb, "stay_verb": stay_verb,
            "leave": word_for(origin, index) if leave else None,
            "distractor": word_for(distractor, index + 1) if distractor and form != "E" else None,
            "aside": aside,
            "mode": ("question", "plan", "cancel", "negate", "enroute")[index % 5] if form == "E" else "arrive",
            "before_places": before, "after_places": after,
        }
        item["must_arrive"] = []
        if form == "C":
            item["must_arrive"] = [
                {"who": NAME[movers[0]], "place": word_for(dests[0], index), "id": dests[0]},
                {"who": NAME[movers[1]], "place": word_for(dests[1], index + 3), "id": dests[1]},
            ]
        elif movers:
            item["must_arrive"] = [
                {"who": NAME[who], "place": word_for(dests[0], index), "id": dests[0]} for who in movers
            ]
        item["must_stay"] = []
        if stayer:
            item["must_stay"] = [{"who": NAME[stayer], "place": word_for(stay_place, index + 2), "id": stay_place}]
        if form == "E":
            item["mention_places"] = [
                {"place": word_for(before[who], index + offset), "id": before[who]}
                for offset, who in enumerate(before)
            ]
        specs.append(item)
    for offset, item in enumerate(specs):
        item["id"] = f"{item['split']}-{offset:04d}"
        item["before"] = state_of(templates, item["before_places"], offset + 1)
        item["after"] = state_of(templates, item["after_places"], offset + 2)
    return specs


def pick(counts: Counter, banned=(), assign: bool = True) -> str:
    """目的地按出现次数轮转，教会在次数相同时先取。出发地和干扰地不占这个名额。"""
    banned = {place for place in banned if place}
    pool = [place for place in PLACES if place not in banned]
    if assign:
        place = min(pool, key=lambda name: (counts[name], name != "church", name))
        counts[place] += 1
        return place
    counts["_other"] += 1
    return pool[counts["_other"] % len(pool)]


def has_verb(text: str, verb: str, group: tuple) -> bool:
    """短动词不能借「回到了」里的「到了」蒙混过关。"""
    scrubbed = text
    for other in sorted(group, key=len, reverse=True):
        if other != verb and verb in other:
            scrubbed = scrubbed.replace(other, "\0")
    for extra in ("回到了", "赶到了", "来到了"):
        if verb in extra and verb != extra:
            scrubbed = scrubbed.replace(extra, "\0")
    return verb in scrubbed


def covers(text: str, item: dict) -> bool:
    if text.count("。") + text.count("？") < 2:
        return False
    if item["aside"] not in text:
        return False
    if item["form"] == "E":
        if any(has_verb(text, verb, ARRIVE) for verb in ARRIVE):
            return False
        if E_MARK[item["mode"]] not in text:
            return False
        for entry in item["mention_places"]:
            if not appears(text, entry["place"], entry["id"]):
                return False
        for who in item["before_places"]:
            if NAME[who] not in text:
                return False
        return True
    if not has_verb(text, item["arrive_verb"], ARRIVE):
        return False
    if item["stay_verb"] and not has_verb(text, item["stay_verb"], STAY):
        return False
    if item["order"] == "stay_first" and text.find(item["stay_verb"]) > text.find(item["arrive_verb"]):
        return False
    if item["order"] == "move_first" and item["stay_verb"] and text.find(item["stay_verb"]) < text.find(item["arrive_verb"]):
        return False
    if item["leave"] and ("离开" not in text or item["leave"] not in text):
        return False
    if item["distractor"] and item["distractor"] not in text:
        return False
    for entry in item["must_arrive"] + item["must_stay"]:
        if entry["who"] not in text or not appears(text, entry["place"], entry["id"]):
            return False
    return True


def quotas(specs: list) -> dict:
    """规格上的硬名额。正文验收要求这些标记原样出现，所以留下的拍仍要满足同一组比例。"""
    total = len(specs)
    move = [item for item in specs if item["form"] != "E"]
    stay = [item for item in specs if item["stay_verb"]]
    arrive_n = Counter(item["arrive_verb"] for item in move)
    stay_n = Counter(item["stay_verb"] for item in stay)
    dest_n = Counter(entry["id"] for item in move for entry in item["must_arrive"])
    return {
        "beats": total,
        "split_dest": sum(item["form"] == "C" for item in specs) / total,
        "stay_first": sum(item["order"] == "stay_first" for item in specs) / total,
        "leave": sum(bool(item["leave"]) for item in specs) / total,
        "single_stay": sum(item["form"] == "A" for item in specs) / total,
        "distractor": sum(bool(item["distractor"]) for item in specs) / total,
        "arrive_cap": max(arrive_n.values()) / len(move),
        "stay_cap": max(stay_n.values()) / len(stay),
        "arrive_kinds": len(arrive_n),
        "stay_kinds": len(stay_n),
        "dest_floor": min(dest_n.values()) / sum(dest_n.values()),
        "church_dest": dest_n["church"] / sum(dest_n.values()),
        "aside_overlap": len({item["aside"] for item in specs if item["split"] == "train"}
                             & {item["aside"] for item in specs if item["split"] == "hold"}),
    }


def assert_quotas(specs: list) -> dict:
    stats = quotas(specs)
    checks = {
        "split_dest": stats["split_dest"] >= 0.25,
        "stay_first": stats["stay_first"] >= 0.40,
        "leave": stats["leave"] >= 0.30,
        "single_stay": stats["single_stay"] >= 0.20,
        "distractor": stats["distractor"] >= 0.20,
        "arrive_cap": stats["arrive_cap"] <= 0.25,
        "stay_cap": stats["stay_cap"] <= 0.25,
        "arrive_kinds": stats["arrive_kinds"] >= 8,
        "stay_kinds": stats["stay_kinds"] >= 6,
        "dest_floor": stats["dest_floor"] >= 0.05,
        "church_dest": stats["church_dest"] >= 0.05,
        "aside_overlap": stats["aside_overlap"] == 0,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise RuntimeError(f"规格名额不够：{failed} {stats}")
    return stats


def payload(item: dict) -> dict:
    data = {
        "id": item["id"], "order": item["order"], "aside": item["aside"],
        "arrive_verb": item["arrive_verb"], "stay_verb": item["stay_verb"],
        "leave": item["leave"], "distractor": item["distractor"],
        "arrive": [{"who": entry["who"], "place": entry["place"]} for entry in item.get("must_arrive") or []],
        "stay": [{"who": entry["who"], "place": entry["place"]} for entry in item.get("must_stay") or []],
    }
    if item["form"] == "E":
        data["mention"] = [entry["place"] for entry in item["mention_places"]]
        data["people"] = [NAME[who] for who in item["before_places"]]
        data["mode"] = item["mode"]
        data["write"] = f"谁都没有到达新地点，正文里要有「{E_MARK[item['mode']]}」。"
    else:
        order = "先写留下的人，再写到达的人" if item["order"] == "stay_first" else "先写到达的人，再写留下的人"
        data["write"] = order + "。arrive 用 arrive_verb，stay 用 stay_verb。aside 原样放入。"
    return data


def generate(client: Client, pending: list) -> dict:
    family = pending[0]["split"]
    prompt = GEN_TRAIN if family == "train" else GEN_HOLD
    data = client.json(prompt, json.dumps([payload(item) for item in pending], ensure_ascii=False),
                       model=OPUS, max_tokens=2500)
    return {row["id"]: row["text"].strip() for row in data["lines"] if row.get("text")}


def annotate(client: Client, pending: list, texts: dict) -> dict:
    places = {place: ALIASES[place][0] for place in PLACES}
    body = [{
        "id": item["id"], "places": places,
        "now": item["before_places"], "text": texts[item["id"]],
    } for item in pending]
    data = client.json(LABEL, json.dumps(body, ensure_ascii=False), model=OPUS, max_tokens=2500)
    return {row["id"]: row["at"] for row in data["labels"]}


def agrees(item: dict, labeled: dict) -> bool:
    if set(labeled) != set(item["after_places"]):
        return False
    for who, dest in item["after_places"].items():
        got = labeled.get(who)
        if got == "不变":
            if dest != item["before_places"][who]:
                return False
        elif got != dest:
            return False
    return True


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def run_batches(client: Client, pending: list, worker, save) -> None:
    groups = {"train": [], "hold": []}
    for item in pending:
        groups[item["split"]].append(item)
    chunks = []
    for rows in groups.values():
        chunks.extend(rows[index:index + 4] for index in range(0, len(rows), 4))
    lock = threading.Lock()

    def one(chunk):
        try:
            return worker(client, chunk)
        except Exception as error:
            print(f"批次失败：{error}", flush=True)
            return {}

    with ThreadPoolExecutor(max_workers=3) as pool:
        for done in pool.map(one, chunks):
            if not done:
                continue
            with lock:
                save(done)
            print(f"写入 {len(done)} 条", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    banned = load_banned()
    specs = make_specs(load_templates())
    spec_stats = assert_quotas(specs)
    if args.limit:
        specs = specs[:args.limit]
    print(json.dumps(spec_stats, ensure_ascii=False), flush=True)
    DEST.mkdir(parents=True, exist_ok=True)
    client = Client(env=load_env(str(ROOT / ".env")), timeout=180)
    texts = read_json(DEST / "text.json")
    labels = read_json(DEST / "labels.json")

    def save_text(done):
        texts.update(done)
        write_json(DEST / "text.json", texts)

    def save_label(done):
        labels.update(done)
        write_json(DEST / "labels.json", labels)

    used = Counter()
    good = {}
    for item in specs:
        text = texts.get(item["id"])
        if text and covers(text, item):
            form = skeleton(text)
            if form not in banned and used[form] < 3:
                used[form] += 1
                good[item["id"]] = text
    for key in list(texts):
        if key not in good:
            texts.pop(key, None)
            labels.pop(key, None)
    write_json(DEST / "text.json", texts)
    write_json(DEST / "labels.json", labels)

    def accept_new(item, text):
        if not covers(text, item):
            return False
        form = skeleton(text)
        return form not in banned and used[form] < 3

    def gen_chunk(current, chunk):
        got = generate(current, chunk)
        by_id = {item["id"]: item for item in chunk}
        kept = {}
        for key, text in got.items():
            item = by_id.get(key)
            if item and accept_new(item, text):
                used[skeleton(text)] += 1
                kept[key] = text
        return kept

    for _ in range(3):
        need = [item for item in specs if item["id"] not in texts]
        if not need:
            break
        print(f"待写正文 {len(need)}", flush=True)
        before = len(texts)
        run_batches(client, need, gen_chunk, save_text)
        if len(texts) == before:
            break
    for _ in range(3):
        need = [item for item in specs if item["id"] in texts and item["id"] not in labels]
        if not need:
            break
        print(f"待标注 {len(need)}", flush=True)
        before = len(labels)
        run_batches(client, need, lambda current, chunk: annotate(current, chunk, texts), save_label)
        if len(labels) == before:
            break
    kept = []
    disagreed = labeled_n = 0
    seen = Counter()
    for item in specs:
        text = texts.get(item["id"])
        labeled = labels.get(item["id"])
        if not text or not covers(text, item):
            continue
        form = skeleton(text)
        if form in banned or seen[form] >= 3:
            continue
        if labeled is None:
            continue
        labeled_n += 1
        if not agrees(item, labeled):
            disagreed += 1
            continue
        seen[form] += 1
        kept.append({
            "id": item["id"], "split": item["split"], "form": item["form"],
            "skeleton": form, "text": text, "before": item["before"], "after": item["after"],
        })
    train_skel = {row["skeleton"] for row in kept if row["split"] == "train"}
    hold_skel = {row["skeleton"] for row in kept if row["split"] == "hold"}
    if train_skel & hold_skel:
        raise RuntimeError("训练骨架和留出骨架有交集")
    (DEST / "kept.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8")
    survived = [item for item in specs if any(row["id"] == item["id"] for row in kept)]
    report = {
        "kept": len(kept),
        "labeled": labeled_n,
        "disagreed": disagreed,
        "disagreement": disagreed / labeled_n if labeled_n else None,
        "train": sum(row["split"] == "train" for row in kept),
        "hold": sum(row["split"] == "hold" for row in kept),
        "quotas": quotas(survived) if survived else None,
    }
    write_json(DEST / "report.json", report)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
