"""Seedream 图片生成客户端：读 ``.env`` 的 ``SEEDREAM_*``，出图后可直接落成 webp。

游戏实际用的规格（``ember_inn/art`` 现状）：
    ``hall.webp``   1536×1024（大厅横幅）
    ``face*.webp``   512×512（人物立绘）
``SLOTS`` 按这两个规格写死，``--slot`` 可直接重生成对应美术。

只依赖标准库 + Pillow（转 webp 用）。用法::

    python narrative/imagegen.py --list
    python narrative/imagegen.py --slot hall --outdir ember_inn/art_gen
    python narrative/imagegen.py --prompt "雨夜的酒馆大厅" --out out/hall.webp --size 1536x1024
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

if __package__ in (None, ""):  # 允许 python narrative/imagegen.py 直接跑
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from narrative.llm import ENV_PATH, load_env
else:
    from .llm import ENV_PATH, load_env

HALL_SIZE = "1536x1024"
FACE_SIZE = "512x512"

# 项目根的 .env 优先；llm.ENV_PATH 是历史遗留的 D:\AI_game\.env
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ENV = os.path.join(ROOT, ".env") if os.path.exists(os.path.join(ROOT, ".env")) else ENV_PATH

# 引擎里的立绘编号：face<3 是职员，3~5 是冒险者职业，6~11 是村民/蒙面客。
# 注意：(9+i)%12 与 (6+i)%12 在 9/10/11 上重叠，所以这三张立绘会被两类角色共用。
SLOTS: dict[str, dict] = {
    "hall": dict(size=HALL_SIZE, prompt=(
        "中世纪奇幻酒馆大厅内景，雨夜，石墙木梁，壁炉与吊灯暖光，橡木长桌与酒桶，"
        "窗外远山与瀑布，油画质感，深青绿与暖金色调，安静无人，无文字")),
    "face0": dict(size=FACE_SIZE, prompt="女性公会书记，深色卷发，眼镜，红色高领长裙，手持羽毛笔与卷宗，沉稳知性，半身肖像，深色油画背景，暖灯侧光，无文字"),
    "face1": dict(size=FACE_SIZE, prompt="矮壮的中年男性原料供应商，络腮胡，皮革围裙，肩上扛着麻袋，豪爽市侩，半身肖像，深色油画背景，暖灯侧光，无文字"),
    "face2": dict(size=FACE_SIZE, prompt="榉木与黄铜制成的酒馆执事自动人偶，木质面部，胸口有炉心符文，围裙上别着黄铜任务签，温和机械感，半身肖像，深色油画背景，暖光，无文字"),
    "face3": dict(size=FACE_SIZE, prompt="精灵或半精灵巡林客，戴兜帽，背负弓箭与罗盘，苔绿与褐色皮甲，警觉，半身肖像，深色油画背景，冷调林间光，无文字"),
    "face4": dict(size=FACE_SIZE, prompt="游骑士，旧甲与苔纹短披，琥珀色护腕，谦逊但挺拔，半身肖像，深色油画背景，暖灯侧光，无文字"),
    "face5": dict(size=FACE_SIZE, prompt="炼金师，围巾与药草挎包，手持雾光玻璃瓶，指节沾着药粉，半身肖像，深色油画背景，幽绿微光，无文字"),
    "face6": dict(size=FACE_SIZE, prompt="面包师，白围裙沾着面粉，袖口有面粉袋的蓝线，憨厚，半身肖像，深色油画背景，炉火暖光，无文字"),
    "face7": dict(size=FACE_SIZE, prompt="渡船人，旧斗笠与蓑衣，腰间挂着旧铜船票，沉默寡言，半身肖像，深色油画背景，河雾冷光，无文字"),
    "face8": dict(size=FACE_SIZE, prompt="绣娘，双股银线绕在指间，安静温柔，半身肖像，深色油画背景，灯下暖光，无文字"),
    "face9": dict(size=FACE_SIZE, prompt="磨坊主，袖口沾着麦麸，面色朴实，半身肖像，深色油画背景，暖灯侧光，无文字"),
    "face10": dict(size=FACE_SIZE, prompt="巡夜人，腰间别着铜哨，提着苇灯，风尘仆仆，半身肖像，深色油画背景，夜巷冷光，无文字"),
    "face11": dict(size=FACE_SIZE, prompt="赶车人，鞭梢系着红绳，风帽压得低，半身肖像，深色油画背景，黄昏暖光，无文字"),
}


class ImageError(RuntimeError):
    pass


# Seedream 的最小出图面积（像素）：512×512 会被拒，需先出大图再缩放
MIN_AREA = 921600


def _parse_size(size: str) -> tuple[int, int]:
    width, height = size.lower().replace("*", "x").split("x")
    return int(width), int(height)


def plan_sizes(size: str) -> tuple[str, str]:
    """返回 (实际请求尺寸, 最终落盘尺寸)。小图标走超采样，避免被 API 拒绝。"""
    width, height = _parse_size(size)
    if width * height >= MIN_AREA:
        return f"{width}x{height}", f"{width}x{height}"
    scale = (MIN_AREA / (width * height)) ** 0.5
    gen_w, gen_h = int(width * scale + 0.99), int(height * scale + 0.99)
    return f"{gen_w}x{gen_h}", f"{width}x{height}"


class Client:
    def __init__(self, env: dict | None = None, timeout: int = 300):
        self.env = env if env is not None else load_env()
        base = (self.env.get("SEEDREAM_BASE_URL") or "").strip()
        if not base:
            raise ImageError("没有读到 SEEDREAM_BASE_URL")
        # .env 里给的是完整端点；只给主机名时补上标准路径
        self.url = base if "images" in base else base.rstrip("/") + "/images/generations"
        self.key = (self.env.get("SEEDREAM_API_KEY") or "").strip()
        self.model = (self.env.get("SEEDREAM_MODEL") or "doubao-seedream-5-0-flash-260915").strip()
        self.timeout = timeout
        self.images = 0
        if not self.key:
            raise ImageError("没有读到 SEEDREAM_API_KEY")

    def generate(self, prompt: str, size: str = "1024x1024", model: str | None = None,
                 watermark: bool = False, seed: int | None = None,
                 response_format: str = "url", retries: int = 2) -> list[dict]:
        body = {"model": model or self.model, "prompt": prompt, "size": size,
                "response_format": response_format, "watermark": watermark}
        if seed is not None:
            body["seed"] = int(seed)
        raw = json.dumps(body).encode("utf-8")
        headers = {"content-type": "application/json", "authorization": "Bearer " + self.key}
        last = None
        for attempt in range(max(1, retries)):
            request = urllib.request.Request(self.url, data=raw, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
                items = data.get("data") or []
                if not items:
                    raise ImageError(f"响应里没有图片：{str(data)[:300]}")
                self.images += len(items)
                return items
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                last = ImageError(f"HTTP {exc.code}: {detail}")
                if exc.code in (429, 500, 502, 503):
                    time.sleep(2 + attempt * 3)
                    continue
                raise last from exc
            except ImageError:
                raise
            except Exception as exc:
                last = ImageError(f"{type(exc).__name__}: {exc}")
                time.sleep(2 + attempt * 3)
        raise last or ImageError("未知错误")

    def fetch(self, item: dict) -> bytes:
        """取图：url 走下载，b64_json 直接解码。"""
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        url = item.get("url")
        if not url:
            raise ImageError(f"既没有 url 也没有 b64_json：{item}")
        with urllib.request.urlopen(url, timeout=self.timeout) as response:
            return response.read()


def save_image(raw: bytes, out: str, quality: int = 88, target: str | None = None) -> str:
    """落盘：按扩展名决定格式，webp 用 Pillow 转，target 与当前尺寸不同时缩放。"""
    from PIL import Image

    image = Image.open(io.BytesIO(raw)).convert("RGB")
    if target:
        want = _parse_size(target)
        if image.size != want:
            image = image.resize(want, Image.LANCZOS)
    ext = os.path.splitext(out)[1].lower()
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    if ext == ".webp":
        image.save(out, "WEBP", quality=quality, method=6)
    elif ext in (".jpg", ".jpeg"):
        image.save(out, "JPEG", quality=quality)
    else:
        image.save(out)
    return f"{out} ({image.width}×{image.height}, {os.path.getsize(out)/1024:.0f} KB)"


def main(argv: list[str] | None = None) -> int:
    # Windows 控制台默认 cp936，中文提示词会变乱码
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Seedream 出图（读 .env 的 SEEDREAM_*）")
    parser.add_argument("--prompt", help="提示词")
    parser.add_argument("--out", help="输出文件（.webp/.png/.jpg）")
    parser.add_argument("--size", default="1024x1024", help="尺寸，如 1536x1024")
    parser.add_argument("--slot", help="按 SLOTS 里的美术槽位生成，如 hall / face0")
    parser.add_argument("--outdir", help="与 --slot 搭配：输出目录")
    parser.add_argument("--model", help="覆盖 SEEDREAM_MODEL")
    parser.add_argument("--seed", type=int, help="固定随机种子")
    parser.add_argument("--quality", type=int, default=88)
    parser.add_argument("--force", action="store_true", help="允许覆盖已存在的文件")
    parser.add_argument("--list", action="store_true", help="列出可用槽位")
    parser.add_argument("--env", default=DEFAULT_ENV, help="env 路径")
    args = parser.parse_args(argv)

    if args.list:
        for name, spec in SLOTS.items():
            print(f"{name:8} {spec['size']:12} {spec['prompt'][:44]}…")
        return 0

    prompt, size, out = args.prompt, args.size, args.out
    if args.slot:
        spec = SLOTS.get(args.slot)
        if not spec:
            parser.error(f"未知槽位 {args.slot}，可用：" + "、".join(SLOTS))
        prompt = prompt or spec["prompt"]
        size = spec["size"] if args.size == parser.get_default("size") else args.size
        out = out or os.path.join(args.outdir or "art_gen", args.slot + ".webp")
    if not prompt or not out:
        parser.error("需要 --prompt 与 --out（或 --slot 搭配 --outdir）")
    if os.path.exists(out) and not args.force:
        parser.error(f"{out} 已存在；确认要覆盖请加 --force")

    client = Client(load_env(args.env))
    gen_size, final_size = plan_sizes(size)
    note = f"（超采样 {gen_size} 后缩放到 {final_size}）" if gen_size != final_size else ""
    print(f"模型 {client.model} · 尺寸 {gen_size}{note} · 出图约需 10~20 秒…", flush=True)
    started = time.time()
    try:
        items = client.generate(prompt, size=gen_size, model=args.model, seed=args.seed)
        raw = client.fetch(items[0])
    except ImageError as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 1
    print(f"完成 {time.time() - started:.1f}s → {save_image(raw, out, args.quality, target=final_size)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
