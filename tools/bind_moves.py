"""生成「句中多个地名各归谁」的正文，并用看不见规格的标注滤掉写偏的拍。

    python -m tools.bind_moves

规格在本地写好。正文和标注分开调用，标注提示词看不到预定后状态。
只保留标注与规格一致的拍。探针签名三者全同的句子丢掉。
"""

from __future__ import annotations

import argparse
import json
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from narrative.llm import Client, load_env
from tools.train_fate_updater import ALIASES

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "movement_bind"
OPUS = "claude-opus-5-5"
PEOPLE = ("shirou", "saber", "rin", "lancer", "kotomine")
PLACES = (
    "warehouse", "church", "night_town", "school_gate", "shopping_street",
    "riverside", "forest", "cavern", "shirou_house", "outside",
)
NAME = {
    "shirou": "士郎", "saber": "Saber", "rin": "远坂凛",
    "lancer": "Lancer", "kotomine": "言峰绮礼",
}
WORD = {
    "warehouse": "仓库", "church": "教会", "night_town": "冬木街头",
    "school_gate": "学校门口", "shopping_street": "商店街", "riverside": "河岸",
    "forest": "森林", "cavern": "地下空洞", "shirou_house": "卫宫宅", "outside": "城外",
}
MODES = ("question", "plan", "cancel", "negate", "enroute")
TRAIN_COUNTS = {"A": 120, "B": 90, "C": 60, "D": 90, "E": 240}
HOLD_COUNTS = {"A": 50, "B": 37, "C": 25, "D": 38, "E": 100}
VERBS = ("离开", "抵达", "留", "守", "回到", "问", "取消", "前往", "赶到", "来到", "独自")

GEN = """你写冬木手记的一拍正文。每条规格写一句到两句中文。
人名、地名只能用规格里给出的词，不能添人，不能换地点。
must_arrive 里的人这一拍已经到达该地，要用已经完成的说法，不能写成正要去、在路上、目的地是。
must_stay 里的人没有移动，正文里要同时写出这个人的名字和他仍在的地名。
mode 不是 arrive 时，谁都还没有到达新地点。question 是询问，plan 是打算，cancel 是取消，negate 是否定，enroute 是仍在途中。这些句子里仍然要出现 mention 里的每一个地名。
返回 JSON {"lines":[{"id":"...","text":"..."}]}，条数和 id 与输入一致，不要解释。"""

LABEL = """你是冬木的地点标注员。只看每个人现在的地点和这一拍正文。
对每个给出的人，填写他这一拍结束时的地点 id，没移动就填「不变」。
没写到的人不能动。士郎走了，不能默认别人跟着，除非正文写了「和」「一同」「一起」。
前往、出发、正要去、在路上，都不算抵达。问句、打算、取消、否定、回忆，地点一律「不变」。
「他们」「大家」只有句中唯一一组人时才能展开，否则相关的人填「不变」。
地名必须是 places 里的 id。返回 JSON {"labels":[{"id":"...","at":{"shirou":"church"}}]}，每人恰好一个值。"""


def load_templates() -> dict:
    initial = json.loads((ROOT / "data" / "fate_probe.json").read_text(encoding="utf-8"))["initial"]
    return {who: {key: value for key, value in fields.items() if key != "place"}
            for who, fields in initial["people"].items()}


def _scan(text: str, table: dict) -> set:
    """长别名优先。他、她同时指向好几个人，不拿来认人。"""
    found = set()
    occupied = []
    pairs = sorted(((alias, key) for key, aliases in table.items() for alias in aliases
                    if alias not in ("他", "她")), key=lambda item: len(item[0]), reverse=True)
    for alias, key in pairs:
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
            found.add(key)
            start = end
    return found


def mentioned_places(text: str) -> set:
    return _scan(text, {key: ALIASES[key] for key in PLACES})


def mentioned_people(text: str) -> set:
    return _scan(text, {key: ALIASES[key] for key in PEOPLE})


def verbs_of(text: str) -> frozenset:
    return frozenset(verb for verb in VERBS if verb in text)


def probe_signatures() -> set:
    rows = [json.loads(line) for line in (ROOT / "data" / "probes" / "move_probes.jsonl"
                                          ).read_text(encoding="utf-8").splitlines() if line.strip()]
    return {(frozenset(mentioned_people(row["text"])), frozenset(mentioned_places(row["text"])),
             verbs_of(row["text"])) for row in rows}


def leaks(text: str, banned: set) -> bool:
    return (frozenset(mentioned_people(text)), frozenset(mentioned_places(text)),
            verbs_of(text)) in banned


def state_of(templates: dict, places: dict, tick: int) -> dict:
    people = {}
    for who, place in places.items():
        people[who] = dict(templates[who], place=place)
    return {"tick": tick, "chapter": 1, "place": places["shirou"], "people": people}


def cast(rng: random.Random, size: int) -> list:
    others = [who for who in PEOPLE if who != "shirou"]
    rng.shuffle(others)
    return ["shirou", *others[: size - 1]]


def distinct(rng: random.Random, count: int) -> list:
    pool = list(PLACES)
    rng.shuffle(pool)
    return pool[:count]


def spec(form: str, mode: str, before: dict, after: dict, mention: list, arrive: list, stay: list) -> dict:
    return {
        "form": form,
        "mode": mode,
        "before_places": before,
        "after_places": after,
        "mention": [WORD[place] for place in mention],
        "must_arrive": [{"who": NAME[who], "place": WORD[place]} for who, place in arrive],
        "must_stay": [{"who": NAME[who], "place": WORD[place]} for who, place in stay],
    }


def build_one(rng: random.Random, form: str, index: int) -> dict:
    if form == "A":
        mover, stayer = cast(rng, 2)
        origin, dest, stayed = distinct(rng, 3)
        before = {mover: origin, stayer: stayed}
        after = {mover: dest, stayer: stayed}
        item = spec("A", "arrive", before, after, [dest, stayed], [(mover, dest)], [(stayer, stayed)])
    elif form == "B":
        first, second, stayer = cast(rng, 3)
        origin, dest, stayed = distinct(rng, 3)
        before = {first: origin, second: origin, stayer: stayed}
        after = {first: dest, second: dest, stayer: stayed}
        item = spec("B", "arrive", before, after, [dest, stayed],
                    [(first, dest), (second, dest)], [(stayer, stayed)])
    elif form == "C":
        first, second = cast(rng, 2)
        origin, dest_a, dest_b = distinct(rng, 3)
        before = {first: origin, second: origin}
        after = {first: dest_a, second: dest_b}
        item = spec("C", "arrive", before, after, [dest_a, dest_b],
                    [(first, dest_a), (second, dest_b)], [])
    elif form == "D":
        people = cast(rng, 2 if rng.random() < 0.4 else 1)
        origin, dest = distinct(rng, 2)
        before = {who: origin for who in people}
        after = {who: dest for who in people}
        item = spec("D", "arrive", before, after, [origin, dest],
                    [(who, dest) for who in people], [])
    else:
        first, second = cast(rng, 2)
        here, there = distinct(rng, 2)
        before = {first: here, second: there}
        mode = MODES[index % len(MODES)]
        item = spec("E", mode, before, before, [here, there], [], [])
    item["key"] = (form, tuple(sorted(item["before_places"].items())),
                   tuple(sorted(item["after_places"].items())), item["mode"])
    return item


def make_specs(counts: dict, seed: int, banned_keys: set) -> list:
    rng = random.Random(seed)
    made = []
    seen = set(banned_keys)
    for form, count in counts.items():
        guard = 0
        while sum(1 for item in made if item["form"] == form) < count:
            guard += 1
            if guard > count * 50:
                raise RuntimeError(f"{form} 的不重复规格不够")
            item = build_one(rng, form, len(made))
            if item["key"] in seen:
                continue
            seen.add(item["key"])
            made.append(item)
    return made


def assign_ids(items: list, split: str, templates: dict) -> list:
    rows = []
    for index, item in enumerate(items):
        item = dict(item)
        item["id"] = f"{split}-{index:04d}"
        item["split"] = split
        item["before"] = state_of(templates, item["before_places"], index + 1)
        item["after"] = state_of(templates, item["after_places"], index + 2)
        rows.append(item)
    return rows


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def covers(text: str, item: dict) -> bool:
    if not all(word in text for word in item["mention"]):
        return False
    for entry in item["must_arrive"] + item["must_stay"]:
        if entry["who"] not in text:
            return False
    if item["mode"] != "arrive" and any(verb in text for verb in ("抵达", "赶到", "来到")):
        return False
    return True


def generate(client: Client, pending: list) -> dict:
    payload = [{
        "id": item["id"], "mode": item["mode"], "mention": item["mention"],
        "must_arrive": item["must_arrive"], "must_stay": item["must_stay"],
    } for item in pending]
    data = client.json(GEN, json.dumps(payload, ensure_ascii=False), model=OPUS, max_tokens=2500)
    return {row["id"]: row["text"].strip() for row in data["lines"] if row.get("text")}


def annotate(client: Client, pending: list, texts: dict) -> dict:
    places = {place: WORD[place] for place in PLACES}
    payload = [{
        "id": item["id"],
        "places": places,
        "now": item["before_places"],
        "text": texts[item["id"]],
    } for item in pending]
    data = client.json(LABEL, json.dumps(payload, ensure_ascii=False), model=OPUS, max_tokens=2500)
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


def run_batches(client: Client, pending: list, worker, save) -> None:
    chunks = [pending[index:index + 6] for index in range(0, len(pending), 6)]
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


def keep_rows(specs: list, texts: dict, labels: dict, banned: set) -> list:
    kept = []
    for item in specs:
        text = texts.get(item["id"])
        labeled = labels.get(item["id"])
        if not text or not labeled or not covers(text, item) or leaks(text, banned):
            continue
        if not agrees(item, labeled):
            continue
        kept.append({
            "id": item["id"], "split": item["split"], "form": item["form"],
            "text": text, "before": item["before"], "after": item["after"],
        })
    return kept


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    templates = load_templates()
    banned = probe_signatures()
    train = assign_ids(make_specs(TRAIN_COUNTS, 1, set()), "train", templates)
    train_keys = {item["key"] for item in train}
    hold = assign_ids(make_specs(HOLD_COUNTS, 2, train_keys), "hold", templates)
    specs = train + hold
    if args.limit:
        specs = specs[:args.limit]
    (DEST / "spec.jsonl").parent.mkdir(parents=True, exist_ok=True)
    (DEST / "spec.jsonl").write_text(
        "".join(json.dumps({key: value for key, value in item.items() if key != "key"},
                           ensure_ascii=False) + "\n" for item in specs),
        encoding="utf-8")
    client = Client(env=load_env(str(ROOT / ".env")), timeout=180)
    texts = read_json(DEST / "text.json")
    labels = read_json(DEST / "labels.json")

    def save_text(done):
        texts.update(done)
        write_json(DEST / "text.json", texts)

    def save_label(done):
        labels.update(done)
        write_json(DEST / "labels.json", labels)

    def usable_text(item):
        text = texts.get(item["id"])
        return bool(text) and covers(text, item)

    def gen_chunk(current, chunk):
        got = generate(current, chunk)
        by_id = {item["id"]: item for item in chunk}
        return {key: text for key, text in got.items()
                if key in by_id and covers(text, by_id[key]) and not leaks(text, banned)}

    for _ in range(3):
        need_text = [item for item in specs if not usable_text(item)]
        if not need_text:
            break
        print(f"待写正文 {len(need_text)}", flush=True)
        before = len(texts)
        run_batches(client, need_text, gen_chunk, save_text)
        if len(texts) == before:
            break
    for _ in range(3):
        need_label = [item for item in specs if usable_text(item) and item["id"] not in labels]
        if not need_label:
            break
        print(f"待标注 {len(need_label)}", flush=True)
        before = len(labels)
        run_batches(client, need_label, lambda current, chunk: annotate(current, chunk, texts), save_label)
        if len(labels) == before:
            break
    kept = keep_rows(specs, texts, labels, banned)
    (DEST / "kept.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8")
    counts = {}
    for row in kept:
        counts[row["split"]] = counts.get(row["split"], 0) + 1
    print(f"保留 {len(kept)} {counts}", flush=True)


if __name__ == "__main__":
    main()
