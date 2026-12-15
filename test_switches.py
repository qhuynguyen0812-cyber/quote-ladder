"""Check the sensitivity analysis against the raw archived responses."""
import csv
import io
import json
import unittest
from decimal import Decimal, ROUND_CEILING, localcontext
from itertools import product

import repeat
import stability
import switches


class PriceFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = [*switches.pairs(14, stability.collect(stability.STUDY)),
                       *switches.pairs(15, repeat.repeat_rows(repeat.REPEAT))]

    def test_all_pairs_against_decimal_and_raw_responses(self):
        def inputs(folder, scan, size):
            raw = json.loads((folder / f"{scan:02d}.json").read_bytes())
            prices = raw["prices"]["body"]
            w, u = prices["wrapped-solana"], prices["usd-coin"]
            if max(w["last_updated_at"], u["last_updated_at"]) > raw["prices"]["received"]:
                return None
            with localcontext() as ctx:
                ctx.prec = 90
                ref = Decimal(w["usd"]) * size / Decimal(u["usd"])
                floor = int((ref * 990000).to_integral_value(rounding=ROUND_CEILING))
            sample, = (q for q in raw["quotes"] if int(q["size"]) == size)
            minimum = int(sample["quote"]["body"]["data"]["outputAmount"]) * 995 // 1000
            return minimum, floor

        matrix = {}
        for day, folder in [(14, stability.STUDY), (15, repeat.REPEAT)]:
            for size, i in product([1, 100, 500, 750, 1000, 1250, 1500], range(1, 8)):
                x, y = (inputs(folder, k, size) for k in [i, i+1])
                key = (f"2026-12-{day}", size, i, i+1)
                if not x or not y:
                    matrix[key] = [None]*8 + ["gap"]
                    continue
                m, t = x
                n, u = y
                old = n >= t and n >= 57570000000
                new = n >= u and n >= 57570000000
                status = "same" if old == new else ("false pass" if old else "false miss")
                margins = [min(a - b, a - 57570000000) for b, a in product([t, u], [m, n])]
                matrix[key] = [m, n, t, u, *margins, status]
        self.assertEqual(len(self.records), 98)
        for item in self.records:
            values = list(item.values())
            self.assertEqual(values[4], 57570000000)
            self.assertEqual(matrix.pop(tuple(values[:4])), values[5:])
        self.assertFalse(matrix)

    def test_no_pair_bypasses_a_gap(self):
        data = stability.collect(stability.STUDY)
        data[1250][1] = {"reason": "missing"}
        rows = [r for r in switches.pairs(14, data) if r["wsol"] == 1250]
        self.assertEqual([r["first"] for r in rows if r["outcome"] == "gap"], [1, 2])
        data[1250].pop()
        with self.assertRaises(ValueError):
            list(switches.pairs(14, data))
        del data[1250]
        with self.assertRaises(ValueError):
            list(switches.pairs(14, data))

    def test_margins_to_the_micro_unit(self):
        for bill_delta, target_delta in product(range(-3, 4), repeat=2):
            minimum, target = 57570000000 + bill_delta, 57570000000 + target_delta
            margin = switches.margin(minimum, target)
            self.assertEqual(margin >= 0, bill_delta >= 0 and bill_delta >= target_delta)
            self.assertEqual(margin, min(bill_delta, bill_delta - target_delta))
        self.assertEqual(switches.signed(0), "0.000000")
        self.assertEqual(switches.signed(-1), "−0.000001")

    def test_two_mixed_checks_and_two_observed(self):
        errors = [r for r in self.records if r["outcome"] == "false pass"]
        self.assertEqual(len(errors), 1)
        row, = errors
        self.assertEqual((row["wsol"], row["first"], row["second"]), (1250, 7, 8))
        self.assertEqual([row[k] for k in ("prior", "old_reference", "old_minimum", "refreshed")],
                         [17268163, 10459380, -27406802, -34215585])
        self.assertEqual(sum(r["outcome"] == "false miss" for r in self.records), 4)
        self.assertEqual(sum(r["outcome"] == "gap" for r in self.records), 35)
        self.assertEqual(switches.render(self.records).count('class="result '), 20)

    def test_no_stale_summary_with_no_valid_pairs(self):
        html = switches.render([r for r in self.records if r["outcome"] == "gap"])
        self.assertIn("0 valid pairs", html)
        self.assertNotIn("<article ", html)

    def test_reproducible_artifacts(self):
        self.assertEqual(switches.render(self.records),
                         (repeat.REPEAT / "switches.html").read_text("utf-8"))
        contents = (repeat.REPEAT / "pairs.csv").read_text("utf-8")
        lines = list(csv.DictReader(io.StringIO(contents)))
        self.assertEqual(lines, [{k: "" if v is None else str(v) for k, v in r.items()}
                                 for r in self.records])
