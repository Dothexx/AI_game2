"""用标注员去重标导演已经标过的拍，量"换个任务框架，标签还稳不稳"。

导演是边写边改状态，标注员是事后读一段文字还原改动。两者的提示词、上下文、
输出约束都不一样，如果结果能对上，说明这套标注**不依赖某一个提示词**，
可以拿来扩量；如果对不上，就说明标签只在导演自己的问法下成立。
"""

import argparse
import json
import random

from narrative import annotate
from narrative.llm import Client, LlmError
from tools.annotate_fate import TERMS


def flat(changes: dict) -> dict:
    return {(who, field): value
            for who, fields in (changes or {}).items()
            for field, value in fields.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--model", default="claude-sonnet-5-5")
    args = parser.parse_args()

    rows = []
    for path in ("data/fate_turns.jsonl", "data/fate_turns2.jsonl"):
        rows += [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    rows = [row for row in rows if row.get("people")]
    random.Random(0).shuffle(rows)
    picked = rows[: args.count]

    client = Client(timeout=120)
    hit = total = exact = 0
    print(f"{len(picked)} 拍，模型 {args.model}\n")
    for index, row in enumerate(picked, 1):
        director = {}
        for who, fields in (row["people"] or {}).items():
            kept = {k: v for k, v in fields.items() if k != "affinityDelta"}
            if kept:
                director[who] = kept
        prompt = annotate.build_prompt(row["before"], row["text"], TERMS, "a")
        try:
            parsed = annotate.parse(client.complete(prompt, "", model=args.model,
                                                    max_tokens=700, retries=1))
            labeled = annotate.validate(parsed.get("changes") or {}, row["before"], TERMS)
        except (LlmError, ValueError) as error:
            print(f"{index:>2}. 失败：{error}")
            continue

        left, right = flat(director), flat(labeled)
        keys = set(left) | set(right)
        same = sum(1 for key in keys if left.get(key) == right.get(key))
        hit += same
        total += len(keys)
        exact += int(left == right)
        print(f"{index:>2}. 导演 {len(left)} 项 / 标注 {len(right)} 项  一致 "
              f"{same}/{len(keys)}  {'✔' if left == right else ''}")

    print(f"\n逐 (角色, 字段) 一致 {hit}/{total} = {hit / max(total, 1):.1%}")
    print(f"整拍完全一致 {exact}/{len(picked)} = {exact / max(len(picked), 1):.1%}")


if __name__ == "__main__":
    main()
