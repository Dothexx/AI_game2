"""Resolve an implicit arrival only when recent narrative established one journey."""
import re

INTENTION=re.compile(r"准备|打算|目的地|约定|赴约|前往|动身|出发|亲自|任务|差事|要去")
ARRIVAL=re.compile(r"抵达|到达|已到|终于到了|她到了|他到了|到站|赶到了|到地方了|推开.{0,10}(?:门|扉)|踏进|迈进|跨进|站在.{0,12}门(?:口|前)")
BLOCKED=re.compile(r"没(?:有)?(?:动身|出发|到|去)|不去|未到|取消|折返|留在原地|还在路上|如果|假如|打算|要不要|能否|是否|[?？]")
CANCEL=re.compile(r"取消|作罢|不去了|放弃行程|折返")


def resolve(history,text,people,places):
    def mentioned(line,table):
        line=line.lower()
        return {key for key,words in table.items() if any(w.lower() in line for w in words)}
    if not ARRIVAL.search(text) or BLOCKED.search(text):
        return None
    pending={}
    for line in history[-3:]:
        actors=mentioned(line,people)
        if CANCEL.search(line):
            if not actors:
                pending.clear()
            for actor in actors:
                pending.pop(actor,None)
        elif INTENTION.search(line):
            targets=mentioned(line,places)
            if len(actors)==1 and len(targets)==1:
                pending[next(iter(actors))]=next(iter(targets))
            else:
                pending.clear()
        elif ARRIVAL.search(line) and not BLOCKED.search(line):
            if not actors:
                pending.clear()
            for actor in actors:
                pending.pop(actor,None)
    actors=mentioned(text,people)
    targets=mentioned(text,places)
    options=[(a,d) for a,d in pending.items() if (not actors or a in actors)
             and (not targets or d in targets)]
    return options[0] if len(options)==1 else None
