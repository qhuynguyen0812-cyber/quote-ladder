"""Offline tests for the eight-scan window."""
import json
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import stability as s


class WindowTests(TestCase):
    def setUp(self):
        self.scan = s.read(s.STUDY / "01.json")

    def test_exact_target_and_one_micro_below(self):
        ref = Fraction(1000000)
        self.assertEqual(s.classify(ref, 995000, 990000), (990000, "met"))
        self.assertEqual(s.classify(ref, 995000, 989999), (990000, "quote"))
        self.assertEqual(s.classify(ref, 989999, 984999), (990000, "miss"))
        self.assertEqual(s.classify(ref + Fraction(1, 10**21), 995000, 990000), (990001, "quote"))

    def test_replayed_scan_cannot_stand_in_for_another(self):
        with self.assertRaises(ValueError):
            s.check_round(self.scan, 2)

    def test_duplicate_and_wrong_mint(self):
        self.scan["quotes"].append(self.scan["quotes"][0])
        with self.assertRaises(ValueError):
            s.check_round(self.scan, 1)
        self.scan["quotes"].pop()
        self.scan["mapping"]["WSOL"]["body"]["solana"]["decimal_place"] = 6
        self.assertTrue(all("reason" in x for x in s.check_round(self.scan, 1).values()))

    def test_failed_price_is_a_gap(self):
        self.scan["prices"]["status"] = 429
        self.assertTrue(all("reason" in x for x in s.check_round(self.scan, 1).values()))

    def test_one_stale_leg(self):
        self.scan["prices"]["body"]["usd-coin"]["last_updated_at"] -= 301
        self.assertTrue(all("reason" in x for x in s.check_round(self.scan, 1).values()))

    def test_gap_does_not_imply_change_or_consistency(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "plan.json").write_bytes((s.STUDY / "plan.json").read_bytes())
            self.scan["quotes"].pop(0)
            (folder / "01.json").write_text(json.dumps(self.scan), encoding="utf-8")
            (folder / "03.json").write_bytes((s.STUDY / "03.json").read_bytes())
            rows = s.collect(folder)
            self.assertEqual(s.summary(rows[1]), (1, 7, 0))
            self.assertEqual(s.summary(rows[1000]), (1, 6, 0))
            self.assertEqual(s.summary(rows[100]), (2, 6, 0))

    def test_timing_integrity(self):
        self.scan["quotes"][2]["quote"]["received"] += s.INTERVAL
        with self.assertRaises(ValueError):
            s.check_round(self.scan, 1)

    def test_plan_mismatch(self):
        plan = s.read(s.STUDY / "plan.json")
        plan["sizes"][0] = 10
        with self.assertRaises(ValueError):
            s.check_plan(plan)

    def test_every_cell_against_integer_cross_product(self):
        for size, cells in s.collect(s.STUDY).items():
            self.assertEqual(len(cells), 8)
            for c in cells:
                if "reason" in c:
                    continue
                n, d = int(c["n"]), int(c["d"])
                m, q = int(c["minimum"]), int(c["quote"])
                for bp in range(251):
                    target, state = s.classify(Fraction(n, d), q, m, bp)
                    required = n * (10000 - bp)
                    self.assertLess((target - 1) * d * 10000, required)
                    self.assertLessEqual(required, target * d * 10000)
                    self.assertEqual(state == "met", bp >= c["needed"])
                    self.assertEqual(state != "miss", q * d * 10000 >= required)
