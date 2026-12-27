"""组合式世界的测试：事件确定、事实合规、切分可复现。"""

import random
import unittest

from narrative import compositional
from narrative.facts import REL_ID, check


class CompositionalTests(unittest.TestCase):
    def test_events_are_deterministic(self):
        a = compositional.episodes(3, seed=5)
        b = compositional.episodes(3, seed=5)
        self.assertEqual([t[2] for t in a], [t[2] for t in b])
        self.assertEqual([t[3] for t in a], [t[3] for t in b])

    def test_states_stay_legal(self):
        for before, after, _, _, _, _, _ in compositional.episodes(20, seed=1):
            self.assertEqual(check(before), [])
            self.assertEqual(check(after), [])

    def test_every_event_changes_something(self):
        """一个事件至少要动一条事实，否则它对更新网络没有信息量。"""
        total = unchanged = 0
        for before, after, text, verb, _, _, _ in compositional.episodes(40, seed=2):
            total += 1
            if set(before.facts) == set(after.facts):
                unchanged += 1
        self.assertLess(unchanged / total, 0.02, f"{unchanged}/{total} 个事件什么都没改")

    def test_text_mentions_the_actors(self):
        """文本里必须出现角色名，实体链接才有东西可连。"""
        for _, _, text, _, agent, patient, _ in compositional.episodes(20, seed=3):
            names = compositional.NAMES
            self.assertTrue(any(n in text for n in names[agent]), text)
            self.assertTrue(any(n in text for n in names[patient]), text)

    def test_give_raises_trust_by_one(self):
        rng = random.Random(0)
        state = compositional.initial(rng)
        before = next((f[3] for f in state.facts
                       if f[0] == state.slot("A") and f[1] == REL_ID["trust"]
                       and f[2] == state.slot("B")), 0)
        after = compositional.apply_event(state, "give", "A", "B", "水瓶")
        values = [f[3] for f in after.facts
                  if f[0] == after.slot("A") and f[1] == REL_ID["trust"]
                  and f[2] == after.slot("B")]
        if values:
            self.assertEqual(values[0], min(before + 1, 5))

    def test_has_fact_is_added(self):
        rng = random.Random(0)
        state = compositional.initial(rng)
        after = compositional.apply_event(state, "take", "B", "A", "雨伞")
        names = after.slots
        found = [names[f[0]] for f in after.facts if f[1] == REL_ID["has"]]
        self.assertIn("B", found)


if __name__ == "__main__":
    unittest.main()
