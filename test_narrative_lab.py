import unittest

from narrative_lab import simulate


class NarrativeTests(unittest.TestCase):
    def test_observation_changes_action(self):
        unseen = simulate()["events"][0]
        seen = simulate(seen=True)["events"][0]
        self.assertEqual(unseen["before"]["world.water.location"], seen["before"]["world.water.location"])
        self.assertEqual((unseen["selected"], seen["selected"]), ("ask", "go"))

    def test_private_promise_changes_reply_only_after_request(self):
        free, bound = simulate(), simulate(promised=True)
        self.assertEqual(free["events"][0]["candidates"], bound["events"][0]["candidates"])
        self.assertEqual(bound["events"][1]["selected"], "reserve")
        self.assertEqual(bound["final"]["A.thirst"], "high")

    def test_history_changes_presentation(self):
        first, second = simulate(recent="tell"), simulate(recent="point")
        self.assertEqual(first["events"][1]["selected"], "point")
        self.assertEqual(second["events"][1]["selected"], "tell")
        self.assertEqual(first["final"], second["final"])

    def test_updates_and_replay(self):
        for seen in (True, False):
            for promised in (True, False):
                run = simulate(seen, promised)
                state = run["events"][0]["before"].copy()
                for event in run["events"]:
                    self.assertEqual(state, event["before"])
                    if event["selected"] == "drink":
                        self.assertEqual(state["world.water.location"], "A")
                        self.assertEqual(state["A.thirst"], "high")
                    state.update(event["effects"])
                self.assertEqual(state, run["final"])
                self.assertEqual(simulate(**run["config"]), run)

    def test_take_syncs_the_actors_own_belief(self):
        """亲手把水瓶拿起来的人，不该继续相信它在柜子里。"""
        run = simulate(seen=True)
        self.assertEqual(run["final"]["world.water.location"], "A")
        self.assertEqual(run["final"]["A.belief.location"], "A")
        # 乙没看见这一步，信息差要保留
        self.assertEqual(run["final"]["B.belief.location"], "cabinet")
