"""Replay a frozen size choice on a second date. Offline, no signing or orders."""
from fractions import Fraction
from hashlib import sha256
from html import escape
from math import ceil
from pathlib import Path

import stability as original

ROOT = Path(__file__).resolve().parent
REPEAT = ROOT / "demo" / "repeat"
START = 1797330517
PLAN_HASH = "ced8bd79b9aea97ee61e6d1803b2ef8757b06a71402e785a44dd09933005701a"
BILL = 57570 * 1_000_000
COUNT = 8


def format_units(value):
    magnitude = abs(value)
    return ("−" if value < 0 else "") + f"{magnitude // 10**6:,}.{magnitude % 10**6:06d}"


def repeat_rows(folder):
    plan = folder / "plan.json"
    if sha256(plan.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != PLAN_HASH:
        raise ValueError("Follow-up plan changed")
    spec = original.read(plan)
    if (spec["sizes"] != original.SIZES or spec["interval"] != original.INTERVAL
            or spec["start"] != START or original.ROUNDS != spec["rounds"] or COUNT != original.ROUNDS
            or original.ladder.SLIPPAGE != spec["allowance_bp"]
            or original.datetime.fromisoformat(spec["as_of"]).timestamp() >= START):
        raise ValueError("Capture settings differ")
    rows = {s: [] for s in original.SIZES}
    for i in range(1, COUNT + 1):
        path = folder / f"{i:02d}.json"
        try:
            cases = original.check_round(original.read(path), i, start=START)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError):
            cases = {}
        for size, cells in rows.items():
            cells.append(cases.get(size, {"reason": "Missing or invalid sample"}))
    return rows


def select(rows):
    # A missing size could itself be the largest. Never silently substitute a smaller one.
    if set(rows) != set(original.SIZES) or any(len(seq) != COUNT for seq in rows.values()):
        raise ValueError("Original grid is incomplete")
    if any("reason" in c for seq in rows.values() for c in seq):
        raise ValueError("Cannot reproduce both original choices")
    return (max(s for s, seq in rows.items() if all(c["state"] == "met" for c in seq)),
            max(s for s, seq in rows.items() if seq[-1]["state"] == "met"))


def numbers(cell):
    if "reason" in cell:
        return None
    minimum = int(cell["minimum"])
    target = ceil(Fraction(int(cell["n"]) * 99, int(cell["d"]) * 100))
    if target != int(cell["target"]) or (minimum >= target) != (cell["state"] == "met"):
        raise ValueError("Inconsistent 100 bp check")
    return (minimum, target, minimum - target, minimum - BILL)


def totals(cells):
    usable = [pair for c in cells if (pair := numbers(c)) is not None]
    return (sum(v[2] >= 0 for v in usable), sum(v[3] >= 0 for v in usable),
            sum(min(v[2:]) >= 0 for v in usable), COUNT - len(usable))


def bounds(cells):
    """Conservative counts, with every missing outcome free to go either way."""
    if len(cells) != COUNT:
        raise ValueError("Expected one cell per scheduled check")
    price, bill, both, gaps = totals(cells)
    return tuple((n, n + gaps) for n in (price, bill, both))


def bound_view(rows, first, second):
    left, right = bounds(rows[first]), bounds(rows[second])
    parts = []
    labels = ("Price target", "Bill covered", "Both together")
    for name, a, b in zip(labels, left, right):
        if a[0] > b[1] or b[0] > a[1]:
            high, low, size = (a, b, first) if a[0] > b[1] else (b, a, second)
            lead = high[0] - low[1]
            verdict = f"{size:,} WSOL leads by at least {lead} " + ("scan" if lead == 1 else "scans")
        else:
            verdict = "No guaranteed lead"
        values = []
        for size, (floor, top) in ((first, a), (second, b)):
            bars = "".join(
                '<i class="hit"></i>' if i < floor else
                '<i class="unknown"></i>' if i < top else '<i></i>'
                for i in range(COUNT)
            )
            count = str(floor) if floor == top else f"{floor}–{top}"
            values.append(f'<div class="case"><span>{size:,} WSOL</span>'
                          f'<span class="blocks" aria-hidden="true">{bars}</span>'
                          f'<strong>{count} of {COUNT}</strong></div>')
        parts.append(f'<article><h3>{name}</h3>{"".join(values)}<p>{verdict}</p></article>')
    return "".join(parts)


def gap_label(c, url):
    if c.get("reason") == "Reference must be timestamped by price receipt":
        prices = original.read(url)["prices"]
        offsets = [(symbol, prices["body"][original.ladder.ASSETS[symbol][0]]["last_updated_at"] - prices["received"])
                   for symbol in ("WSOL", "USDC")]
        ahead = ", ".join(f"{t} +{d}s" for t, d in offsets if d > 0)
        return f"Gap · price timestamp later than receipt ({ahead})"
    return "Gap · " + escape(c["reason"])


def trace(cells, size):
    lines = []
    for i, c in enumerate(cells, 1):
        url = REPEAT / f"{i:02d}.json"
        values = numbers(c)
        link = f'<a href="{url.name}">Scan {i:02d}</a>' if url.exists() else f"Scan {i:02d}"
        if values is None:
            lines.append(f'<tr id="size-{size}-scan-{i:02d}"><th scope="row">{link}<small class="context">{size:,} WSOL · 15 Dec</small></th><td colspan="4">{gap_label(c, url)}</td></tr>')
            continue
        stamp = escape(c["time"])
        row = f'<tr id="size-{size}-scan-{i:02d}"><th scope="row">{link}<small class="context">{size:,} WSOL · 15 Dec · USDC</small><small>{stamp} UTC · age {c["age"]}s</small></th>'
        for k, (name, value) in enumerate(zip(("Minimum", "Price target", "Price margin", "Bill margin"), values)):
            flag = "" if k < 2 else ("negative" if value < 0 else "positive")
            sign = "+" if k >= 2 and value > 0 else ""
            row += f'<td class="{flag}" data-label="{name}">{sign}{format_units(value)}</td>'
        lines.append(row + "</tr>")
    return f"""<section class="trace" id="size-{size}">
<h2 id="size-{size}-title">{size:,} WSOL <span>· 15 Dec 2026</span></h2>
<table><caption>All amounts in USDC. A negative margin misses that test. Open a scan for the source data.</caption>
<thead><tr><th scope="col">Source</th><th scope="col">Minimum</th><th scope="col">Price target</th>
<th scope="col">Price margin</th><th scope="col">Bill margin</th></tr></thead>
<tbody>{''.join(lines)}</tbody></table></section>"""


def build():
    old = original.collect(original.STUDY)
    first, second = select(old)
    if (first, second) != (750, 1500):
        raise ValueError("Reference choices changed. Review the study before publishing.")
    new = repeat_rows(REPEAT)
    cards, rows, details = [], [], []
    for size in original.SIZES:
        cells = new[size]
        price, bill, both, gaps = totals(cells)
        count = totals(old[size])[0]
        data = [f"{count}/8", f"{price}/8", f"{bill}/8", f"{both}/8", str(gaps)]
        labels = ("14 Dec price", "15 Dec price", "15 Dec bill", "15 Dec both", "15 Dec gaps")
        tag = "picked" if size in (first, second) else ""
        row = f'<tr class="{tag}"><th scope="row"><a href="#size-{size}">{size:,} WSOL</a></th>'
        rows.append(row + "".join(f'<td data-label="{key}">{v}</td>' for key,v in zip(labels, data)) + "</tr>")
        if tag:
            method = "Met all eight targets" if size == first else "Met the last target"
            marks = []
            for c in cells:
                v = numbers(c)
                symbol = "?" if v is None else ("✓" if v[2] >= 0 else "×")
                marks.append(f'<i class="{"ok" if symbol == "✓" else "gap" if symbol == "?" else "miss"}">{symbol}</i>')
            cards.append(f"""<article><div class="tag">{method} on 14 Dec</div>
<h2>{size:,} WSOL</h2><p><strong>{price} met · {COUNT-gaps-price} missed</strong> · {gaps} gaps</p>
<div class="marks" aria-hidden="true">{''.join(marks)}</div>
<p>{COUNT-gaps} valid scans · Bill covered in {bill} · Both in {both}</p>
<a href="#size-{size}">Inspect {size:,} WSOL ↓</a></article>""")
        details.append(trace(cells, size))
        print(size, "price, bill, both, gaps:", price, bill, both, gaps)
    html = (ROOT / "repeat.html").read_text("utf-8")
    valid = [(s, i, v) for s in original.SIZES for i, c in enumerate(new[s], 1)
             if (v := numbers(c)) is not None]
    both_ok = [(s, i, v) for s, i, v in valid if min(v[2:]) >= 0]
    finding = f"{len(both_ok)} of {len(valid)} valid quotes met both tests."
    if len(both_ok) == 1:
        s, i, v = both_ok[0]
        finding += (f' <a href="#size-{s}-scan-{i:02d}">See {s:,} WSOL in scan {i:02d}</a>. '
                    f'The minimum cleared the price target by {format_units(v[2])} USDC. '
                    'This is a retrospective observation.')
    html = html.replace("__FINDING__", finding if valid else "No valid observations.")
    html = html.replace("__BOUNDS__", bound_view(new, first, second))
    for key, chunks in [("CARDS", cards), ("GRID", rows), ("TRACES", details)]:
        html = html.replace(f"__{key}__", "".join(chunks))
    (REPEAT / "index.html").write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
