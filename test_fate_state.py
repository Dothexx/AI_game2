"""冬木桥接与标注器的测试：往返一致、非法值被丢、一致性计算合理。"""

import unittest

from narrative import annotate, fate_state

TERMS = {
    "status": ["待命", "行动", "交谈", "观察", "战斗", "休息", "离场"],
    "motive": ["援助", "调查", "等待", "完成", "照料", "掩护", "撤离", "守护", "求胜", "试探"],
    "emotion": ["平静", "警惕", "焦虑", "愤怒", "悲伤", "安心", "惊讶", "坚定"],
    "health": ["正常", "轻伤", "重伤", "失能"],
    "energy": ["充沛", "一般", "疲惫", "耗尽"],
    "places": ["warehouse", "church", "night_town"],
}

INITIAL = {
    "tick": 0,
    "place": "warehouse",
    "present": ["shirou", "saber"],
    "chapter": 1,
    "people": {
        "shirou": {"place": "warehouse", "status": "观察", "motive": "调查",
                   "emotion": "警惕", "health": "轻伤", "energy": "一般"},
        "saber": {"place": "warehouse", "status": "交谈", "motive": "守护",
                  "emotion": "平静", "health": "正常", "energy": "一般"},
        "rin": {"place": "night_town", "status": "待命", "motive": "等待",
                "emotion": "平静", "health": "正常", "energy": "充沛"},
    },
}


class FateStateTests(unittest.TestCase):
    def test_round_trip_preserves_every_field(self):
        fs = fate_state.from_demo(INITIAL)
        back = fate_state.to_demo(fs, INITIAL)
        for who, fields in INITIAL["people"].items():
            for field, value in fields.items():
                self.assertEqual(back["people"][who][field], value,
                                 f"{who}.{field} 往返丢了")

    def test_extra_relations_are_registered(self):
        from narrative.facts import REL_ID

        fate_state.activate()
        for name in ("status", "emotion", "health", "energy"):
            self.assertIn(name, REL_ID)

    def test_diff_sees_a_change(self):
        before = fate_state.from_demo(INITIAL)
        moved = {**INITIAL, "people": {
            **INITIAL["people"],
            "saber": {**INITIAL["people"]["saber"], "emotion": "坚定"}}}
        after = fate_state.from_demo(moved)
        diff = fate_state.diff_people(before, after)
        self.assertEqual(diff["saber"]["emotion"], "坚定")

    def test_plot_round_trip(self):
        state = {**INITIAL, "contract": True, "events": ["chapel-bell"],
                 "knowledge": {"shirou": ["bell", "seal"]},
                 "promise": {"from": "saber", "to": "shirou", "place": "church", "status": "open"},
                 "journeys": [{"who": "rin", "toward": "church", "phase": "going"}]}
        back = fate_state.to_demo(fate_state.from_demo(state), state)
        self.assertEqual(back["knowledge"]["shirou"], ["bell", "seal"])
        self.assertEqual(back["promise"]["status"], "open")
        self.assertEqual(back["promise"]["place"], "church")
        self.assertEqual(back["journeys"], state["journeys"])
        self.assertTrue(back["contract"])
        self.assertEqual(back["events"], ["chapel-bell"])
        self.assertEqual(set(back["present"]), {"shirou", "saber"})

    def test_partial_affair_is_not_a_promise(self):
        state = {**INITIAL, "promise": {"from": "saber", "to": "shirou", "status": "open"}}
        back = fate_state.to_demo(fate_state.from_demo(state), state)
        self.assertIsNone(back["promise"])

    def test_diff_is_empty_when_nothing_changed(self):
        a = fate_state.from_demo(INITIAL)
        b = fate_state.from_demo(INITIAL)
        self.assertEqual(fate_state.diff_people(a, b), {})


class AnnotateValidationTests(unittest.TestCase):
    def test_drops_values_outside_the_vocabulary(self):
        raw = {"saber": {"emotion": "莫名其妙", "status": "交谈"}}
        kept = annotate.validate(raw, INITIAL, TERMS)
        self.assertEqual(kept, {"saber": {"status": "交谈"}})

    def test_drops_unknown_people(self):
        raw = {"gilgamesh": {"status": "行动"}, "rin": {"status": "观察"}}
        kept = annotate.validate(raw, INITIAL, TERMS)
        self.assertEqual(list(kept), ["rin"])

    def test_agreement_is_one_for_identical(self):
        left = {"saber": {"status": "交谈", "emotion": "坚定"}}
        self.assertEqual(annotate.agreement(left, left), 1.0)

    def test_agreement_penalises_missing_items(self):
        left = {"saber": {"status": "交谈", "emotion": "坚定"}}
        right = {"saber": {"status": "交谈"}}
        self.assertAlmostEqual(annotate.agreement(left, right), 0.5)

    def test_empty_labels_agree(self):
        self.assertEqual(annotate.agreement({}, {}), 1.0)

    def test_parse_extracts_json_from_prose(self):
        self.assertEqual(annotate.parse('好的，结果如下：{"changes": {}} 完毕'),
                         {"changes": {}})


if __name__ == "__main__":
    unittest.main()
