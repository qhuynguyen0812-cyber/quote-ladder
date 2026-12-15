// Each size is one hypothetical sale repeated in eight different markets.
// The lowest cash amount and the strictest price limit can occur in different scans.
function windowCoverage(rows, bill, bp) {
  if (typeof bill !== 'bigint' || bill <= 0n || bill >= (1n << 64n) ||
      !Number.isInteger(bp) || bp < 0 || bp > 500) {
    throw new RangeError('Check the USDC amount and the 0–500 bp price limit');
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

// Only accept complete cell references or a limit with an optional size.
// Never serialize a payment, even when following an incoming URL.
function readWindow(query, rows) {
  const p = new URLSearchParams(query);
  const keys = ['bp','size','round'];
  if (!keys.some(k => p.has(k))) return null;
  const bp = p.get('bp'), size = p.get('size'), round = p.get('round');
  const base = {bp:100, size:'1000', scan:0};
  if (keys.some(k => p.getAll(k).length > 1) ||
      !/^(0|[1-9][0-9]{0,2})$/.test(bp || '') || Number(bp) > 500 ||
      (size !== null && !/^[1-9][0-9]{0,19}$/.test(size)) ||
      (round !== null && (!/^[1-8]$/.test(round) || !Object.hasOwn(rows, size)))) {
    return {...base, notice:'Invalid study link. Opened 1,000 WSOL in scan 01 at 100 bp.'};
  }
  const matched = Object.hasOwn(rows, size);
  return {bp:Number(bp), size:matched ? size : base.size, scan:round === null ? 0 : Number(round)-1,
          notice:!matched && size !== null ?
            'This study did not sample that size. Opened 1,000 WSOL at the requested '+bp+' bp.' : ''};
}

if (typeof module !== 'undefined' && module.exports) module.exports = {windowCoverage, readWindow};
