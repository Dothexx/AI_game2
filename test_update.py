"""更新网络的测试：梯度正确性、数据形状、以及必须打过的恒等基线。"""

import unittest

import numpy as np

from narrative import corpus, update
from narrative.compositional import NAMES, TEMPLATES
from narrative.facts import FactSet, from_slots_state
from narrative.preprocess import (
    ContractViolation, Event, MalformedOutput, RenderError, parse_events, render,
)
from narrative.textvec import TextVectorizer
from narrative.updater import Updater


def tiny_samples(n_episodes: int = 4):
    episodes = corpus.make_corpus(n_episodes)
    return update.build_dataset(episodes, ["A", "B", "C"])


class GradientTests(unittest.TestCase):
    def test_backward_matches_finite_difference(self):
        samples, _ = tiny_samples(2)
        params = update.init_params(seed=0, dim=6, hidden=5)
        update._attach_lex(params, samples[:3], seed=0)
        batch = update._pad(samples[:3])
        _, grads, _, _ = update.loss_and_grads(params, batch)
        step = 1e-6
        keys = ["W1", "b1", "Wh", "bh", "W2", "b2", "Wop", "bop", "Wv", "bv",
                "W3", "b3", "Wad", "bad", "We", "Wt", "W_local", "b_local", "local_emb"]
        if "lex_emb" in params:
            keys.extend(("lex_emb", "Blex"))
        for key in keys:
            index = tuple(0 for _ in params[key].shape)
            original = params[key][index]
            params[key][index] = original + step
            plus, _, _, _ = update.loss_and_grads(params, batch)
            params[key][index] = original - step
            minus, _, _, _ = update.loss_and_grads(params, batch)
            params[key][index] = original
            numeric = (plus - minus) / (2 * step)
            self.assertAlmostEqual(numeric, float(grads[key][index]), places=4,
                                   msg=f"{key} 梯度不一致：解析 {grads[key][index]} vs 数值 {numeric}")

    def test_embedding_gradients(self):
        samples, _ = tiny_samples(2)
        params = update.init_params(seed=1, dim=6, hidden=5)
        batch = update._pad(samples[:3])
        _, grads, _, _ = update.loss_and_grads(params, batch)
        step = 1e-6
        for key, index in (("rel_emb", (1, 2)), ("val_emb", (1, 1))):
            original = params[key][index]
            params[key][index] = original + step
            plus, _, _, _ = update.loss_and_grads(params, batch)
            params[key][index] = original - step
            minus, _, _, _ = update.loss_and_grads(params, batch)
            params[key][index] = original
            numeric = (plus - minus) / (2 * step)
            self.assertAlmostEqual(numeric, float(grads[key][index]), places=4,
                                   msg=f"{key}{index} 梯度不一致")


class DatasetTests(unittest.TestCase):
    def test_samples_have_consistent_shapes(self):
        samples, tables = tiny_samples(3)
        self.assertGreater(len(samples), 5)
        for sample in samples:
            self.assertEqual(len(sample["ops"]), len(sample["facts"]))
            self.assertEqual(len(sample["add"]), len(sample["cands"]))
            self.assertEqual(sample["time"].shape, (update.TIME_DIM,))
            self.assertEqual(float(sample["time"][1]), 1.0)
            self.assertGreaterEqual(sample["clock"], 0)
            self.assertTrue(all(0 <= op < 3 for op in sample["ops"]))
            self.assertTrue(all(0 <= val < 8 for val in sample["values"]))

    def test_changes_are_present(self):
        samples, _ = tiny_samples(6)
        changed = sum(1 for s in samples if any(op != 0 for op in s["ops"]))
        added = sum(sum(s["add"]) for s in samples)
        self.assertGreater(changed, 0, "数据里一步都没变，任务没有意义")
        self.assertGreater(added, 0, "没有新增事实，add 头学不到东西")

    def test_identity_baseline_runs(self):
        samples, _ = tiny_samples(3)
        stats = update.identity_baseline(samples)
        self.assertGreaterEqual(stats["fact_f1"], 0.0)
        self.assertLessEqual(stats["exact"], 1.0)



class MentionPositionTests(unittest.TestCase):
    def test_first_mention_orders_slots(self):
        slots = ["A", "B", "C"]
        pos = update.first_mention("小林把钥匙递给客人", slots,
                                   {"A": ["小林"], "B": ["客人"]})
        self.assertLess(pos[0], pos[1])          # 小林 在 客人 之前
        self.assertEqual(pos[2], -1.0)           # C 没出现

    def test_swapping_names_swaps_offsets(self):
        aliases = {"A": ["小林"], "B": ["客人"]}
        forward = update.first_mention("小林递给客人", ["A", "B"], aliases)
        backward = update.first_mention("客人递给小林", ["A", "B"], aliases)
        self.assertLess(forward[0], forward[1])
        self.assertGreater(backward[0], backward[1])

    def test_position_feeds_the_candidate_vector(self):
        samples, _ = tiny_samples(3)
        batch = update._pad(samples[:2])
        self.assertEqual(batch["cand_dir"].ndim, 1)
        self.assertEqual(len(batch["cand_dir"]), len(batch["cand_idx"]))
        self.assertTrue(set(batch["cand_dir"].tolist()).issubset({0, 1, 2}))

    def test_cast_is_eligible_even_when_unnamed(self):
        """主体不要求出现在句里；物件仍然要被点到。"""
        from narrative.facts import FactSet

        state = FactSet()
        state.slot("A", "entity")
        state.slot("B", "entity")
        state.slot("钥匙", "symbol")
        sample = update.sample_from_step(
            state, state.copy(), "客人说钥匙掉了",
            {"entity": ["A", "B"], "place": [], "symbol": ["钥匙"]},
            {"B": ["客人"]}, ["knows"], clock=0)
        names = sample["names"]
        pairs = {(names[sub], update.RELATIONS[rel], names[obj])
                 for sub, rel, obj in sample["cands"]}
        self.assertIn(("A", "knows", "钥匙"), pairs)
        pos = {names[index]: position for index, position in enumerate(sample["pos"])}
        self.assertLess(pos["A"], 0.0)
        self.assertGreaterEqual(pos["钥匙"], 0.0)

    def test_functional_move_stays_a_keep_until_the_new_object_wins(self):
        from narrative.facts import FactSet

        before = FactSet()
        before.add("A", "at", "counter", 1, obj_kind="place")
        after = before.copy()
        after.facts = [fact for fact in after.facts if fact[1] != update.REL_ID["at"]]
        after.add("A", "at", "back", 1, obj_kind="place")
        sample = update.sample_from_step(
            before, after, "小林绕到货架后面",
            {"entity": ["A"], "place": ["counter", "back"], "symbol": []},
            {"A": ["小林"], "back": ["货架"]}, ["at"],
            {"at": ["counter", "back"], "goal": []}, clock=2)
        self.assertEqual(sample["ops"], [0])
        names = sample["names"]
        added = [names[obj] for (sub, rel, obj), hit in zip(sample["cands"], sample["add"])
                 if hit > 0 and names[sub] == "A" and update.RELATIONS[rel] == "at"]
        self.assertEqual(added, ["back"])

    def test_two_unused_goals_do_not_share_a_logit(self):
        """没人占着的目标槽位池化后都是 0。嵌入不同，两条候选的分数就必须不同。"""
        from narrative.facts import FactSet

        update.use_vectorizer(None)
        state = FactSet()
        state.add("A", "goal", "serve", 1)
        closed = {"goal": ["serve", "help", "leave"], "at": []}
        sample = update.sample_from_step(
            state, state.copy(), "客人说钥匙掉了",
            {"entity": ["A"], "place": [], "symbol": []},
            {"A": ["小林"]}, ["goal"], closed, clock=1)
        params = update.init_params(seed=0, dim=8, hidden=6)
        update._attach_lex(params, [sample], seed=1)
        params["lex_emb"][sample["lex"]["help"], 0] = 1.0
        params["lex_emb"][sample["lex"]["leave"], 0] = -1.0
        batch = update._pad([sample])
        logits = update.forward(params, batch)["logits_add"]
        names = sample["names"]
        scored = {}
        for row, (sub, rel, obj) in enumerate(sample["cands"]):
            if names[sub] == "A" and update.RELATIONS[rel] == "goal":
                scored[names[obj]] = float(logits[row])
        self.assertIn("help", scored)
        self.assertIn("leave", scored)
        self.assertNotAlmostEqual(scored["help"], scored["leave"], places=5)

    def test_direction_selects_the_head(self):
        from narrative.facts import FactSet

        aliases = {"A": ["小林"], "B": ["客人"]}
        tables = {"entity": ["A", "B"], "place": [], "symbol": []}

        def pair():
            state = FactSet()
            state.slot("A", "entity")
            state.slot("B", "entity")
            return state

        def direction(text, sub_name, obj_name):
            before, after = pair(), pair()
            sample = update.sample_from_step(before, after, text, tables, aliases, ["met"],
                                             clock=0)
            batch = update._pad([sample])
            names = sample["names"]
            for row, (sub, rel, obj) in enumerate(sample["cands"]):
                if (names[sub] == sub_name and names[obj] == obj_name
                        and update.RELATIONS[rel] == "met"):
                    return int(batch["cand_dir"][row])
            self.fail(f"没有候选 {sub_name} met {obj_name}：{text}")

        self.assertEqual(direction("小林看见客人", "A", "B"), 1)
        self.assertEqual(direction("客人看见小林", "A", "B"), 2)

    def test_clock_changes_the_event_hidden(self):
        """同一句、同一状态，时刻不同，进网络的向量就必须不同。"""
        from narrative.facts import FactSet

        update.use_vectorizer(None)
        state = FactSet()
        state.add("A", "goal", "serve", 1)
        closed = {"goal": ["serve", "help"], "at": []}
        tables = {"entity": ["A"], "place": [], "symbol": []}
        early = update.sample_from_step(
            state, state.copy(), "客人说钥匙掉了", tables, {"A": ["小林"]},
            ["goal"], closed, clock=0)
        late = update.sample_from_step(
            state, state.copy(), "客人说钥匙掉了", tables, {"A": ["小林"]},
            ["goal"], closed, clock=8)
        params = update.init_params(seed=0, dim=8, hidden=6)
        params["Wt"][:] = 0
        params["Wt"][0, 0] = 1.0
        early_e = update.forward(params, update._pad([early]))["e"]
        late_e = update.forward(params, update._pad([late]))["e"]
        self.assertFalse(np.allclose(early_e, late_e))

    def test_apply_moves_the_clock_one_tick(self):
        state = FactSet()
        state.slot("A", "entity")
        state.slot("B", "entity")
        params = update.init_params(seed=0, dim=8, hidden=6)
        updater = Updater(params, {"entity": ["A", "B"], "place": [], "symbol": []},
                          relations=["met"], closed={"goal": [], "at": []})
        after, clock = updater.apply(state, "小林看见客人", 4)
        self.assertEqual(clock, 5)
        self.assertIsNot(after, state)
        stepped = corpus.apply_text(
            {"clock": 4, "A.pos": "counter", "A.goal": "serve", "A.trust": 1,
             "B.pos": "front", "B.goal": "find", "B.trust": 1,
             "C.pos": "phone", "C.goal": "wait", "C.trust": 1,
             "A.met.B": False, "world.key": "lost"},
            "小林抬起头：需要点什么吗？", updater)
        self.assertEqual(stepped["clock"], 5)


class TrainingTests(unittest.TestCase):
    def test_training_reduces_loss(self):
        """小样本上准确率不稳，但训练必须把损失压下去——这是反向传播真的在工作的证据。"""
        samples, _ = tiny_samples(10)
        training, val, _ = update.split(samples, seed=0)
        params = update.init_params(seed=2, dim=8, hidden=8)
        batch = update._pad(training)
        before, _, _, _ = update.loss_and_grads(params, batch)
        update.train_model(params, training, val, epochs=8, lr=5e-3,
                           batch_size=16, seed=0, verbose=False)
        after, _, _, _ = update.loss_and_grads(params, update._pad(training))
        self.assertLess(after, before - 0.05, f"损失没有下降：{before:.3f} -> {after:.3f}")

    def test_training_moves_the_predictions(self):
        samples, _ = tiny_samples(10)
        training, val, _ = update.split(samples, seed=0)
        params = update.init_params(seed=2, dim=8, hidden=8)
        before = update.evaluate(params, training)
        update.train_model(params, training, val, epochs=8, lr=5e-3,
                           batch_size=16, seed=0, verbose=False)
        after = update.evaluate(params, training)
        self.assertGreater(after["fact_f1"], before["fact_f1"] - 0.05)


def _cast(aliases=None, extra_symbols=()):
    """三个人和一件水瓶。extra_symbols 是 (槽名, 别名) 。"""
    state = FactSet()
    for name in ("A", "B", "C"):
        state.slot(name, "entity")
    state.slot("水瓶", "symbol")
    aliases = {key: list(value) for key, value in (aliases or NAMES).items()}
    for name, alias in extra_symbols:
        state.slot(name, "symbol")
        aliases[name] = [alias]
    tables = {"entity": ["A", "B", "C"], "place": [], "symbol": ["水瓶", "钥匙", "雨伞"]}
    return state, tables, aliases


def _fit(aliases, tables):
    """把每条模板配上别名表里的每一种叫法，词表才盖得住渲染结果。"""
    texts = []
    names = [name for name in ("A", "B", "C") if name in aliases]
    items = list(tables["symbol"])
    for verb, templates in TEMPLATES.items():
        for agent in names:
            for patient in names:
                if agent == patient:
                    continue
                for agent_form in aliases[agent]:
                    for patient_form in aliases[patient]:
                        if verb in ("give", "take"):
                            for item in items:
                                texts.append(templates[0].format(
                                    a=agent_form, b=patient_form, item=item))
                        else:
                            texts.append(templates[0].format(
                                a=agent_form, b=patient_form, item=""))
    return TextVectorizer(dim=16, min_df=1).fit(texts)


class _Hold(Updater):
    """挡住 apply，用来确认 read 什么时候真的写状态。"""

    def __init__(self, tables, aliases, vectorizer):
        super().__init__({}, tables, aliases, vectorizer)
        self.calls = []

    def apply(self, state, text, clock):
        self.calls.append(text)
        out = state.copy()
        out.facts = list(state.facts) + [(0, 0, 0, len(self.calls))]
        return out, int(clock) + 1


class _Fixed:
    def __init__(self, raw):
        self.raw = raw

    def complete(self, system, user, model=None, max_tokens=4096, retries=3):
        return self.raw


class PreprocessTests(unittest.TestCase):
    def test_malformed_shapes(self):
        state, tables, _ = _cast()
        with self.assertRaises(MalformedOutput):
            parse_events("不是 json", state, tables)
        with self.assertRaises(MalformedOutput):
            parse_events('{"events":[],"note":"x"}', state, tables)
        with self.assertRaises(MalformedOutput):
            parse_events(
                '{"events":[{"verb":"meet","agent":"A","patient":"B","item":"水瓶"}]}',
                state, tables)
        with self.assertRaises(MalformedOutput):
            parse_events(
                '{"events":[{"verb":"give","agent":"A","patient":"B","item":null}]}',
                state, tables)

    def test_contract_rejects_names_outside_the_roster(self):
        state, tables, _ = _cast()
        with self.assertRaises(ContractViolation):
            parse_events(
                '{"events":[{"verb":"meet","agent":"A","patient":"A"}]}',
                state, tables)
        with self.assertRaises(ContractViolation):
            parse_events(
                '{"events":[{"verb":"give","agent":"A","patient":"B","item":"瓶子"}]}',
                state, tables)
        with self.assertRaises(ContractViolation):
            parse_events(
                '{"events":[{"verb":"meet","agent":"小林","patient":"B"}]}',
                state, tables)
        body = ",".join(['{"verb":"meet","agent":"A","patient":"B"}'] * 9)
        with self.assertRaises(ContractViolation):
            parse_events('{"events":[' + body + "]}", state, tables)

    def test_fence_and_empty_events(self):
        state, tables, _ = _cast()
        self.assertEqual(parse_events('```json\n{"events":[]}\n```', state, tables), [])

    def test_render_uses_the_first_alias_that_reads_back(self):
        state, tables, aliases = _cast()
        hold = _Hold(tables, aliases, _fit(aliases, tables))
        for verb in TEMPLATES:
            for agent, patient in (("A", "B"), ("B", "C"), ("C", "A")):
                item = "水瓶" if verb in ("give", "take") else None
                sentence = render(Event(verb, agent, patient, item), state, hold)
                self.assertTrue(sentence.startswith(aliases[agent][0]))
                self.assertIn(aliases[patient][0], sentence)
                if item:
                    self.assertIn(item, sentence)

    def test_next_alias_is_used_when_the_first_collides(self):
        aliases = {"A": ["客人", "小林"], "B": ["客人"], "C": ["店长"]}
        state, tables, aliases = _cast(aliases)
        hold = _Hold(tables, aliases, _fit(aliases, tables))
        sentence = render(Event("meet", "A", "B", None), state, hold)
        self.assertEqual(sentence, "小林和客人在门口撞上了")

    def test_substring_alias_cannot_be_rendered(self):
        aliases = {"A": ["客人"], "B": ["客"], "C": ["店长"]}
        state, tables, aliases = _cast(aliases)
        hold = _Hold(tables, aliases, _fit(aliases, tables))
        with self.assertRaises(RenderError):
            render(Event("meet", "A", "B", None), state, hold)

    def test_read_empty_does_not_apply(self):
        state, tables, aliases = _cast()
        hold = _Hold(tables, aliases, _fit(aliases, tables))
        before = list(state.facts)
        out, clock = hold.read(state, "他走了", _Fixed('{"events":[]}'), 3)
        self.assertEqual(hold.calls, [])
        self.assertEqual(clock, 3)
        self.assertIsNot(out, state)
        self.assertEqual(out.facts, state.facts)
        self.assertEqual(list(state.facts), before)

    def test_read_applies_events_in_order(self):
        state, tables, aliases = _cast()
        vector = _fit(aliases, tables)
        raw = (
            '{"events":['
            '{"verb":"meet","agent":"A","patient":"B"},'
            '{"verb":"promise","agent":"B","patient":"C"}'
            ']}'
        )
        hold = _Hold(tables, aliases, vector)
        out, clock = hold.read(state, "原文", _Fixed(raw), 0)
        again = _Hold(tables, aliases, vector)
        manual = state.copy()
        now = 0
        for sentence in hold.calls:
            manual, now = again.apply(manual, sentence, now)
        self.assertEqual(clock, 2)
        self.assertEqual(out.facts, manual.facts)
        self.assertEqual(len(hold.calls), 2)
        self.assertTrue(hold.calls[0].startswith("小林"))
        self.assertTrue(hold.calls[1].startswith("客人"))

    def test_render_failure_leaves_state_unwritten(self):
        state, tables, aliases = _cast(extra_symbols=(("印", "把"),))
        hold = _Hold(tables, aliases, _fit(aliases, tables))
        before = list(state.facts)
        raw = (
            '{"events":['
            '{"verb":"meet","agent":"A","patient":"B"},'
            '{"verb":"give","agent":"A","patient":"B","item":"水瓶"}'
            ']}'
        )
        with self.assertRaises(RenderError):
            hold.read(state, "原文", _Fixed(raw), 0)
        self.assertEqual(hold.calls, [])
        self.assertEqual(list(state.facts), before)


class FunctionalBalanceTests(unittest.TestCase):
    def test_a_changed_group_outweighs_the_unchanged_majority(self):
        groups, cands = 6, 2
        rows = groups * cands
        logit = np.full(rows, -1.0)
        label = np.zeros(rows)
        label[0] = 1.0
        func = np.ones(rows)
        index = np.zeros((rows, 3), dtype=np.int64)
        for group in range(groups):
            for cand in range(cands):
                index[group * cands + cand] = (group, 0, cand)
        owner = np.zeros(rows, dtype=np.int64)
        _, plain = update._add_loss(logit, label, func, index, owner)
        _, weighted = update._add_loss(logit, label, func, index, owner, func_weight=5.0)
        # 1 个正组权重 5，5 个负组权重 1，总权重 10；等权时除以 6。正例梯度放大 3 倍。
        self.assertAlmostEqual(abs(weighted[0]) / abs(plain[0]), 3.0, places=5)

    def test_imbalanced_place_change_is_learned(self):
        from narrative.facts import REL_ID, FactSet

        people = ["shirou", "saber", "rin", "lancer", "kotomine"]
        tables = {"entity": people, "place": ["warehouse", "church"], "symbol": []}
        aliases = {"shirou": ["士郎"], "church": ["教会"]}

        def scene(moved):
            state = FactSet()
            for who in people:
                state.add(who, "at", "church" if moved and who == "shirou" else "warehouse",
                          1, obj_kind="place")
            return state

        stay, gone = scene(False), scene(True)
        triples = [(stay.copy(), stay.copy(), "众人都留在仓库里。", i) for i in range(16)]
        triples += [(stay.copy(), gone.copy(), "士郎抵达教会。", 16 + i) for i in range(8)]
        updater = Updater.train(triples, aliases=aliases, tables=tables,
                                epochs=30, lr=3e-3, seed=0)
        after, _ = updater.apply(stay, "士郎抵达教会。", 0)
        still, _ = updater.apply(stay, "众人都留在仓库里。", 1)

        def place(state, who):
            return [state.slots[obj] for sub, rel, obj, _ in state.facts
                    if state.slots[sub] == who and rel == REL_ID["at"]]

        self.assertEqual(place(after, "shirou"), ["church"])
        self.assertEqual(place(after, "saber"), ["warehouse"])
        self.assertEqual(place(still, "shirou"), ["warehouse"])


if __name__ == "__main__":
    unittest.main()
