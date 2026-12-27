import unittest
from narrative.fate_beat import apply_changes


class MovementTests(unittest.TestCase):
    def test_companion_can_stay_behind(self):
        old = {"place":"warehouse","present":["shirou","saber"],"tick":3,
               "people":{"shirou":{"place":"warehouse"},"saber":{"place":"warehouse"},
                         "kotomine":{"place":"church"}}}
        new = apply_changes(old, {"shirou":{"place":"church"}})
        self.assertEqual(new["place"], "church")
        self.assertEqual(set(new["present"]), {"shirou","kotomine"})
        self.assertEqual(new["people"]["saber"]["place"], "warehouse")
        self.assertEqual(new["tick"], 4)
        self.assertEqual(old["people"]["shirou"]["place"], "warehouse")
        both = apply_changes(old, {p:{"place":"church"} for p in ["shirou","saber"]})
        self.assertIn("saber",both["present"])
        wait = apply_changes(old,{})
        self.assertEqual(wait["people"],old["people"])
