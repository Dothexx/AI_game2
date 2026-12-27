"""短请求：只确认 Opus 接口能回一句话，不把密钥写进输出。"""

import json
import os
import sys

from narrative.llm import Client, load_env

def main():
    print("start", flush=True)
    client = Client(env=load_env(os.path.join(r"D:\AI_game2", ".env")), timeout=40)
    text = client.complete(
        "只回答一个词。",
        "回复 pong",
        model="claude-opus-5-5",
        max_tokens=16,
        retries=1,
    )
    print("ok", text.strip().replace(client.key, "***"), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"fail {type(exc).__name__}: {exc}", flush=True)
        sys.exit(1)
