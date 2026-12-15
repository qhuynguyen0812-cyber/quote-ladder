"""Offline sensitivity check. Pair adjacent scans within each day, never across gaps."""
import csv
from pathlib import Path

import repeat
import stability


def margin(minimum, target):
    return minimum - max(target, repeat.BILL)


def pairs(day, rows):
    if set(rows) != set(stability.SIZES):
        raise ValueError("Expected the full size grid")
    for size in stability.SIZES:
        cells = rows[size]
        if len(cells) != repeat.COUNT:
            raise ValueError("Incomplete scan grid")
        for scan, (left, right) in enumerate(zip(cells, cells[1:]), 1):
            a, b = repeat.numbers(left), repeat.numbers(right)
            row = dict(day_utc=f"2026-12-{day}", wsol=size, first=scan, second=scan+1,
                       bill=repeat.BILL, old_min=None, new_min=None, old_target=None,
                       new_target=None, prior=None, old_reference=None, old_minimum=None,
                       refreshed=None, outcome="gap")
            if a and b:
                m, t = a[:2]
                n, u = b[:2]
                frozen, fresh = margin(n, t), margin(n, u)
                result = "same"
                if (frozen >= 0) != (fresh >= 0):
                    result = "false pass" if frozen >= 0 else "false miss"
                row.update(old_min=m, new_min=n, old_target=t, new_target=u,
                           prior=margin(m, t), old_reference=frozen, old_minimum=margin(m, u),
                           refreshed=fresh, outcome=result)
            yield row


def signed(amount):
    return ("+" if amount > 0 else "") + repeat.format_units(amount)


def panel(row, number):
    day = int(row["day_utc"][-2:])
    size, i, j = row["wsol"], row["first"], row["second"]
    anchor = f"d{day}-{size}-{i:02d}"
    path = "../stability/" if day == 14 else ""
    title = f"{day} Dec · {size:,} WSOL · {i:02d} → {j:02d}"
    kind = row["outcome"].capitalize()
    if kind not in ("False pass", "False miss"):
        raise ValueError("Expected a changed decision")

    def card(name, key, newer_min, newer_target):
        minimum = row["new_min" if newer_min else "old_min"]
        target = row["new_target" if newer_target else "old_target"]
        value = row[key]
        verdict, cls = ("Pass", "pass") if value >= 0 else ("Miss", "miss")
        left, right = (j if newer_min else i), (j if newer_target else i)
        line = "Bill sets the floor" if target < repeat.BILL else (
            "Price sets the floor" if target > repeat.BILL else "Both thresholds equal")
        note = "Same scan" if left == right else "Mixed inputs"
        return f"""<section class="result {cls}" data-rule="{key}">
<div class="eyebrow">{note}</div>
<h3>{name}</h3>
<strong>{verdict} <span>{signed(value)}</span></strong>
<dl><dt>Min · {left:02d}</dt><dd>{repeat.format_units(minimum)}</dd>
<dt>Target · {right:02d}</dt><dd>{repeat.format_units(target)}</dd></dl>
<div class="floor">{line}</div></section>"""

    delta_min = row["new_min"] - row["old_min"]
    delta_target = row["new_target"] - row["old_target"]
    floor_change = max(row["new_target"], repeat.BILL) - max(row["old_target"], repeat.BILL)
    floor_note = (f' The bill limits the change in the required amount to {signed(floor_change)} USDC.'
                  if floor_change != delta_target else '')
    summary = ('The old target would have accepted the new minimum. The updated target rejects it.'
               if kind == "False pass" else
               'The old target would have rejected the new minimum. The updated target accepts it.')
    link = f'<a class="pick" href="#{anchor}" aria-label="Case {number}. {kind}. {title}"><span>{number}</span><div><b>{kind}</b> {title}</div></a>'
    body = f"""<article id="{anchor}" tabindex="-1" aria-labelledby="{anchor}-title">
<div class="topline"><div class="eyebrow">Case {number} · {kind} with the old reference</div>
<div class="sources"><a href="{path}{i:02d}.json">Scan {i:02d} ↗</a><a href="{path}{j:02d}.json">Scan {j:02d} ↗</a></div></div>
<h2 id="{anchor}-title">{title}</h2>
<p>{summary}</p>
<div class="primary">
{card("Keep the old target", "old_reference", True, False)}
{card("Refresh both inputs", "refreshed", True, True)}
</div>
<p class="shift">Minimum <b>{signed(delta_min)}</b> · Price target <b>{signed(delta_target)}</b> USDC.{floor_note}</p>
<details><summary>Hold the minimum at scan {i:02d} instead</summary>
<div class="primary">
{card("Earlier check", "prior", False, False)}
{card("Change only the target", "old_minimum", False, True)}
</div></details></article>"""
    return link, body


def render(records):
    usable = [r for r in records if r["outcome"] != "gap"]
    changed = [r for r in usable if r["outcome"] != "same"]
    changed.sort(key=lambda r: (r["outcome"] != "false pass", r["day_utc"], r["first"], r["wsol"]))
    panels = [panel(r, i) for i, r in enumerate(changed, 1)]
    passes = sum(r["outcome"] == "false pass" for r in changed)
    missing = len(records) - len(usable)
    facts = (f'<b>{len(changed)} of {len(usable)} valid pairs</b> gave a different answer. '
             f'That includes {passes} false pass{"es" if passes != 1 else ""} and {len(changed)-passes} false miss{"es" if len(changed)-passes != 1 else ""}. '
             f'Of {len(records)} scheduled pairs, {missing} had a gap and were excluded.')
    if not changed:
        facts = (f'No disagreement found in {len(usable)} valid pairs. '
                 f'We excluded {missing} of {len(records)} pairs.')
    template = (Path(__file__).parent / "switches.html").read_text("utf-8")
    return (template.replace("__FACTS__", facts)
            .replace("__MENU__", "".join(p[0] for p in panels))
            .replace("__PANELS__", "".join(p[1] for p in panels)))


def build():
    data = [*pairs(14, stability.collect(stability.STUDY)),
            *pairs(15, repeat.repeat_rows(repeat.REPEAT))]
    html = render(data)
    with (repeat.REPEAT / "pairs.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
    (repeat.REPEAT / "switches.html").write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
