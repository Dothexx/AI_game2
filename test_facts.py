"""事实层的测试：形状、约束、以及**等变性**——迁移能力的结构前提。"""

import itertools
import unittest

import numpy as np

from narrative import facts as F
from narrative import factgraph


def sample_states():
    shop = {
        "A.pos": "counter", "A.goal": "serve", "A.trust": 2,
        "B.pos": "front", "B.goal": "find", "B.trust.B": 1,
        "A.knows.key": True, "world.key": "lost",
    }
    frame = {"world.chapter": 3, "world.place": "shirou_house",
             "world.present": ["shirou", "saber", "rin"]}
    return shop, frame


class FactSetTests(unittest.TestCase):
    def test_shop_state_converts_without_violations(self):
        shop, _ = sample_states()
        fs = F.from_slots_state(shop, ["A", "B", "C"])
        self.assertEqual(F.check(fs), [])
        self.assertTrue(fs.of("A", "at"))
        self.assertTrue(fs.of("A", "goal"))

    def test_shop_state_roundtrips(self):
        entities = ["A", "B", "C"]
        shop = {
            "A.pos": "counter", "A.goal": "serve", "A.trust": 2,
            "B.pos": "front", "B.goal": "find", "B.trust": 1,
            "C.pos": "phone", "C.goal": "wait", "C.trust": 0,
            "A.knows.key": True, "A.belief.lying": True, "A.met.B": True,
            "world.key": "found",
        }
        back = F.to_state(F.from_slots_state(shop, entities), shop)
        for key, value in shop.items():
            self.assertEqual(back.get(key), value, key)
        flipped = dict(shop)
        flipped.pop("A.met.B")
        flipped["B.met.A"] = True
        again = F.to_state(F.from_slots_state(flipped, entities), flipped)
        self.assertTrue(again.get("A.met.B"))
        self.assertNotIn("B.met.A", again)

    def test_frame_state_converts_without_violations(self):
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin", "archer"])
        self.assertEqual(F.check(fs), [])
        present = [fs.slots[fact[0]] for fact in fs.of("<world>", "chapter")]
        self.assertEqual(present, ["<world>"])
        # 三个人在场 → 三条 present + 三条 at
        self.assertEqual(sum(1 for f in fs.facts if F.RELATIONS[f[1]] == "present"), 3)
        self.assertEqual(sum(1 for f in fs.facts if F.RELATIONS[f[1]] == "at"), 3)

    def test_slots_are_anonymous_and_bounded(self):
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin", "archer"])
        idx, value, mask, n_slots = fs.tensor(max_slots=16, max_facts=96)
        self.assertLessEqual(n_slots, 16)
        self.assertEqual(mask.sum(), len(fs.facts))
        self.assertTrue((idx[mask == 0] == 0).all())

    def test_illegal_facts_are_rejected(self):
        fs = F.FactSet()
        with self.assertRaises(ValueError):
            fs.add("A", "trust", "B", 99)          # 取值越界
        with self.assertRaises(ValueError):
            fs.add("A", "present", "B")            # present 不接对象
        with self.assertRaises(KeyError):
            fs.add("A", "likes_tea", "B")          # 关系不在词表

    def test_type_check_catches_wrong_object_kind(self):
        fs = F.FactSet()
        fs.slot("A", "entity")
        fs.slot("B", "entity")
        fs.facts.append((0, F.REL_ID["trust"], 1, 3))
        self.assertEqual(F.check(fs), [])
        fs.facts.append((0, F.REL_ID["at"], 1, 1))     # at 需要 place，收到 entity
        self.assertTrue(F.check(fs))

    def test_permutation_preserves_structure(self):
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin"])
        perm = factgraph.random_permutation(len(fs.slots), seed=3)
        moved = fs.permuted(perm)
        self.assertEqual(sorted(moved.slots), sorted(fs.slots))
        self.assertEqual(len(moved.facts), len(fs.facts))
        self.assertEqual(F.check(moved), [])


class EquivarianceTests(unittest.TestCase):
    """置换实体编号，输出必须按同一次置换变化。这是"能迁移"的可验证形式。"""

    def _pairs(self, fs, perm, encoded, moved_encoded):
        lookup = {}
        for name, slot in fs.index.items():
            lookup[slot] = name
        moved_index = {name: slot for name, slot in moved_encoded["_index"].items()}
        pairs = []
        for sub, rel, obj, _ in fs.canonical().facts:
            new = (perm[sub], rel, perm[obj])
            row = moved_encoded["_rows"][new]
            old_row = encoded["_rows"][(sub, rel, obj)]
            pairs.append((old_row, row))
        return pairs

    def test_fact_representations_permute(self):
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin", "archer"])
        params = factgraph.init_params(seed=0)

        encoded = factgraph.encode(fs, params)
        rows = {}
        for row, (sub, rel, obj, _) in enumerate(fs.canonical().facts):
            rows[(sub, rel, obj)] = row
        encoded["_rows"] = rows

        perm = factgraph.random_permutation(len(fs.slots), seed=5)
        moved = fs.permuted(perm)
        moved_encoded = factgraph.encode(moved, params)
        moved_rows = {}
        for row, (sub, rel, obj, _) in enumerate(moved.canonical().facts):
            moved_rows[(sub, rel, obj)] = row
        moved_encoded["_rows"] = moved_rows

        for (sub, rel, obj), row in rows.items():
            new_row = moved_rows[(perm[sub], rel, perm[obj])]
            np.testing.assert_allclose(encoded["fact"][row], moved_encoded["fact"][new_row],
                                       atol=1e-9)

    def test_slot_representations_permute(self):
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin", "archer"])
        params = factgraph.init_params(seed=1)
        encoded = factgraph.encode(fs, params)

        perm = factgraph.random_permutation(len(fs.slots), seed=9)
        moved = factgraph.encode(fs.permuted(perm), params)
        for old, new in perm.items():
            np.testing.assert_allclose(encoded["slot"][old], moved["slot"][new], atol=1e-9)

    def test_encoding_does_not_depend_on_slot_order(self):
        """穷举若干置换，编码结果必须完全一致（排序后比较）。"""
        _, frame = sample_states()
        fs = F.from_frame_state(frame, ["shirou", "saber", "rin"])
        params = factgraph.init_params(seed=2)
        base = factgraph.encode(fs, params)["fact"]
        keys = [(f[0], f[1], f[2]) for f in fs.canonical().facts]

        values = list(range(len(fs.slots)))
        for count, order in enumerate(itertools.islice(itertools.permutations(values), 6)):
            perm = {old: order[old] for old in values}
            moved = factgraph.encode(fs.permuted(perm), params)["fact"]
            moved_keys = [(f[0], f[1], f[2]) for f in fs.permuted(perm).canonical().facts]
            for row, key in enumerate(keys):
                target = moved_keys.index((perm[key[0]], key[1], perm[key[2]]))
                np.testing.assert_allclose(base[row], moved[target], atol=1e-9)

    def test_renaming_every_symbol_changes_nothing(self):
        """换剧本最先变的是名字。事实层不发名字，改名对模型必须完全不可见。"""
        shop = {"A.pos": "counter", "A.goal": "serve", "A.trust": 3,
                "B.pos": "front", "B.goal": "find", "B.trust": 1,
                "A.knows.key": True}
        rename = {"A": "甲", "B": "乙", "C": "丙", "counter": "柜台",
                  "front": "门口", "serve": "招待", "find": "寻找"}
        renamed = {}
        for key, value in shop.items():
            head, _, tail = key.partition(".")
            new_key = f"{rename.get(head, head)}.{rename.get(tail, tail)}"
            renamed[new_key] = rename.get(value, value) if isinstance(value, str) else value

        params = factgraph.init_params(seed=7)
        a = factgraph.encode(F.from_slots_state(shop, ["A", "B", "C"]), params)["fact"]
        b = factgraph.encode(F.from_slots_state(renamed, ["甲", "乙", "丙"]), params)["fact"]
        key = lambda rows: np.array(sorted(tuple(np.round(row, 9)) for row in rows))
        np.testing.assert_allclose(key(a), key(b), atol=1e-9)

    def test_one_encoder_serves_both_scripts(self):
        """两套剧本的实体表天差地别，但进同一台编码器后形状完全一致。"""
        shop, frame = sample_states()
        params = factgraph.init_params(seed=4)
        shop_fs = F.from_slots_state(shop, ["A", "B", "C"])
        game_fs = F.from_frame_state(frame, ["shirou", "saber", "rin", "archer"])
        a = factgraph.encode(shop_fs, params)
        b = factgraph.encode(game_fs, params)
        self.assertEqual(a["fact"].shape, b["fact"].shape)
        self.assertEqual(a["slot"].shape, b["slot"].shape)
        # 两套剧本的实体名字完全不相交。<world> 是结构槽，不算实体。
        def people(fs):
            return {fs.slots[slot] for slot, kind in fs.kind.items() if kind == "entity"}

        self.assertFalse(people(shop_fs) & people(game_fs))


if __name__ == "__main__":
    unittest.main()
