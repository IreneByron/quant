import unittest

from quant.options import american_price, expiry_probabilities


class OptionsTest(unittest.TestCase):
    def test_snapshot_price(self):
        value = american_price(265.6, 250, 21/365, .03, .48, "put")
        self.assertAlmostEqual(value, 5.51, places=2)

    def test_exercise_floor(self):
        self.assertGreaterEqual(american_price(50, 100, .1, .05, .2, "put"), 50)

    def test_short_put_breakeven_and_probability(self):
        args = (265.6, 250, 21/365, .48, 0, "put", "short", 5.62)
        uncharged = expiry_probabilities(*args)
        charged = expiry_probabilities(*args, fee_per_share=.1)
        self.assertAlmostEqual(uncharged["break_even"], 244.38)
        self.assertAlmostEqual(uncharged["profit_probability"], .74718, places=5)
        self.assertGreater(uncharged["profit_probability"], 1 - uncharged["itm_probability"])
        self.assertLess(charged["profit_probability"], uncharged["profit_probability"])

    def test_long_short_complement(self):
        for kind in ("put", "call"):
            args = (265.6, 250, 21/365, .48, 0, kind)
            buy = expiry_probabilities(*args, "long", 5.62)
            sell = expiry_probabilities(*args, "short", 5.62)
            self.assertAlmostEqual(buy["profit_probability"] + sell["profit_probability"], 1)
