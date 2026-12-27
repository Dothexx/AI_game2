"""把采到的拍按"事后读文字"的定义重标一遍。

为什么要重标：训练集原来是导演的口径（边写边改，会补上文字里没写的隐含变化），
而推理时网络只有文字。两种口径只有 30.5% 的一致率，拿前者训练等于让它猜意图。

这里用标注员的定义覆盖 ``people`` 字段，输出格式与 ``fate_turns*.jsonl`` 相同，
可以直接喂给 ``tools/train_fate_updater.py``。

    python tools/relabel_turns.py --workers 4
"""

import argparse
import json
import queue
import threading

from narrative import annotate
from narrative.llm import Client, LlmError
from tools.annotate_fate import TERMS


from narrative.fate_beat import apply_changes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+",
                        default=["data/fate_turns.jsonl", "data/fate_turns2.jsonl"])
    parser.add_argument("--out", default="data/fate_relabeled.jsonl")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    rows = []
    for path in args.inputs:
        rows += [dict(json.loads(line), source=path) for line in open(path, encoding="utf-8") if line.strip()]
    # 同一段文本在同一状态下只需要标一次
    seen, unique = set(), []
    for row in rows:
        key = (row["source"], row.get("chain", 0), row["turn"], json.dumps(row["before"], ensure_ascii=False, sort_keys=True), row["text"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    if args.limit:
        unique = unique[: args.limit]
    print(f"{len(rows)} 拍去重后 {len(unique)} 条，{args.workers} 线程，模型 {args.model}")

    work: queue.Queue = queue.Queue()
    for index, row in enumerate(unique):
        work.put((index, row))
    results: dict = {}
    lock = threading.Lock()
    errors: list = []

    def worker():
        client = Client(timeout=120)
        while True:
            try:
                index, row = work.get_nowait()
            except queue.Empty:
                return
            prompt = annotate.build_prompt(row["before"], row["text"], TERMS, "a")
            try:
                parsed = annotate.parse(client.complete(prompt, "", model=args.model,
                                                        max_tokens=700, retries=1))
                changes = annotate.validate(parsed.get("changes") or {},
                                            row["before"], TERMS)
            except (LlmError, ValueError, KeyError) as error:
                with lock:
                    errors.append((index, str(error)))
                continue
            with lock:
                results[index] = changes

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(args.workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    out = []
    for index, row in enumerate(unique):
        if index not in results:
            continue
        changes = results[index]
        out.append({"chain": row.get("chain", 0), "source": row["source"], "turn": row.get("turn", 0), "who": row.get("who"),
                    "kind": row.get("kind"), "text": row["text"],
                    "people": changes, "before": row["before"],
                    "after": apply_changes(row["before"], changes)})

    with open(args.out, "w", encoding="utf-8") as handle:
        for record in out:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    changed = sum(1 for record in out if record["people"])
    fields = sum(len(v) for record in out for v in record["people"].values())
    print(f"成功 {len(out)}/{len(unique)}（失败 {len(errors)}）")
    print(f"带变化的 {changed} 拍，字段总数 {fields}")
    print(f"→ {args.out}")


if __name__ == "__main__":
    main()
