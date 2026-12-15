import json
import shutil
import tempfile
import unittest
from decimal import Decimal, ROUND_CEILING, localcontext
from pathlib import Path

import repeat
import stability


class Repetition(unittest.TestCase):
    def test_frozen_choice(self):
        observations = stability.collect(stability.STUDY)
        self.assertEqual(repeat.select(observations), (750, 1500))
        observations[1500][2] = {"reason": "Gap"}
        with self.assertRaises(ValueError):
            repeat.select(observations)

    def test_margins_against_raw_decimal_calculation(self):
        with localcontext() as ctx:
            ctx.prec = 74
            for folder, rows in [(stability.STUDY, stability.collect(stability.STUDY)),
                                 (repeat.REPEAT, repeat.repeat_rows(repeat.REPEAT))]:
                for scan in range(8):
                    path = folder / f"{scan+1:02d}.json"
                    raw = json.loads(path.read_bytes())
                    rates = raw["prices"]["body"]
                    for size, values in rows.items():
                        cell = values[scan]
                        quote = next(o for o in raw["quotes"] if o["size"] == str(size))
                        data = quote["quote"]["body"]["data"]
                        target = (Decimal(rates["wrapped-solana"]["usd"]) * size * 990000 /
                                  Decimal(rates["usd-coin"]["usd"])).to_integral_value(rounding=ROUND_CEILING)
                        minimum = int(data["outputAmount"]) * 995 // 1000
                        self.assertEqual(int(data["otherAmountThreshold"]), minimum)
                        received = raw["prices"]["received"]
                        if any(rates[coin]["last_updated_at"] > received for coin in ("wrapped-solana", "usd-coin")):
                            self.assertEqual(cell["reason"], "Reference must be timestamped by price receipt")
                            self.assertIsNone(repeat.numbers(cell))
                            self.assertIn("later than receipt", repeat.gap_label(cell, path))
                            continue
                        self.assertEqual(repeat.numbers(cell),
                                         (minimum, int(target), minimum-int(target), minimum-57570000000))

    def test_gaps_do_not_substitute_other_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            shutil.copyfile(repeat.REPEAT / "plan.json", dest / "plan.json")
            wrong = stability.STUDY / "01.json"
            shutil.copyfile(wrong, dest / "01.json")
            (dest / "02.json").write_bytes(b"{")
            rows = repeat.repeat_rows(dest)
            for seq in rows.values():
                self.assertEqual(repeat.totals(seq), (0, 0, 0, 8))
            (dest / "plan.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                repeat.repeat_rows(dest)

    def test_edge_units(self):
        # A nonintegral reference rounds up to exactly the bill.
        cell = dict(n=str((repeat.BILL * 100) - 1), d="99", target=str(repeat.BILL),
                    minimum=str(repeat.BILL), state="met")
        self.assertEqual(repeat.numbers(cell)[2:], (0, 0))
        cell.update(minimum=str(repeat.BILL - 1), state="quote")
        self.assertEqual(repeat.numbers(cell)[2:], (-1, -1))
        cell.update(state="met")
        with self.assertRaises(ValueError):
            repeat.numbers(cell)
        self.assertEqual(repeat.format_units(-1), "−0.000001")

    def test_stale_and_malformed_quote(self):
        sample = stability.read(repeat.REPEAT / "01.json")
        prices = sample["prices"]["body"]
        prices["wrapped-solana"]["last_updated_at"] -= 600
        stale = stability.check_round(sample, 1, start=repeat.START)
        self.assertTrue(all("reason" in c for c in stale.values()))
        sample = stability.read(repeat.REPEAT / "01.json")
        sample["quotes"][0]["quote"]["body"]["data"]["otherAmountThreshold"] = "0"
        cases = stability.check_round(sample, 1, start=repeat.START)
        self.assertIn("reason", cases[1])
        self.assertNotIn("reason", cases[750])


class MissingOutcomes(unittest.TestCase):
    def test_every_completion_of_the_frozen_pair(self):
        from itertools import product
        rows = repeat.repeat_rows(repeat.REPEAT)
        a, b = (repeat.bounds(rows[s]) for s in (750, 1500))
        self.assertEqual(a, ((5, 8), (0, 3), (0, 3)))
        self.assertEqual(b, ((0, 3), (5, 8), (0, 3)))
        for metric, (lo, hi) in enumerate(((2, 8), (-8, -2), (-3, 3))):
            def observed(size):
                checks = []
                for cell in rows[size]:
                    if "reason" in cell:
                        checks.append(None)
                    else:
                        minimum = int(cell["minimum"])
                        price = minimum >= int(cell["target"])
                        bill = minimum >= 57570000000
                        checks.append((price, bill, price and bill)[metric])
                return checks
            x, y = observed(750), observed(1500)
            differences = set()
            for assignment in product((0, 1), repeat=x.count(None)+y.count(None)):
                bits = iter(assignment)
                def score(seq):
                    return sum(next(bits) if item is None else item for item in seq)
                differences.add(score(x)-score(y))
            self.assertEqual(differences, set(range(lo, hi+1)))

    def test_no_gaps_and_only_gaps(self):
        unavailable = [{"reason": "gap"}]*8
        self.assertEqual(repeat.bounds(unavailable), ((0, 8),)*3)
        known = stability.collect(stability.STUDY)[750]
        self.assertTrue(all(lo == hi for lo, hi in repeat.bounds(known)))
        with self.assertRaises(ValueError):
            repeat.bounds(unavailable[:7])

    def test_touching_ranges_have_no_leader(self):
        ok = dict(n='100',d='99',minimum=str(repeat.BILL),target='1',state='met')
        fail = dict(n='100',d='99',minimum='0',target='1',state='quote')
        gap = {"reason":"empty"}
        grid = {750:[ok]*4+[gap]*4,1500:[fail]*4+[gap]*4}
        html = repeat.bound_view(grid,750,1500)
        self.assertEqual(html.count("No guaranteed lead"),3)
        self.assertNotIn('leads by', html)
        self.assertNotIn('class="hit"',repeat.bound_view({750:[gap]*8,1500:[gap]*8},750,1500))
