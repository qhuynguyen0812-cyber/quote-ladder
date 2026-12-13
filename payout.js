// Both observations must independently cover the same bill and their own
// reference targets. Compare exact USDC base units throughout.
function billUnits(text) {
  const match = /^([0-9]{1,14})(?:\.([0-9]{1,6}))?$/.exec(text.trim());
  if (!match) return null;
  const units = BigInt(match[1]) * 1000000n + BigInt((match[2] || '').padEnd(6, '0'));
  return units > 0n && units < (1n << 64n) ? units : null;
}

function compareBill(scans, symbol, bill, budget) {
  if (scans.length !== 2 || typeof bill !== 'bigint' || bill <= 0n ||
      bill >= (1n << 64n) || !Number.isInteger(budget) || budget < 0 || budget > 500) {
    throw new RangeError('Expected two scans, a positive USDC amount and a limit in 0–500 bp');
  }
  // describe_scan rejects duplicate input sizes. Keep the union here so a
  // missing size is visible even when it appeared only in the second scan.
  const bySize = scans.map(scan => new Map(scan.rows
    .filter(row => row.symbol === symbol && row.inputUnits)
    .map(row => [row.inputUnits, row])));
  const sizes = [...new Set(bySize.flatMap(map => [...map.keys()]))];
  sizes.sort((a, b) => BigInt(a) < BigInt(b) ? -1 : BigInt(a) > BigInt(b) ? 1 : 0);
  const checks = sizes.map(key => {
    const pair = bySize.map(map => map.get(key));
    const size = (pair[0] || pair[1]).size;
    const missing = pair.flatMap((r, i) => r?.status === 'Quoted' ? [] : [i + 1]);
    if (missing.length) return {key, size, missing, pass: false};
    const floors = pair.map(r => BigInt(r.floorUnits));
    const lower = floors[0] < floors[1] ? floors[0] : floors[1];
    const at = floors[0] === floors[1] ? 'both' : floors[0] < floors[1] ? '1' : '2';
    // budgetNeeded is the Python scorer's exact ceiling, never the display gap.
    const needed = Math.max(0, ...pair.map(r => r.budgetNeeded));
    const margin = lower - bill;
    return {key, size, lower, at, needed, margin, pass: margin >= 0n && needed <= budget};
  });
  // The largest proceeds can come from a smaller order. Inspect every pair.
  const capacity = checks.reduce((best, row) =>
    !row.missing && row.needed <= budget && (!best || row.lower > best.lower) ? row : best, null);
  return {checks, smallest: checks.find(r => r.pass) || null, capacity};
}

if (typeof module !== 'undefined' && module.exports) module.exports = {billUnits, compareBill};
