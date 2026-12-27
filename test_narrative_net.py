"""narrative 包的行为测试。"""

import copy
import unittest

import numpy as np

from narrative import corpus
from narrative.features import D_CAND, D_ENT, D_GLOBAL, encode_decision, family_bucket
from narrative.model import LinearRouter, Router, batch_from_decisions
from narrative.world import (StateError, Storylet, apply_effects, check,
                             validate_transition)


class WorldTests(unittest.TestCase):
    def test_condition_operators(self):
        state = {"A.pos": "counter", "B.trust": 2, "A.knows.key": False}
        self.assertTrue(check(state, {"A.pos": "counter"})[0])
        self.assertFalse(check(state, {"A.pos": "back"})[0])
        self.assertTrue(check(state, {"B.trust": (">=", 2)})[0])
        self.assertFalse(check(state, {"B.trust": (">", 2)})[0])
        self.assertTrue(check(state, {"A.pos": ("in", {"counter", "front"})})[0])
        self.assertTrue(check(state, {"A.knows.key": ("not", True)})[0])
        self.assertFalse(check(state, {"A.missing": ("exists", True)})[0])
        self.assertTrue(check(state, {"A.missing": ("exists", False)})[0])

    def test_effects_and_hard_constraints(self):
        state = {"B.trust": 3, "A.pos": "counter", "clock": 0}
        new = apply_effects(state, {"B.trust": ("+", 1), "A.pos": "back"})
        validate_transition(state, new)
        self.assertEqual((new["B.trust"], new["A.pos"]), (4, "back"))

        with self.assertRaises(StateError):
            validate_transition(state, apply_effects(state, {"B.trust": ("+", 3)}))
        with self.assertRaises(StateError):
            validate_transition(state, apply_effects(state, {"A.pos": "moon"}))
        with self.assertRaises(StateError):
            validate_transition(state, {"B.trust": 9})

    def test_storylet_applicability_honours_cooldown_and_forbids(self):
        state = {"clock": 5, "A.pos": "counter"}
        s = Storylet("x", "f", "", requires={"A.pos": "counter"},
                     forbids={"A.pos": "counter"}, cooldown=2)
        self.assertFalse(s.applicable(state, {}, 5)[0])
        s2 = Storylet("y", "f", "", requires={"A.pos": "counter"}, cooldown=2)
        self.assertTrue(s2.applicable(state, {}, 5)[0])
        self.assertFalse(s2.applicable(state, {"y": 4}, 5)[0])  # 间隔 1 < 2
        self.assertTrue(s2.applicable(state, {"y": 3}, 5)[0])   # 间隔 2


class FeatureTests(unittest.TestCase):
    def test_shapes_and_determinism(self):
        episode = corpus.simulate_episode(1)
        decision = episode["decisions"][0]
        self.assertEqual(len(decision["ents"]), 3)
        self.assertEqual(len(decision["ents"][0]), D_ENT)
        self.assertEqual(len(decision["glob"]), D_GLOBAL)
        self.assertEqual(len(decision["cands"][0]), D_CAND)

        state = episode["events"][0]["state"] | {"clock": episode["events"][0]["clock"]}
        cands = corpus.candidates(state, {})
        again = encode_decision(state, cands, {})
        self.assertEqual(again["ents"], decision["ents"])

    def test_family_bucket_is_stable(self):
        self.assertEqual(family_bucket("inform"), family_bucket("inform"))
        self.assertTrue(0 <= family_bucket("whatever") < 4)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.decisions = [d for ep in (corpus.simulate_episode(i) for i in range(6))
                          for d in ep["decisions"] if len(d["cands"]) >= 2]

    def test_gradient_matches_finite_difference(self):
        net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=6, score_hidden=4, seed=0)
        batch = batch_from_decisions(self.decisions[:5])
        _, grads = net.loss_and_grads(batch)
        step = 1e-6
        for key in ("q", "W1", "b1", "W2", "b2", "W3", "b3"):
            idx = tuple(0 for _ in net.params[key].shape)
            original = net.params[key][idx]
            net.params[key][idx] = original + step
            plus, _ = net.loss_and_grads(batch)
            net.params[key][idx] = original - step
            minus, _ = net.loss_and_grads(batch)
            net.params[key][idx] = original
            numeric = (plus - minus) / (2 * step)
            self.assertAlmostEqual(numeric, grads[key][idx], places=5,
                                   msg=f"{key} 梯度不一致")

    def test_probabilities_normalise_per_decision(self):
        net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=8, score_hidden=4, seed=0)
        batch = batch_from_decisions(self.decisions[:8])
        prob = net.probs(batch)
        for start, count in zip(batch["starts"], batch["counts"]):
            self.assertAlmostEqual(float(prob[start:start + count].sum()), 1.0, places=8)

    def test_training_reduces_loss(self):
        from narrative.model import Adam
        np.random.seed(0)
        net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=16, score_hidden=8, seed=0)
        opt = Adam(net.params, lr=3e-3)
        batch = batch_from_decisions(self.decisions)
        first, _ = net.loss_and_grads(batch)
        for _ in range(30):
            loss, grads = net.loss_and_grads(batch)
            opt.step(grads)
        self.assertLess(loss, first - 0.05)

    def test_checkpoint_round_trip(self):
        import tempfile

        net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=8, score_hidden=4, seed=3)
        batch = batch_from_decisions(self.decisions[:5])
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/net.npz"
            net.save(path)
            again = Router.load(path)
        np.testing.assert_allclose(net.scores(batch), again.scores(batch))

    def test_linear_router_shapes(self):
        lin = LinearRouter(D_ENT, D_GLOBAL, D_CAND, seed=0)
        batch = batch_from_decisions(self.decisions[:4])
        loss, grads = lin.loss_and_grads(batch)
        self.assertTrue(np.isfinite(loss))
        self.assertEqual(grads["w_cand"].shape, (D_CAND,))


class CorpusTests(unittest.TestCase):
    def test_episode_is_playable_and_valid(self):
        episode = corpus.simulate_episode(7)
        self.assertGreaterEqual(len(episode["decisions"]), 5)
        for decision in episode["decisions"]:
            self.assertIn(decision["y"], range(len(decision["cands"])))

    def test_candidates_never_break_hard_constraints(self):
        """候选集合里不该出现任何会写坏状态的块。"""
        episode = corpus.simulate_episode(11)
        last_played = {}
        for event in episode["events"]:
            state = dict(event["state"], clock=event["clock"])
            for storylet in corpus.candidates(state, last_played):
                validate_transition(state, apply_effects(state, storylet.effects))
                self.assertIn(storylet.id, event["options"])

    def test_transcript_compiles(self):
        text = ("【小林】需要点什么吗？\n"
                "【客人】钥匙掉在店里了。\n"
                "小林绕到货架后面，一格一格看过去。\n")
        result = corpus.compile_transcript(text)
        self.assertGreater(result["hits"], 0)
        for decision in result["decisions"]:
            self.assertIn(decision["y"], range(len(decision["cands"])))


class ParaphraseTests(unittest.TestCase):
    def test_every_storylet_has_several_wordings(self):
        from narrative import corpus
        for storylet in corpus.WORLD:
            options = corpus.PARAPHRASES.get(storylet.id)
            self.assertIsNotNone(options, f"{storylet.id} 没有多种说法")
            self.assertGreaterEqual(len(options), 4)
            self.assertEqual(len(set(options)), len(options), "同一块的几种说法不能重复")

    def test_simulator_varies_the_wording(self):
        from narrative import corpus
        texts = {event["text"] for episode in corpus.make_corpus(40)
                 for event in episode["events"]}
        self.assertGreater(len(texts), 16, f"说法还是太少：{len(texts)}")
        for episode in corpus.make_corpus(3):
            for event in episode["events"]:
                self.assertIn("variant", event)


class RouterTests(unittest.TestCase):
    def _setup(self):
        episode = corpus.simulate_episode(3)
        event = episode["events"][0]
        state = dict(event["state"], clock=event["clock"])
        cands = [corpus.BY_ID[i] for i in event["options"]]
        return state, cands, event["options"]

    def test_net_router_picks_from_candidates(self):
        import random

        from narrative.router import NetRouter
        net = Router(D_ENT, D_GLOBAL, D_CAND, hidden=8, score_hidden=4, seed=0)
        router = NetRouter(net=net)
        state, cands, ids = self._setup()
        self.assertIn(router.choose(state, cands, {}).id, ids)
        self.assertIn(router.sample(state, cands, {}, rng=random.Random(0)).id, ids)

    def test_rule_router_prefers_high_motive(self):
        from narrative.router import RuleRouter
        state, cands, _ = self._setup()
        pick = RuleRouter().choose(state, cands, {})
        self.assertEqual(pick.motive, max(s.motive for s in cands))


class LibraryTests(unittest.TestCase):
    def _write(self, storylets):
        import json
        import os
        import tempfile
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "lib.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"storylets": storylets}, handle, ensure_ascii=False)
        return path

    def test_dedupes_and_adds_fallback(self):
        base = dict(family="battle", text="x", requires={}, effects={}, motive=2,
                    tension=0.5, goal_tag="", cooldown=1, ends=False)
        path = self._write([dict(base, id="a"), dict(base, id="a", text="重复")])
        library = corpus.load_library(path)
        self.assertEqual(len(library), 2)          # 一个唯一 id + 一个兜底
        self.assertTrue(any(s.family == "idle" for s in library))

    def test_fate_episode_runs_on_small_library(self):
        path = self._write([
            {"id": "meet", "family": "inform", "text": "士郎在街角遇见凛。",
             "requires": {"A.pos": "front"}, "effects": {"B.pos": "front", "B.trust": ["+", 1]},
             "motive": 3, "tension": 0.5, "goal_tag": "help", "cooldown": 1, "ends": False},
        ])
        library = corpus.load_library(path)
        episode = corpus.simulate_episode(5, world=library, initial=corpus.fate_initial)
        self.assertGreaterEqual(len(episode["decisions"]), 3)
        for decision in episode["decisions"]:
            self.assertIn(decision["y"], range(len(decision["cands"])))


class GameDataTests(unittest.TestCase):
    def test_set_operators(self):
        state = {"world.present": ["saber", "shirou"], "world.place": "warehouse"}
        self.assertTrue(check(state, {"world.present": ("has", "saber")})[0])
        self.assertFalse(check(state, {"world.present": ("has", "rin")})[0])
        self.assertTrue(check(state, {"world.present": ("has_all", ["saber", "shirou"])})[0])
        self.assertFalse(check(state, {"world.present": ("has_all", ["saber", "rin"])})[0])
        self.assertTrue(check(state, {"world.place": ("in", ["warehouse"])})[0])

    def test_extracts_authored_blocks(self):
        from narrative.gamedata import build_blocks
        blocks = build_blocks()["blocks"]
        self.assertGreaterEqual(len(blocks), 20)
        for block in blocks:
            self.assertIn("world.present", block["requires"])
            self.assertIn("world.place", block["requires"])
            self.assertIn("world.chapter", block["requires"])

    def test_real_conditions_fire(self):
        from narrative.gamedata import _as_dsl, build_blocks
        blocks = build_blocks()["blocks"]
        state = {"clock": 1, "world.chapter": 1, "world.place": "warehouse",
                 "world.present": ["shirou", "saber"]}
        hits = [b["id"] for b in blocks if check(state, _as_dsl(b["requires"]))[0]]
        self.assertIn("fixed:summon", hits)
        self.assertNotIn("interlude:rin_pact", hits)   # 第 3 章、凛，此帧不该出现


class SchemaTests(unittest.TestCase):
    def test_default_schema_keeps_old_dimensions(self):
        from narrative.features import DEFAULT
        self.assertEqual((DEFAULT.d_ent, DEFAULT.d_global, DEFAULT.d_cand), (14, 40, 45))
        self.assertEqual((D_ENT, D_GLOBAL, D_CAND), (14, 40, 45))

    def test_game_schema_dimensions(self):
        from narrative.features import GAME
        self.assertEqual((GAME.d_ent, GAME.d_global, GAME.d_cand), (4, 45, 45))

    def test_place_and_chapter_enter_the_state_vector(self):
        from narrative.features import GAME, encode_decision
        from narrative.gamedata import frame_state
        from narrative.world import Storylet

        block = Storylet("x", "interlude", "测试", requires={}, effects={})
        a = frame_state(GAME, 2, "church", ["shirou", "saber"])
        b = frame_state(GAME, 2, "warehouse", ["shirou", "saber"])
        c = frame_state(GAME, 4, "church", ["shirou", "saber"])
        ga = encode_decision(a, [block], {}, None, GAME)["glob"]
        gb = encode_decision(b, [block], {}, None, GAME)["glob"]
        gc = encode_decision(c, [block], {}, None, GAME)["glob"]
        self.assertNotEqual(ga, gb)      # 换地点要变
        self.assertNotEqual(ga, gc)      # 换章节要变
        self.assertEqual(len(ga), GAME.d_global)

    def test_entity_count_follows_schema(self):
        from narrative.features import DEFAULT, GAME, encode_decision
        from narrative.world import Storylet

        block = Storylet("x", "interlude", "测试", requires={}, effects={})
        state = {"clock": 0}
        self.assertEqual(len(encode_decision(state, [block], {})["ents"]), len(DEFAULT.entities))
        self.assertEqual(len(encode_decision(state, [block], {}, None, GAME)["ents"]),
                         len(GAME.entities))

    def test_game_schema_validation_accepts_real_frames(self):
        from narrative.features import GAME
        from narrative.gamedata import frame_state
        from narrative.world import validate_transition

        state = frame_state(GAME, 3, "shirou_house", ["shirou", "rin"])
        validate_transition(state, dict(state), GAME)      # 不该抛
        bad = dict(state)
        bad["shirou.pos"] = "moon"
        with self.assertRaises(StateError):
            validate_transition(state, bad, GAME)


class GameLogTests(unittest.TestCase):
    SAMPLE = "data/sample_gamelog.jsonl"

    def test_button_and_free_input_are_separated(self):
        """按按钮与自由输入是两种任务：前者有展示集可比，后者没有。"""
        from narrative.gamelog import load_records, to_decisions
        records = load_records(self.SAMPLE)
        decisions, stats = to_decisions(records, mode="offered")
        self.assertEqual(stats["free_input"], 2)     # 两条是玩家自己打的字
        self.assertEqual(stats["inconsistent"], 0)   # 按钮样本不该自相矛盾
        self.assertEqual(decisions, [])              # 展示集都只有 1 个可识别块

    def test_reads_and_converts(self):
        from narrative.gamelog import load_records, to_decisions
        records = load_records(self.SAMPLE)
        self.assertEqual(len(records), 6)
        decisions, stats = to_decisions(records, mode="availability")
        self.assertEqual(stats["records"], 6)
        self.assertGreaterEqual(stats["used"], 1)
        self.assertEqual(stats["used"] + stats["no_label"] + stats["label_missing"]
                         + stats["inconsistent"] + stats["too_few"], 6)
        for decision in decisions:
            self.assertIn(decision["y"], range(len(decision["cands"])))

    def test_offered_mode_only_uses_shown_options(self):
        """样例里这一拍玩家只看到 wax 和一句线程问句，候选就该只有 wax。"""
        from narrative.gamelog import load_records, state_from, to_decisions
        records = [{
            "v": 1, "turn": 1,
            "state": {"chapter": 2, "place": "church",
                      "present": ["shirou", "saber", "kotomine", "rin"], "flags": []},
            "offered": ["scene:wax", "thread:grail"], "input": "问言峰",
            "choiceId": "scene:wax", "resolved": "scene:wax",
        }]
        decisions, stats = to_decisions(records, mode="offered")
        self.assertEqual(stats["unknown_offered"], 1)     # thread:grail 不在库里
        self.assertEqual(stats["used"], 0)                # 展示集只有 1 个能识别的块
        self.assertEqual(decisions, [])

    def test_offered_mode_never_injects_unshown_blocks(self):
        from narrative.gamelog import to_decisions
        records = [{
            "v": 1, "turn": 1,
            "state": {"chapter": 2, "place": "church",
                      "present": ["shirou", "saber", "kotomine", "rin"], "flags": []},
            "offered": ["scene:wax", "fixed:grail_cost"], "input": "问言峰",
            "choiceId": "fixed:grail_cost", "resolved": "fixed:grail_cost",
        }]
        decisions, stats = to_decisions(records, mode="offered")
        self.assertEqual(stats["used"], 1)
        ids = {decision["meta"][i]["id"] for decision in decisions
               for i in range(len(decision["cands"]))}
        self.assertEqual(ids, {"interlude:wax", "fixed:grail_cost"})

    def test_availability_mode_widens_the_set(self):
        from narrative.gamelog import load_records, to_decisions
        records = load_records(self.SAMPLE)
        offered, first = to_decisions(records, mode="offered")
        widened, second = to_decisions(records, mode="availability")
        self.assertGreaterEqual(second["used"], first["used"])
        self.assertEqual(len(widened) >= len(offered), True)

    def test_state_uses_game_schema_dimensions(self):
        from narrative.features import GAME
        from narrative.gamelog import load_records, to_decisions
        decisions, _ = to_decisions(load_records(self.SAMPLE), mode="availability")
        if decisions:
            self.assertEqual(len(decisions[0]["glob"]), GAME.d_global)
            self.assertEqual(len(decisions[0]["ents"]), len(GAME.entities))

    def test_label_normalisation(self):
        from narrative.gamelog import _normalise
        self.assertEqual(_normalise("scene:bow"), "interlude:bow")
        self.assertEqual(_normalise("fixed:x"), "fixed:x")
        self.assertIsNone(_normalise(None))

    def test_missing_file_is_empty(self):
        from narrative.gamelog import load_records, to_decisions
        self.assertEqual(load_records("data/does-not-exist.jsonl"), [])
        decisions, stats = to_decisions([])
        self.assertEqual((len(decisions), stats["records"]), (0, 0))


class SplitAndRouterTests(unittest.TestCase):
    def test_transcript_lands_in_train_not_test(self):
        from narrative.train import build_splits
        train, val, test, _, _ = build_splits(20, 0, "data/sample_scene.txt")
        ids = {ep.get("id") for ep in train}
        self.assertTrue(any(str(i).startswith("transcript:") for i in ids),
                        f"训练集里没有剧本 episode：{sorted(ids)}")
        self.assertFalse(any(str(ep.get("id", "")).startswith("transcript:")
                             for ep in test))

    def test_every_episode_has_an_id(self):
        from narrative.train import build_splits
        train, val, test, _, _ = build_splits(12, 0)
        for group in (train, val, test):
            for episode in group:
                self.assertTrue(episode.get("id"))

    def test_router_refuses_mismatched_dimensions(self):
        from narrative.router import NetRouter
        from narrative.world import Storylet
        net = Router(D_ENT, D_GLOBAL, D_CAND + 3, hidden=8, score_hidden=4, seed=0)
        router = NetRouter(net=net)
        block = Storylet("x", "interlude", "测试", requires={}, effects={})
        with self.assertRaises(ValueError):
            router.choose({"clock": 0}, [block], {})

    def test_router_uses_the_schema_saved_with_the_model(self):
        import tempfile

        from narrative.features import GAME, encode_decision
        from narrative.router import NetRouter
        from narrative.world import Storylet

        net = Router(GAME.d_ent, GAME.d_global, GAME.d_cand, hidden=8,
                     score_hidden=4, seed=0, schema_name="fate-game")
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/game.npz"
            net.save(path)
            router = NetRouter(path)
        self.assertEqual(router.schema_name, "fate-game")
        block = Storylet("x", "interlude", "测试场景", requires={}, effects={})
        state = {"clock": 1, "world.chapter": 2, "world.place": "church"}
        scores = router.scores(state, [block], {})
        self.assertEqual(len(scores), 1)
        self.assertEqual(len(encode_decision(state, [block], {}, None, GAME)["glob"]),
                         GAME.d_global)


if __name__ == "__main__":
    unittest.main()
