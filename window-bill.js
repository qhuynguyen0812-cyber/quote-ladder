// Each size is one hypothetical sale repeated in eight different markets.
// The lowest cash amount and the strictest price limit can occur in different scans.
function windowCoverage(rows, bill, bp) {
  if (typeof bill !== 'bigint' || bill <= 0n || bill >= (1n << 64n) ||
      !Number.isInteger(bp) || bp < 0 || bp > 250) {
    throw new RangeError('Check the USDC amount and the 0–250 bp price limit');
  }
  const results = Object.entries(rows).map(([size, cells]) => {
    if (cells.length !== 8 || cells.some(c => c.reason !== undefined)) {
      return {size, complete: false};
    }
    let cashScan = 0, priceScan = 0;
    for (const [i, c] of cells.entries()) {
      if (BigInt(c.minimum) < BigInt(cells[cashScan].minimum)) cashScan = i;
      if (c.needed > cells[priceScan].needed) priceScan = i;
    }
    const minimum = BigInt(cells[cashScan].minimum);
    const needed = Math.max(0, cells[priceScan].needed);
    return {size, complete: true, cashScan, priceScan, minimum, needed,
            margin: minimum - bill, pass: minimum >= bill && needed <= bp};
  });
  results.sort((a, b) => Number(a.size) - Number(b.size));
  const smallest = results.find(r => r.pass) || null;
  const byPrice = results.filter(r => r.complete && r.needed <= bp);
  const capacity = byPrice.reduce((best, r) =>
    (!best || r.minimum > best.minimum) ? r : best, null);
  const firstLimit = results.filter(r => r.complete && r.minimum >= bill)
    .reduce((best, r) => (!best || r.needed < best.needed) ? r : best, null);
  return {results, smallest, capacity, firstLimit};
}

if (typeof module !== 'undefined' && module.exports) module.exports = {windowCoverage};
