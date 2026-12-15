"""Recompute the fixed Quote Ladder window offline. Inputs are archived observations."""
import json
from datetime import datetime, timezone
from fractions import Fraction
from html import escape
from pathlib import Path
from math import ceil
from urllib.parse import urlsplit

import ladder

ROOT = Path(__file__).resolve().parent
STUDY = ROOT / "demo" / "stability"
SIZES = [1, 100, 500, 750, 1000, 1250, 1500]
ROUNDS = 8
INTERVAL = 150
START = 1797228326


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%H:%M:%S")


def read(path):
    return json.loads(path.read_bytes())


def check_plan(plan):
    expected = dict(version=1, sizes=SIZES, order="WSOL to USDC", venue="Raydium",
                    allowance_bp=50, rounds=ROUNDS, interval=INTERVAL, start=START,
                    reference="CoinGecko WSOL USD divided by USDC USD",
                    head="b1eff55adc247ba20182e3d2d6b103a4bf7817f5")
    if (any(plan.get(k) != v for k, v in expected.items())
            or datetime.fromisoformat(plan["as_of"]).timestamp() >= START
            or "At 100 bp" not in plan["rule"] or ladder.SLIPPAGE != 50):
        raise ValueError("Observation plan mismatch")


def classify(ref, expected, minimum, bp=100):
    target = ceil(ref * (10000 - bp) / 10000)
    state = "met" if minimum >= target else ("quote" if expected >= target else "miss")
    return target, state


def observation(bundle, size, sample):
    row = ladder.score(bundle, sample)
    if row["status"] != "Quoted":
        return {"reason": row.get("reason", row["status"])}
    prices = bundle["prices"]["body"]
    ref = (size * 10**6 * Fraction(str(prices["wrapped-solana"]["usd"]))
           / Fraction(str(prices["usd-coin"]["usd"])))
    if ref != Fraction(int(row["refNumerator"]), int(row["refDenominator"])):
        raise ValueError("Reference mismatch")
    target, state = classify(ref, int(row["outputUnits"]), int(row["floorUnits"]))
    limit = ceil(10000 * (1 - int(row["floorUnits"]) / ref))
    if limit != row["budgetNeeded"] or (limit <= 100) != (state == "met"):
        raise ValueError("Limit mismatch")
    return dict(n=str(ref.numerator), d=str(ref.denominator), quote=row["outputUnits"],
                minimum=row["floorUnits"], needed=limit, target=str(target), state=state,
                time=utc(row["at"]), age=row["age"], slot=ladder.valid_slot(bundle))


def check_round(bundle, number, *, start=START):
    due = start + (number - 1) * INTERVAL
    if bundle.get("version") != 1 or type(bundle.get("quotes")) is not list:
        raise ValueError("Malformed scan")
    chain, mints = bundle["chain"], bundle["mints"]
    if (chain["url"] != ladder.RPC or mints["url"] != ladder.RPC
            or chain["request"]["method"] != "getGenesisHash"
            or mints["request"]["params"][0] != [v[1] for v in ladder.ASSETS.values()]):
        raise ValueError("Different network request")
    if not due <= chain["started"] <= due + 35:
        raise ValueError("Outside scheduled start window")
    for symbol in ("WSOL", "USDC"):
        url = bundle["mapping"][symbol]["url"]
        if urlsplit(url)._replace(query="").geturl() != ladder.CG + "/coins/" + ladder.ASSETS[symbol][0]:
            raise ValueError("Unexpected mapping source")
    previous = due
    for record in [chain, mints, *bundle["mapping"].values(), bundle["prices"]]:
        if not previous <= record["started"] <= record["received"] < due + INTERVAL:
            raise ValueError("Inconsistent source timing")
        previous = record["received"]
    result = {}
    for sample in bundle["quotes"]:
        key = sample["size"]
        if sample["symbol"] != "WSOL" or key not in map(str, SIZES) or int(key) in result:
            raise ValueError("Unexpected or repeated size")
        q = sample["quote"]
        if not previous <= q["started"] <= q["received"] < due + INTERVAL:
            raise ValueError("Quote outside window")
        result[int(key)] = observation(bundle, int(key), sample)
    return result


def collect(folder):
    check_plan(read(folder / "plan.json"))
    rows = {size: [] for size in SIZES}
    for number in range(1, ROUNDS + 1):
        path = folder / f"{number:02d}.json"
        if not path.is_file():
            data = {}
        else:
            try:
                data = check_round(read(path), number)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError):
                data = {size: {"reason": "Invalid scan"} for size in SIZES}
        for size in SIZES:
            rows[size].append(data.get(size, {"reason": "Missing sample"}))
    return rows


def summary(cells):
    passing = [None if "reason" in cell else cell["state"] == "met" for cell in cells]
    flips = sum(a != b for a, b in zip(passing, passing[1:]) if None not in (a, b))
    return passing.count(True), passing.count(None), flips


def build(folder=STUDY):
    rows = collect(folder)
    table = []
    for size, cells in rows.items():
        count, gaps, flips = summary(cells)
        print(f"{size:4} WSOL   {count}/{ROUNDS} met   {gaps} gaps   {flips} changes")
        table.append(f'<tr><th scope="row">{size:,}</th>')
        for cell in cells:
            state = cell.get("state", "gap")
            desc = {"met": "Met", "quote": "Quote only", "miss": "Below", "gap": "Unavailable"}[state]
            table.append(f'<td class="{state}">{escape(str(cell.get("needed", "–")))} {desc}</td>')
        table.append(f"<td>{count}/{ROUNDS}</td></tr>")
    template = (ROOT / "stability.html").read_text("utf-8")
    data = json.dumps(rows, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    page = template.replace("__TABLE__", "".join(table)).replace("__SCANS__", data)
    for name in ("payout", "window-bill"):
        script = (ROOT / (name + ".js")).read_text("utf-8")
        page = page.replace("__" + name.upper().replace("-", "_") + "_JS__", script)
    (folder / "index.html").write_text(page, encoding="utf-8", newline="\n")
    return rows


if __name__ == "__main__":
    build()
