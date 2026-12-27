"""Apply one annotated Fate beat, then derive the viewpoint and presence."""
from copy import deepcopy


def apply_changes(state, changes):
    after = deepcopy(state)
    people = after["people"]
    for who, fields in changes.items():
        if who not in people:
            continue
        for field, value in fields.items():
            if field == "affinityDelta":
                people[who]["affinity"] = max(-100, min(100, people[who].get("affinity", 0) + value))
            else:
                people[who][field] = value
    after["place"] = people["shirou"]["place"]
    after["present"] = [who for who, fields in people.items() if fields.get("place") == after["place"]]
    after["tick"] = state.get("tick", 0) + 1
    return after
