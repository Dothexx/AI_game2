"""便利店这一局的测试界面。状态由更新网络写，旁边对照剧本效果。

    python play_server.py

浏览器打开 http://127.0.0.1:8765/
"""

from __future__ import annotations

import json
import random
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from narrative import corpus
from narrative.updater import Updater
from narrative.world import apply_effects
from tavern_server import Desk, Handler as TavernHandler

ROOT = str(Path(__file__).resolve().parent)
MODEL = ROOT + r"\models\shop_updater"
PAGE = ROOT + r"\play.html"
HOST = "127.0.0.1"
PORT = 8765
MAX_TICKS = 28

PLACES = (
    ("front", "门口"),
    ("counter", "柜台"),
    ("back", "货架"),
    ("phone", "电话"),
)
PEOPLE = (
    ("A", "小林", "店员"),
    ("B", "客人", "客人"),
    ("C", "店长", "店长"),
)
GOAL = {
    "serve": "接待", "help": "帮忙", "leave": "离开", "find": "找东西",
    "cover": "遮掩", "wait": "等待", "done": "结束",
}
POS = {key: label for key, label in PLACES}
POS["away"] = "不在"
KEY = {"lost": "还没找到", "found": "已经找到"}
FLAGS = (
    ("A.met.B", "见过面"),
    ("A.knows.key", "知道钥匙在店里"),
    ("A.belief.lying", "觉得对方没说实话"),
    ("A.knows.c", "接过店长的电话"),
)


def _show(key: str, value) -> str:
    if value is None:
        return "无"
    if key.endswith(".pos"):
        return POS.get(value, str(value))
    if key.endswith(".goal"):
        return GOAL.get(value, str(value))
    if key == "world.key":
        return KEY.get(value, str(value))
    if isinstance(value, bool):
        return "是" if value else "否"
    return str(value)


def _label(key: str) -> str:
    who = {"A": "小林", "B": "客人", "C": "店长"}.get(key.split(".", 1)[0])
    if key == "world.key":
        return "钥匙"
    if key.endswith(".pos") and who:
        return who + "的位置"
    if key.endswith(".goal") and who:
        return who + "的目标"
    if key.endswith(".trust") and who:
        return who + "的信任"
    for flag, name in FLAGS:
        if key == flag:
            return name
    return key


def _compare(before: dict, after: dict, script: dict) -> list:
    """网络写回和剧本效果并排。时钟加一是这一步的推移，不拿来和剧本比。"""
    rows = []
    keys = (set(before) | set(after) | set(script)) - {"clock"}
    for key in sorted(keys):
        old, new, authored = before.get(key), after.get(key), script.get(key)
        if new == old and authored == old:
            continue
        rows.append({
            "key": key,
            "label": _label(key),
            "before": _show(key, old),
            "after": _show(key, new),
            "script": _show(key, authored),
            "ok": new == authored,
        })
    return rows


class Game:
    def __init__(self, seed: int, updater: Updater):
        self.seed = int(seed)
        self.updater = updater
        self.rng = random.Random(self.seed)
        self.state = corpus.initial_state(self.rng)
        self.last_played: dict = {}
        self.recent: list = []
        self.log: list = []
        self.ended = False

    def _choices(self) -> tuple[list, list]:
        legal = {storylet.id: storylet for storylet in corpus.candidates(self.state, self.last_played)}
        choices = [{
            "id": storylet.id,
            "text": storylet.text,
            "ending": bool(storylet.ends),
        } for storylet in corpus.WORLD if storylet.id in legal]
        blocked = []
        clock = int(self.state["clock"])
        for storylet in corpus.WORLD:
            if storylet.id in legal:
                continue
            _ok, why = storylet.applicable(self.state, self.last_played, clock)
            blocked.append({
                "id": storylet.id,
                "text": storylet.text,
                "why": "；".join(why) if why else "效果不合法",
            })
        return choices, blocked

    def view(self) -> dict:
        choices, blocked = self._choices()
        by_place: dict = {place: [] for place, _label in PLACES}
        extra = []
        people = []
        for who, name, role in PEOPLE:
            place = self.state.get(f"{who}.pos", "")
            person = {
                "id": who,
                "name": name,
                "role": role,
                "place": place,
                "goal": GOAL.get(self.state.get(f"{who}.goal"), str(self.state.get(f"{who}.goal", ""))),
                "trust": self.state.get(f"{who}.trust"),
            }
            people.append(person)
            if place in by_place:
                by_place[place].append(who)
            else:
                extra.append(who)
        places = [{"id": place, "label": label, "people": by_place[place]}
                  for place, label in PLACES]
        if extra:
            places.append({"id": "other", "label": "别处", "people": extra})
        return {
            "seed": self.seed,
            "ended": self.ended,
            "full": len(self.log) >= MAX_TICKS,
            "clock": int(self.state["clock"]),
            "key": KEY.get(self.state.get("world.key"), str(self.state.get("world.key"))),
            "flags": [{"label": label, "on": bool(self.state.get(key))} for key, label in FLAGS],
            "people": people,
            "places": places,
            "choices": [] if self.ended or len(self.log) >= MAX_TICKS else choices,
            "blocked": blocked,
            "log": list(self.log),
        }

    def step(self, storylet_id: str | None, auto: bool) -> dict:
        if self.ended or len(self.log) >= MAX_TICKS:
            raise ValueError("这一局已经停了")
        legal = corpus.candidates(self.state, self.last_played)
        if not legal:
            raise ValueError("没有可走的句子")
        if auto:
            scores = corpus.truth_scores(legal, self.state, self.last_played, self.recent, self.rng)
            chosen = legal[max(range(len(legal)), key=lambda i: scores[i])]
        else:
            chosen = next((storylet for storylet in legal if storylet.id == storylet_id), None)
            if chosen is None:
                raise ValueError("这句现在不能说")
        when = int(self.state["clock"])
        before = dict(self.state)
        script = apply_effects(before, chosen.effects)
        self.state = corpus.apply_text(self.state, chosen.text, self.updater)
        self.last_played[chosen.id] = when
        self.recent.append(chosen.family)
        if chosen.ends:
            self.ended = True
        self.log.append({
            "clock": when,
            "id": chosen.id,
            "text": chosen.text,
            "ending": bool(chosen.ends),
            "rows": _compare(before, self.state, script),
        })
        return self.view()


class App:
    def __init__(self):
        self.updater = Updater.load(MODEL)
        self.game = Game(0, self.updater)
        self.lock = threading.Lock()


APP = App()


class Handler(TavernHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.startswith("/tavern/"):
            return super().do_GET()
        parsed = urlparse(self.path)
        if parsed.path == "/":
            raw = open(PAGE, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/api/state":
            with APP.lock:
                self._json(200, APP.game.view())
            return
        if parsed.path == "/api/new":
            seed = parse_qs(parsed.query).get("seed", ["0"])[0]
            try:
                seed_n = int(seed)
            except ValueError:
                self._json(400, {"error": "种子要是整数"})
                return
            with APP.lock:
                APP.game = Game(seed_n, APP.updater)
                self._json(200, APP.game.view())
            return
        self._json(404, {"error": "没有这个地址"})

    def do_POST(self) -> None:
        if self.path.startswith("/tavern/"):
            return super().do_POST()
        if urlparse(self.path).path != "/api/step":
            self._json(404, {"error": "没有这个地址"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._json(400, {"error": "请求不是 JSON"})
            return
        with APP.lock:
            try:
                view = APP.game.step(body.get("id"), bool(body.get("auto")))
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
        self._json(200, view)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.desk = Desk(0)
    server.lock = threading.Lock()
    print(f"http://{HOST}:{PORT}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
