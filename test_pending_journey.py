import unittest

from narrative.journey import resolve
from tools.train_movement_pair import PEOPLE, PLACES


class PendingJourneyTests(unittest.TestCase):
    def read(self, history, text):
        return resolve(history,text,PEOPLE,PLACES)

    def test_identical_arrival_uses_prior_traveler_and_destination(self):
        self.assertEqual(self.read(["凛准备前往森林。","雨停了。"],"她到了。"),("rin","forest"))
        self.assertEqual(self.read(["Saber准备前往教会。","雨停了。"],"她到了。"),("saber","church"))

    def test_questions_cancellation_and_conflicting_destinations(self):
        start=["凛准备前往森林。"]
        self.assertIsNone(self.read(start,"她到了？"))
        self.assertIsNone(self.read(start+["行程取消了。"],"她到了。"))
        self.assertIsNone(self.read(start,"她抵达教会。"))

    def test_multiple_pending_travelers_are_ambiguous(self):
        self.assertIsNone(self.read(["凛准备前往森林。","Saber准备前往河岸。"],"她到了。"))
