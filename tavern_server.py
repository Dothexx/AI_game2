"""雾渡镇单机前台。运行 py tavern_server.py 后访问终端显示的地址。"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from uuid import uuid4

from narrative.model import Router
from narrative.tavern import GEAR, GROUP, JOBS, REGIONS, SHIFTS, Tavern
from narrative.tavern_router import WEIGHTS, rank

PAGE = Path(__file__).with_name("tavern.html")


class Desk:
    def __init__(self, seed):
        self.net = Router.load(WEIGHTS)
        self.reset(seed)

    def reset(self, seed):
        self.game = Tavern(seed)
        self.session = uuid4().hex

    def view(self):
        g = self.game
        ranked = rank(self.net, g, g.actions())
        heroes = []
        for h in g.heroes:
            status = "在前台"
            if h.mission:
                m = h.mission
                status = f"{REGIONS[m.region]}出勤 · {m.due - g.tick} 班后返回"
            elif h.owed:
                status = f"等候酬金 {h.owed}"
            heroes.append(dict(name=h.name, role=h.role, level=h.level, stats=h.stats(),
                               gear=[GEAR[i] if equipped else "空" for i, equipped in enumerate(h.gear)],
                               status=status, earnings=h.earnings))
        return dict(session=self.session, tick=g.tick, day=g.day, shift=SHIFTS[g.tick % 3],
                    wall=g.wall, gold=g.gold, material=g.material, stock=g.stock,
                    regions=[dict(name=name, job=JOBS[i], danger=g.threat[i], difficulty=g.difficulty(i),
                                  priority=g.priority(i)) for i, name in enumerate(REGIONS)],
                    report=("今日急需" + JOBS[g.demand[g.day - 1]] + "，成功额外拨款 3 金。"
                            if g.read_day == g.day else "今日急函尚未拆阅。"),
                    heroes=heroes, log=g.log, result=g.result,
                    actions=[dict(id=a.id, group=GROUP[a.kind], text=g.describe(a)) for a in ranked])


class Handler(BaseHTTPRequestHandler):
    def tavern_path(self):
        return self.path.removeprefix("/tavern")

    def reply(self, code, data, mime="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.tavern_path() == "/":
            return self.reply(200, PAGE.read_bytes(), "text/html")
        if self.tavern_path() == "/api/state":
            with self.server.lock:
                return self.reply(200, self.server.desk.view())
        self.send_error(404)

    def do_POST(self):
        if self.tavern_path() not in ("/api/step", "/api/new"):
            return self.send_error(404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 2048:
                raise ValueError("无效的请求长度")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("无效的请求")
            desk = self.server.desk
            with self.server.lock:
                if data.get("session") != desk.session or data.get("tick") != desk.game.tick:
                    return self.reply(409, {"error": "前台状态已更新，请重新选择"})
                if self.tavern_path() == "/api/new":
                    desk.reset(uuid4().int)
                else:
                    if not isinstance(data.get("id"), str):
                        raise ValueError("请选择一项事务")
                    desk.game.step(data["id"])
                return self.reply(200, desk.view())
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.desk = Desk(args.seed)
        server.lock = Lock()
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
