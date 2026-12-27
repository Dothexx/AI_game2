"""从冬木手记的 LLM 导演那里采集 (状态, 台词, 状态增量) 训练样本。

这一步是在**蒸馏**：导演每拍给出 ``people`` 增量，那就是"这段文字改了什么"的标签。
采到之后网络就有在这个 schema 上训练的素材，也才有可能接管写回。

    python tools/harvest_fate.py --turns 10 --out data/fate_turns.jsonl
"""

import argparse
import json
import threading
import time
import urllib.error
import urllib.request

from narrative.fate_beat import apply_changes

BASE = "http://127.0.0.1:8767"
HEADERS = {"Origin": BASE, "Content-Type": "application/json; charset=utf-8"}

PLAYERS = [
    "先确认Saber的伤势，再问她刚才那一击是谁打过来的。",
    "答应Saber，把手伸过去。",
    "问Saber，能不能追上那个蓝衣的从者。",
    "决定去学校门口找远坂凛，问她到底知道多少。",
    "让Saber留在仓库，自己一个人出门。",
    "在商店街停下来，观察有没有人跟着。",
    "去教会，问言峰绮礼关于圣杯战争的事。",
    "回到卫宫宅，把今晚发生的事告诉Saber。",
    "和Saber一起检查仓库的结界。",
    "决定先休息，天亮再说。",
]


def post(path: str, payload: dict, timeout: int = 200) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(BASE + path, data=body, headers=HEADERS,
                                     method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--turns", type=int, default=8)
    parser.add_argument("--seed-file", default="data/fate_probe.json")
    parser.add_argument("--out", default="data/fate_turns.jsonl")
    parser.add_argument("--chains", type=int, default=1,
                        help="并行跑几条独立的回合链")
    args = parser.parse_args()

    base = json.load(open(args.seed_file, encoding="utf-8"))
    records = []
    lock = threading.Lock()

    def chain(index: int):
        initial = json.loads(json.dumps(base["initial"]))
        history = [list(pair) for pair in base.get("history", [])]
        local = []
        for turn in range(args.turns):
            player = PLAYERS[(turn + index * 3) % len(PLAYERS)]
            payload = {
                "player": player,
                "initial": initial,
                "terms": base.get("terms"),
                "places": base.get("places"),
                "peopleNames": base.get("peopleNames"),
                "history": history[-12:],
                "nextEvent": None,
                "requiredArrival": None,
            }
            try:
                result = post("/script", payload)
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as error:
                print(f"链{index} 第 {turn + 1} 回合失败：{error}")
                break
            beats = result.get("beats") or []
            state = json.loads(json.dumps(initial))
            for beat in beats:
                before = json.loads(json.dumps(state))
                changes = beat.get("people") or {}
                state = apply_changes(before, changes)
                local.append({"chain": index, "turn": turn, "who": beat.get("who"),
                              "kind": beat.get("kind"), "text": beat.get("text", ""),
                              "people": changes, "before": before,
                              "after": json.loads(json.dumps(state))})
                history.append([beat.get("who", "narrator"), beat.get("text", "")])
            initial = state
        with lock:
            records.extend(local)
            print(f"链{index} 完成 {len(local)} 拍")

    threads = [threading.Thread(target=chain, args=(i,)) for i in range(args.chains)]
    started = time.time()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"总用时 {time.time() - started:.0f}s")

    with open(args.out, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    changed = sum(1 for r in records if r["people"])
    print(f"\n共 {len(records)} 拍，其中 {changed} 拍带状态增量 → {args.out}")


if __name__ == "__main__":
    main()
