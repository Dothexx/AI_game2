"""冬木手记的本地服务。"""
import hashlib
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from narrative import church_rank, fate_state
from narrative.llm import Client, LlmError

WEB = Path(__file__).resolve().parent / "fate_demo"
PASSED = Path(__file__).resolve().parent / "models" / "fate_updater_v8" / "PASS.json"
CHURCH_CANDIDATES = (
    Path(__file__).resolve().parent / "models" / "church_delta_v2",
    Path(__file__).resolve().parent / "models" / "church_delta_v1",
)
try:
    client = Client(timeout=60)
except LlmError:
    client = None

# 只有验收写过 PASS 的检查点才能加载。旧的 fate_updater 形状已经对不上，不再读。
UPDATER = None
if PASSED.exists():
    from narrative.updater import Updater

    UPDATER = Updater.load(str(PASSED.parent))

# 教会章网络只在 PASS 与 params.npz 的 sha256 一致时加载。对不上就不注册路由。
CHURCH = None
CHURCH_SHA = ""
CHURCH_NAME = ""
for _church_dir in CHURCH_CANDIDATES:
    _church_pass = _church_dir / "PASS"
    _church_weights = _church_dir / "params.npz"
    if not _church_pass.exists() or not _church_weights.exists():
        continue
    _recorded = _church_pass.read_text(encoding="utf-8").strip()
    _digest = hashlib.sha256(_church_weights.read_bytes()).hexdigest()
    if _recorded != _digest:
        continue
    from narrative.updater import Updater

    CHURCH = Updater.load(str(_church_dir))
    CHURCH_SHA = _digest
    CHURCH_NAME = _church_dir.name
    break


REPORT_HEAD = church_rank.load_head(CHURCH_SHA)


def network_diffs(initial: dict, beats: list) -> list:
    """按同样的状态链跑一遍网络，返回每拍它自己写的增量。"""
    if UPDATER is None:
        return [None] * len(beats)
    state = fate_state.from_demo(initial)
    clock = int(initial.get("tick") or 0)
    out = []
    for beat in beats:
        text = beat.get("text") or ""
        after, clock = UPDATER.apply(state, text, clock)
        out.append(fate_state.diff_people(state, after))
        state = after
    return out


PROMPT = """你是冬木视觉小说导演，依据 player、history、initial 中每个角色的位置和状态，独立规划 3 至 9 拍。
明确的移动指令要在本回合实际抵达，随行者一并更新位置；不要把移动写成留在原地讨论。
每拍先应用 people 再发言。只能让与士郎同地的人说话。不要复述固定台词，不替玩家作下一次决定。
最后一拍停在迫使玩家开口或行动的具体悬念，例如有人伸手索要关键物件，或者两人给出矛盾证词。
不要泛问接下来怎么做。适时推动 nextEvent，满足地点、在场条件才写 event 为其 id。
输出 JSON {"beats":[...]}。每拍必须有 kind（action、dialogue 或 decision），who（旁白或人物英文ID），
text（一两句中文）。只有最后一拍为 decision。可选 people 为角色ID到 {place:地点ID,status:短状态}
的映射，写出发生的变化。人物变化可写 motive(短期目标)、emotion(情绪)、affinityDelta(对士郎好感整数变化 -5 到 5)。只在有直接经历或新信息时修改，并在该拍 text 体现原因。未受影响者不更新。根据 initial.tick 和最近几拍发展，情绪目标可以保持。status、motive、emotion、health、energy 的值必须逐字取自输入 terms 的对应词表；保留未变化字段。text 是本拍事件简纲，后续由渲染器撰写正文。当前可用地点见 places。event 可省略。"""

PEOPLE = ("shirou", "saber", "rin", "lancer", "kotomine", "archer")
PLACES = ("warehouse", "church", "night_town", "cavern", "outside",
          "school_gate", "school_stairwell", "school_yard", "shirou_house", "shopping_street", "riverside", "forest", "rin_house", "school_office")
SPEAKERS = set(PEOPLE) | {"旁白", "尾声"}
FACTS = ("bell", "scar", "seal", "window")
# graph.events 里是情节标记，不是块 id。只有这些标记能进 delta。
EVENTS = {
    "fixed:summon": "士郎与 Saber 订立了契约",
    "chapel-bell": "教会的钟连响了两声",
    "chapel-answer": "第一声钟是迎客，第二声是警告，门后有一个刚失去从者的人",
    "basement-met": "士郎进了地下室，见到了失去从者的少年",
    "basement-voice": "门后的少年隔着门板答了话：不肯说名字，只说从者死了、需要有人带他离开",
    "guard-held": "士郎守住地下室门口，追兵在教堂外墙停步，门后的人开口问了外面几个人",
    "ending:guard": "士郎守住了教会门口",
    "ending:open": "士郎打开了教会的门",
}
# 事件的作者正文。渲染时随帧下发，正文里的事实以这一段为准，模型只转写不另编。
# 门的指代在这里统一：钟声与言峰说的都是地下室的门，结局守的开的都是那扇门。
EVENT_TEXT = {
    "fixed:summon": "自称 Saber 的持剑少女与士郎订立契约：她是被圣杯战争召来的从者——被圣杯使役的英灵战士，手背上的令咒就是契约的印记。从今夜起，她的剑为士郎而战。",
    "chapel-bell": "教会的钟连响两声。第二声落下时，神父合上了通往地下室的门。",
    "chapel-answer": "言峰绮礼——冬木教会的神父，圣杯战争的监督者——认下伤者：纸条是他托人递出去的，经学校那扇锁着的门、借一个孩子的手转交。伤者就在地下室门后，活着。第一声钟是迎客，第二声是警告：街上还有人在找他。言峰问士郎，开门之后护不护得住他。",
    "basement-met": "士郎走进地下室。脸色苍白的少年手腕上只剩一道淡红的令咒残痕，他的从者今夜战死了，追杀他的人还在街上。少年开口说了第一句话。他还没有把护符交出来，也没有决定跟谁走。",
    "basement-voice": "门后的少年隔着门板答话：名字现在不能说，追他的人认得名字。他只说从者死了，需要有人带他离开这条街。开不开门，由士郎定。",
    "guard-held": "士郎挡在地下室门前，言峰没有拦。追兵的脚步在教堂外墙停住。门后的人极轻地问了一句：外面几个人。守门还在继续，不是结局。",
    "ending:guard": "士郎守住地下室通往教堂的那道门，Saber 收剑立在他身侧。夜色里再没有别的脚步靠近，门后的人终于敢迈上第一级台阶。这一夜以等待告终，本章结束。",
    "ending:open": "士郎拉开地下室的门。门后是个脸色苍白的少年，手腕上只剩一道淡红的令咒残痕——他的从者今夜早些时候战死了，追杀他的人还在街上。他把一枚折断的令咒护符放进士郎空着的手心：那是从者留给他的最后一样东西，也是被人追杀的理由。Saber 无声地收剑，挡在门口。少年抬起头，问了士郎的名字。本章结束。",
}
# 未缔约时的结局正文：Saber 没有执剑的名分，只能以同行者的身份站在士郎身边。
ENDING_UNBOUND = {
    "ending:guard": "士郎守住地下室通往教堂的那道门。Saber 没有契约的名分，不能为他拔剑，只以同行者的身份立在他身侧，握紧了空着的剑鞘。夜色里再没有别的脚步靠近，门后的人终于敢迈上第一级台阶。这一夜以等待告终，本章结束。",
    "ending:open": "士郎拉开地下室的门。门后是个脸色苍白的少年，手腕上只剩一道淡红的令咒残痕——他的从者今夜早些时候战死了，追杀他的人还在街上。他把一枚折断的令咒护符放进士郎空着的手心：那是从者留给他的最后一样东西，也是被人追杀的理由。Saber 没有契约的名分，只沉默地站到士郎身旁，手按在没有出鞘的剑上。少年抬起头，问了士郎的名字。本章结束。",
}
# 人物口吻表：只决定措辞与语气，不含身份经历等剧情事实。按 who 查，正文不下发客户端。
# 剧情事实只能来自 delta 的 set / add，口吻表不参与状态更新。
VOICES = {
    "saber": "语气庄重克制，短句。称玩家为「士郎」，但不要每句都以称呼开头。先正面回应，再补一句自己的立场。不用玩笑和现代口语，不逐字复述状态词。「不会替你猜」「我无法保证」这类谨慎措辞整局最多出现两次，之后换成具体的判断或行动。",
    "rin": "明快利落，先说判断再给理由。称「士郎」，偶尔用反问表达不满，但不刻薄。不要以「结论：」开头，不要每句都用「不是吗，士郎？」收尾——同样的句式整局最多出现一次。「不能保证」「我不会替……编」这类谨慎措辞整局最多两次。有不同意见时给出自己的具体方案，必要时直接说自己要去做什么，不只是否定玩家的方案。用词是高中生魔术师的口语：说「时限」「六点前」「赶不上晚祷」，不用「死线」「deadline」「KPI」这类策划或职场词。同一件事（如学校魔力读数）整局最多主动提两次，之后只在玩家问起或读数真的变化时再说，不反复播报。",
    "archer": "寡言，讥诮藏在平静里。多数时候沉默观察，但开口必有所指：说出他看到、听到的具体东西。称「士郎」或不称呼。不空转镜头，不复读同一个动作。「我不会替你编」「我不会替你说」这类拒绝式措辞整局最多一次，之后直接说观察到的内容和判断。",
    "lancer": "随性带一点挑衅，语速快。称玩家「小子」。爱用半句玩笑收尾，但不轻浮。",
    "kotomine": "缓慢、礼貌而疏离。称「你」，正式场合称「卫宫士郎」。他有自己的目的：把伤者护在门后、不让战火烧到街上——他的说法应围绕这个目的变化，被问住时可以让步或划界。「是A还是B」式的反问整局最多出现一次，之后换成陈述、条件或直接的要求，不得每句都用同一种反问句式刺人。",
    "school_duty_teacher": "尽职谨慎，先核实情况再表态，说话直接。称玩家「同学」。",
    "shopping_photographer": "热心健谈，语气轻松家常。称玩家「同学」。",
    "旁白": "只写可见的动作与环境，不评价人物，不代人物表态。统一用「你」称呼士郎。",
    "尾声": "收束的叙述语气，平静，不引入新悬念。统一用「你」称呼士郎。",
}
# 人物 id 的译名。主线五人沿用 names，场景人物沿用 encounterRoles 的中文名。
DISPLAY_NAMES = {
    "shirou": "士郎", "saber": "Saber", "rin": "远坂凛",
    "lancer": "Lancer", "kotomine": "言峰绮礼", "archer": "Archer",
    "school_duty_teacher": "值班老师", "shopping_photographer": "商店街路人",
    "旁白": "旁白", "尾声": "尾声",
}
VOICE_NOTE = "口吻只决定措辞与语气，不是这一拍发生的事，不得据此引入 delta 之外的身份、经历、去向或关系。"


# 截断补救：输出在中途断掉时，丢掉不完整的尾元素，闭合括号再解析。
# 只救回已完整写出的部分，不凭空补内容；救不回就报错走本地回应。
def salvage_json(raw: str) -> dict:
    """从第一个 { 起扫描字符串与括号栈，截到最后一个完整元素后闭合。"""
    start = raw.find("{")
    if start < 0:
        raise ValueError("回复里没有 JSON")
    stack, in_str, escape, cuts = [], False, False, []
    for i in range(start, len(raw)):
        ch = raw[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if not stack:
                raise ValueError("括号不配对")
            stack.pop()
            if stack and stack[-1] == "[":
                cuts.append((i, len(stack)))
        elif ch == "," and stack and stack[-1] == "[":
            cuts.append((i - 1, len(stack)))
    for pos, depth in reversed(cuts):
        try:
            return json.loads(raw[start:pos + 1] + "]" * (depth - 1) + "}")
        except json.JSONDecodeError:
            continue
    raise ValueError("截断的回复里没有完整元素")


def extract_json(raw: str) -> dict:
    """从模型回复里取出 JSON。截断或裹了围栏时先救回完整前缀，取不到才报错。"""
    start = raw.find("{")
    if start < 0:
        raise ValueError("回复里没有 JSON")
    end = raw.rfind("}")
    if end > start:
        try:
            return json.loads(raw[start:end + 1])
        except json.JSONDecodeError:
            pass
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw[start:])
        return obj
    except json.JSONDecodeError:
        return salvage_json(raw)


def voices_for(whos) -> str:
    """按说话人拼口吻段。没有条目的 id 不写行，shirou 不设条目：模型不替他说话。"""
    seen, lines = set(), []
    for who in whos:
        if who in seen or who not in VOICES:
            continue
        seen.add(who)
        lines.append(f"- {DISPLAY_NAMES.get(who, who)}：{VOICES[who]}")
    if not lines:
        return ""
    return "\n人物口吻。" + VOICE_NOTE + "\n" + "\n".join(lines) + "\n"


# 与 vn.js pendingChoice 的返回值一一对应。中文只在这里填，请求里不收句子。
# 措辞与 chapter.js 的意图正则对齐，玩家照着输入应能命中对应手写块。
CHOICES = {
    "door": "打开地下室的门，还是守住门口",
    "contract": "答应契约，还是先问来历",
    "bell": "向神父询问第二声钟的含义，还是先不问",
    "keep": "留下等 Saber 赴约，还是独自去问神父",
    "reunite": "留在原地调查，还是动身去教会与 Saber 会合",
    "depart": "自己去教会、派 Saber 先去，还是留在原地",
}

RENDER_PROMPT = """你为冬木手记写对白。剧情状态已经由游戏提交，你不能改变它。

用户消息是 frames 数组的 JSON。每一项是一拍：
- who：说话的人。旁白和尾声写叙述，其他人只写他本人的台词。
- delta：这一拍已经提交的状态差。
  - set：字段从 from 变为 to。place 条目带 who，是这个人的地点。promise 是约定，contract 是契约是否成立，ended 为 true 表示本章结束。clues 是所见条数，只表示条数变了，不要念出数字，也不要另编一条所见。
  - add：新增的见闻或情节。k 为 knowledge 时，who 得知了 v。k 为 event 时，正文以该帧 text 字段为准，那是作者写定的这一段事实，只转写不增删。同一拍里意思相同的字段写成一句。
  - affinity：who 对士郎的好感变化。by 为正是变近，为负是变远。
  - choice：只出现在最后一拍，是交给玩家的选择，已经写成中文。没有选择时为 null。

代码词表只供翻译，不是这一拍发生的事：
地点 warehouse 卫宫宅仓库，church 冬木教会，night_town 冬木街头，cavern 地下空洞，outside 城外，school_gate 学校门口，school_stairwell 学校西楼梯器材室门外，school_yard 学校操场，shirou_house 卫宫宅，shopping_street 商店街，riverside 河岸，forest 森林，rin_house 远坂宅，school_office 教师办公室。
人物 shirou 士郎，saber Saber，rin 远坂凛，lancer Lancer，kotomine 言峰绮礼，archer Archer。
见闻 bell 第二声钟响时神父合上了地下室的门，scar 仓库门闩上有一道新划痕，seal 手背上的令咒仍有感应，window 仓库后窗被三排新钉子钉死。
约定的 status：open 尚未履行，kept 已经履行。

写法：
1. 每一拍一到两句中文，事件正文长的拍可以三句。who 是旁白或尾声时写叙述；who 是人物时只写台词，不写动作、人名前缀或引号。
2. 只表达这一拍 delta 里的内容。set、add、affinity 都为空且 choice 为 null 时，写一句衔接：承接上一拍的动作或话语，不引入时间、天气、声响等新环境事实，不写「安静」「没有动静」这类空句。
3. 不得提到 delta 之外的地点、去向、约定、契约、见闻或关系。delta 没写的事，不得让任何人移动、答应、缔约、得知或改变态度。
4. choice 不为 null 的那一拍，把这个选择摆给玩家，并以问句结束。选项里的人名地名照写，不用「她」「那扇门」这类指代。不替玩家决定，不暗示哪一边对，不说选择之后会发生什么。
5. ended 变成 true 时，按该帧 text 的作者正文写这一章怎样结束，写明本章结束。正文没写的事不得添加。
6. 不输出任何状态字段。

只输出 JSON：{"lines": [...]}。lines 的条数等于 frames 的条数，lines[i] 是 frames[i] 的正文。"""


def _promise_ok(value) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict) or set(value) != {"from", "to", "place", "status"}:
        return False
    return (value["from"] in PEOPLE and value["to"] in PEOPLE
            and value["place"] in PLACES and value["status"] in ("open", "kept"))


def _set_ok(item) -> bool:
    if not isinstance(item, dict):
        return False
    kind = item.get("k")
    if kind == "place":
        return (set(item) == {"k", "who", "from", "to"} and item["who"] in PEOPLE
                and item["from"] in PLACES and item["to"] in PLACES and item["from"] != item["to"])
    if kind == "promise":
        return (set(item) == {"k", "from", "to"} and _promise_ok(item["from"])
                and _promise_ok(item["to"]) and item["from"] != item["to"])
    if kind in ("contract", "ended"):
        return (set(item) == {"k", "from", "to"} and type(item["from"]) is bool
                and type(item["to"]) is bool and item["from"] is not item["to"])
    if kind == "clues":
        return (set(item) == {"k", "from", "to"} and type(item["from"]) is int
                and type(item["to"]) is int and item["from"] >= 0 and item["to"] >= 0
                and item["from"] != item["to"])
    return False


def check_render_frames(frames):
    """帧上只允许 who 和 delta。出现手写句或状态快照就拒。"""
    if not isinstance(frames, list) or not 3 <= len(frames) <= 9:
        return None
    last = len(frames) - 1
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict) or set(frame) - {"who", "delta", "authored"}:
            return None
        if frame["who"] not in SPEAKERS:
            return None
        # authored 是章节块作者写定的台词，照写不重写；限长防注入。
        if "authored" in frame and (not isinstance(frame["authored"], str)
                                    or not 0 < len(frame["authored"].strip()) <= 500):
            return None
        delta = frame["delta"]
        if not isinstance(delta, dict) or set(delta) != {"set", "add", "affinity", "choice"}:
            return None
        rows, adds, affinity = delta["set"], delta["add"], delta["affinity"]
        if not all(isinstance(seq, list) and len(seq) <= 8 for seq in (rows, adds, affinity)):
            return None
        if any(not _set_ok(item) for item in rows):
            return None
        for item in adds:
            if not isinstance(item, dict):
                return None
            if item.get("k") == "knowledge":
                if (set(item) != {"k", "who", "v"} or item["who"] not in PEOPLE
                        or item["v"] not in FACTS):
                    return None
            elif item.get("k") == "event":
                if set(item) != {"k", "v"} or item["v"] not in EVENTS:
                    return None
            else:
                return None
        for item in affinity:
            if (not isinstance(item, dict) or set(item) != {"who", "by"}
                    or item["who"] not in PEOPLE or type(item["by"]) is not int
                    or item["by"] == 0 or abs(item["by"]) > 100):
                return None
        choice = delta["choice"]
        empty = not rows and not adds and not affinity
        if choice is not None and (index != last or not empty or choice not in CHOICES):
            return None
    return frames


def gloss_frames(frames, contract=False) -> list:
    """选择码换成中文，事件码附作者正文。地点和见闻仍用代码，由提示词里的词表翻译。"""
    shown = []
    for frame in frames:
        delta = frame["delta"]
        entry = {"who": frame["who"], "delta": {
            "set": delta["set"], "add": delta["add"], "affinity": delta["affinity"],
            "choice": CHOICES.get(delta["choice"]),
        }}
        texts = []
        for item in delta["add"]:
            if item.get("k") != "event" or item["v"] not in EVENT_TEXT:
                continue
            # 结局按契约是否成立选正文：没缔约就不能写成从者执剑护主。
            table = EVENT_TEXT if contract else {**EVENT_TEXT, **ENDING_UNBOUND}
            texts.append(table[item["v"]])
        if texts:
            entry["text"] = "\n".join(texts)
        shown.append(entry)
    return shown


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def answer(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/capabilities":
            self.answer(200, {"ai": client is not None, "defaultModel": client.model if client else ""})
        elif self.path == "/church/status":
            if CHURCH is None:
                return self.send_error(404)
            self.answer(200, {"enabled": True, "model": CHURCH_NAME,
                              "weights_sha256": CHURCH_SHA, "report_ranking": REPORT_HEAD is not None})
        else:
            super().do_GET()

    def church_apply(self, *, rank=False):
        if CHURCH is None or (rank and REPORT_HEAD is None):
            return self.send_error(404)
        if (self.headers.get("Origin") != "http://127.0.0.1:8767"
                or self.headers.get("Host") != "127.0.0.1:8767"):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 90000:
                return self.answer(413, {})
            payload = json.loads(self.rfile.read(length))
            text = payload.get("text") if isinstance(payload, dict) else None
            before = payload.get("before") if isinstance(payload, dict) else None
            if not isinstance(text, str) or not text.strip() or not isinstance(before, dict):
                return self.answer(400, {})
            before = dict(before)
            before.pop("choice", None)
            tick = before["tick"]
            if isinstance(tick, bool) or not isinstance(tick, int) or tick < 0:
                return self.answer(400, {})
            if rank:
                candidates = payload.get("candidates")
                if (len(text) > 500 or not isinstance(candidates, list)
                        or not 2 <= len(candidates) <= len(church_rank.REPORTS)
                        or any(name not in church_rank.REPORTS for name in candidates)
                        or len(set(candidates)) != len(candidates)):
                    return self.answer(400, {})
                scores = church_rank.scores(CHURCH, REPORT_HEAD, before, text, candidates)
                return self.answer(200, {"scores": scores})
            facts = fate_state.from_demo(before)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return self.answer(400, {})
        try:
            after, _ = CHURCH.apply(facts, text, tick)
            state = fate_state.to_demo(after, before)
        except Exception:
            return self.answer(500, {})
        state.pop("choice", None)
        self.answer(200, {"after": state, "model": CHURCH_NAME,
                          "weights_sha256": CHURCH_SHA})

    def do_POST(self):
        if self.path in ("/church/apply", "/church/rank"):
            return self.church_apply(rank=self.path == "/church/rank")
        if self.path not in ("/script","/render","/dialogue","/interlude"):
            return self.send_error(404)
        if self.headers.get("Origin") != "http://127.0.0.1:8767" or self.headers.get("Host") != "127.0.0.1:8767":
            return self.send_error(403)
        if client is None:
            return self.answer(503, {})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 90000:
                return self.answer(413, {})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or not isinstance(payload.get("player"), str) or not 0 < len(payload["player"].strip()) <= 500:
                return self.answer(400, {})
            if not isinstance(payload.get("initial"), dict):
                return self.answer(400, {})
        except ValueError:
            return self.answer(400, {})
        try:
            model = payload.pop("model", "")
            if not isinstance(model, str) or len(model) > 160 or any(ord(c) < 32 for c in model):
                return self.answer(400, {})
            if self.path == "/interlude":
                prompt = """你是冬木视觉小说导演。玩家输入不能由当前章节直接推进。判断意图并生成一个短场景。
sceneLead 给出西楼梯求援的现状。threads 列出尚未完结的线索：它们必须留在场景里，在场人物记得并可以主动提起，直到被解决或明确出事；不得当它们不存在。「空间事实」「已确认的证词」是铁的事实，任何人的说法不得与之矛盾；玩家说错位置时角色要自然纠正，不顺着错写。不知道就说不知道，不许编造目击细节。同一线索连问两次没有新信息时，让某人或某事把玩家推向下一步（催促出发、时间逼近、新的动静），不许原地重复。threads 里的「局势事实」规定了悬念的推进节奏：逼近的威胁必须在指定拍数内露面或收束，不得连续几回合写同一种「又响了一下」「再数几息」；玩家小心移动时要让他真的挪出去并写出后果，不得每回合都拦下。「时间事实」给了当前时刻和晚祷余量，玩家问时间要按此回答。当玩家用不同措辞采取等价行动，从 schoolActions 中选 locate（定位求助者）、report（把位置转给校方）、delegate（托付剑士）、rescue（到器材室门外敲门让孩子认出你或开门接人）、check（询问进展）、lead（追问获救学生手中的纸条）、stay（明确选择留下陪孩子等家人）、callPolice（报警安置孩子）、policeInfo（把孩子的姓名年级等信息报给接线员）、handover（警察已到，把孩子交给警察完成交接）、entrust（老师在场，玩家让孩子跟老师走或交给老师照看）、survey（玩家同意上楼测魔力读数的方案）、askDoor（孩子已托付、老师还在身边，玩家问器材室那扇门的来历），只返回 mode=director 和 schoolAction。玩家另有打算就回应其本意。导演让在场人物依自己的动机采取一个具体行动，留下可供玩家接续的后果。
若玩家在提问、聊天、讨论假设，mode 为 chat，写 3 至 6 拍原地交流；第一或第二拍回应问题，不改状态。
若玩家尝试新行动，mode 为 director，写 3 至 9 拍有具体后果的支线。结合 history 延续先前支线。history 里的台词只是说过的话：除非玩家本次输入明确指示，不得据某人说过想去某地就移动他或改变其状态。人物不得说出游戏规则的措辞（“你只能再问一件事”“本回合”“选项”）：要限制玩家，用角色自己的理由和立场。同一场景连续几回合没有新信息时，让局势自己变化（有人做了什么、外面有了动静、时限逼近），不得每回合都以“都在等你开口”收尾。
依据 initial 的地点、在场和每人见闻。尊重 mustStay；只有玩家指示或直接后果才能改变人物位置或状态。
不得替玩家作下一次选择，不触发章节契约、钟声、结局等固定事件；商店中若玩家想买 goods 内的商品，可额外返回 offer 为商品 key，交给柜台报价。不得叙述未经提交的成交、扣款或物品归属。
文本里不得写任何人的空间移动（跑出、离开、抵达、上路、走到某处）：位置只能由 people.place 提交，引擎会校验。玩家明确要移动而引擎未受理时，写人物为什么此刻拦下或拖延，不写已经在路上。
当玩家想找人、请路人掌镜、准备拍摄、向拍照的人道谢、向老师报告学校危险或查询该警告，可只返回 mode=director 和 personAction（findTeacher/findPasserby/request/take/thank/warn/recall）。由引擎检查地点、人物和记忆，不能自定新角色。
当玩家尝试搜寻、拾取、丢弃、赠送或偷取时，提出 itemAction，action 取 search/pickup/drop/give/steal，item 仅使用 visibleItems 的实例 id，赠送的 target 为在场人物 ID。找不到该物品时可提出 search，不得自定位置、金额、所有者或成功结果。玩家讲述往事或假设时只聊天。
memories 是 addressee 亲历的事件。speech 只代表 speaker 当时说过原文；回答回忆时注明来源，其他人不能使用该角色的私有记忆。inventory 是士郎当前持有的物品。
提交物品动作只返回 mode=director 和 itemAction，实际结果由引擎生成。其他情况只返回 JSON，含 mode 和 beats 数组。每拍有 kind(action/dialogue/decision)、who(旁白或在场 NPC 英文 ID)、text(一两句中文)。
仅 director 可以附 people，格式为角色 ID 到变化字段的对象，place 使用 places 的键，心理身体字段取 terms 所列值。
恰好最后一拍为 decision，交还控制。不要替士郎说话。"""
                # 传输失败重试一次；JSON 解析或结构校验失败不重试，直接走本地回应。
                try:
                    raw = client.complete(
                        prompt + voices_for([*payload["initial"].get("present", []), "旁白"]),
                        json.dumps(payload, ensure_ascii=False),
                        model=model.strip() or None, max_tokens=3600, retries=2, timeout=40)
                except LlmError:
                    raw = client.complete(
                        prompt + voices_for([*payload["initial"].get("present", []), "旁白"]),
                        json.dumps(payload, ensure_ascii=False),
                        model=model.strip() or None, max_tokens=3600, retries=1, timeout=40)
                result = extract_json(raw)
                mode = result["mode"]
                if "schoolAction" in result:
                    action = result["schoolAction"]
                    if mode != "director" or action not in ("locate","report","delegate","rescue","check","lead","stay","callPolice","policeInfo","handover","fetchChild","entrust","survey","askDoor"):
                        raise ValueError()
                    return self.answer(200, {"mode": mode, "schoolAction": action})
                if "personAction" in result:
                    action = result["personAction"]
                    if (mode != "director" or result.get("itemAction") or result.get("offer")
                            or action not in ("findTeacher","findPasserby","request","take","thank","warn","recall")):
                        raise ValueError()
                    return self.answer(200, {"mode": mode, "personAction": action})
                if "itemAction" in result:
                    intent = result["itemAction"]
                    if (mode != "director" or result.get("offer") or not isinstance(intent, dict)
                            or intent.get("action") not in ("search", "pickup", "drop", "give", "steal")):
                        raise ValueError()
                    return self.answer(200, {"mode": mode, "itemAction": intent})
                beats = result["beats"]
                if (mode not in ("chat", "director") or not isinstance(beats, list)
                        or not 3 <= len(beats) <= (6 if mode == "chat" else 9)):
                    raise ValueError()
                return self.answer(200, {"mode": mode, "beats": beats, "offer": result.get("offer"), "itemAction": result.get("itemAction")})
            if self.path == "/dialogue":
                view = payload["initial"]
                prompt = """你是视觉小说的表演导演。只依据给定的在场人物、说话人的状态、已知事实和最近交谈，为这次输入安排3到6拍表现。
第一或第二拍必须具体回应玩家真正问的问题。由你选择停顿、神情、姿态和措辞。若不知道就说明；仅有旁白时不借他人之口作答。
view.sceneLead 是当前未完结的情景（如电话还通着的孩子）：说话人记得它，可以主动提起或推进，不得当它不存在。threads 里「空间事实」「已确认的证词」是铁的事实，任何人的说法不得与之矛盾；玩家说错位置时，角色要自然纠正（“孩子还在学校那边，不在这里”），不顺着错写。不知道就说不知道，不许编造目击细节。玩家一句话里有多件事时，回应最主要的，并用一句话交代其余的为什么此刻做不到。
说话人可以有自己的判断和提议，与玩家意见不同也可以；但决定权留给玩家，不替士郎行动。至少给出一个具体的行动提议（“我建议先……”），不只是否定和谨慎。人物不得说出游戏规则的措辞（“你只能再问一件事”“本回合”“选项”）：要限制提问，用角色自己的理由（“他伤得重，说话耗力气，拣要紧的问”）。从者对魔力、使魔、结界有专业感知：被问到门外的东西、异常气息时，应给出她感官能及的判断（“有魔力残留，是使魔一类”或“没有魔力气息，是活物”），而不是只说不知道。同一句谨慎措辞整局不得重复超过两次。不知道的事直说不知道即可，不要每次都用「我不会替你编」「不能保证有」这类拒绝式说法收尾——那听起来像所有人共用一个口头禅。threads 里给了常识事实（如本校楼梯布局）或时间事实（当前时刻、晚祷余量）时，按事实直接回答，不得推说没探过、不知道。
不代替士郎发言或行动，不移动地点、不形成契约、不改变关系、不发明线索。不能泄露未提供的秘密。
以值得回应的一句话或一个小动作交回控制，避免重复询问契约。只返回 {"beats":[{"role":"speech或gesture","text":"中文"}]}。
speech 是当前说话人直接台词，gesture 是原地可见动作。"""
                # view.present 是显示名，口吻表按 id 取：反查一次，保证每个在场者都有口吻行。
                name_to_id = {v: k for k, v in DISPLAY_NAMES.items()}
                speaker_ids = [name_to_id.get(n, n) for n in view.get("present", [])]
                # 传输失败重试一次；解析或校验失败不重试，交给本地回应。
                try:
                    raw = client.complete(prompt + voices_for([view.get("who"), *speaker_ids, "旁白"]),
                                          json.dumps({"player":payload["player"],"view":view},ensure_ascii=False),
                                          model=model.strip() or None,max_tokens=1400,retries=2,timeout=28)
                except LlmError:
                    raw = client.complete(prompt + voices_for([view.get("who"), *speaker_ids, "旁白"]),
                                          json.dumps({"player":payload["player"],"view":view},ensure_ascii=False),
                                          model=model.strip() or None,max_tokens=1400,retries=1,timeout=28)
                beats=extract_json(raw)["beats"]
                if (not isinstance(beats,list) or not 3<=len(beats)<=6 or
                        any(not isinstance(b,dict) or b.get("role") not in ("gesture","speech") or
                            not isinstance(b.get("text"),str) or not 0<len(b["text"].strip())<=350 or
                            (b["role"]=="speech" and not view.get("who")) for b in beats) or
                        (view.get("who") and not any(b["role"]=="speech" for b in beats[:2]))):
                    raise ValueError()
                return self.answer(200,{"beats":[{"role":b["role"],"text":b["text"]} for b in beats]})
            if self.path == "/render":
                frames = check_render_frames(payload.get("frames"))
                if frames is None:
                    return self.answer(400, {})
                # 契约状态随帧下发：结局正文按是否缔约选择，没签就不写执剑护主。
                contract = bool(payload.get("contract")) or any(
                    s.get("k") == "contract" and s.get("to") for f in frames for s in f["delta"]["set"])
                raw = client.complete(
                    RENDER_PROMPT + voices_for(f["who"] for f in frames),
                    json.dumps(gloss_frames(frames, contract), ensure_ascii=False),
                    model=model.strip() or None, max_tokens=2600, retries=2, timeout=28)
                lines = extract_json(raw)["lines"]
                if not isinstance(lines,list) or len(lines)!=len(frames) or any(not isinstance(t,str) or not 0<len(t.strip())<=500 for t in lines):
                    raise ValueError()
                # choice 拍不采用模型措辞：直接用服务端问句原文，保证与意图解析对得上。
                for i, frame in enumerate(frames):
                    code = frame["delta"]["choice"]
                    if code:
                        lines[i] = CHOICES[code] + "？"
                    # 章节块作者写定的台词照写：言峰的对质不能被旧事件文覆盖。
                    elif frame.get("authored"):
                        lines[i] = frame["authored"]
                # 导演回合的末拍是已提交的悬念句，照写，不换成章节选项。
                closing = payload.get("closing")
                if isinstance(closing, str) and 0 < len(closing.strip()) <= 500:
                    lines[-1] = closing
                return self.answer(200,{"lines":lines})
            raw = client.complete(PROMPT, json.dumps(payload, ensure_ascii=False), model=model.strip() or None, max_tokens=2400, retries=2)
            result = extract_json(raw)
            beats = result["beats"]
            if not isinstance(beats, list) or not 3 <= len(beats) <= 9:
                raise ValueError()
            self.answer(200, {"beats": beats,
                              "net": network_diffs(payload.get("initial") or {}, beats)})
        except (KeyError, TypeError, ValueError, LlmError) as exc:
            # 失败原因写进服务日志：本地回应频出时能定位是超时、限流还是校验不过。
            print(f"{self.path} failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            self.answer(502, {})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8767), Handler).serve_forever()
