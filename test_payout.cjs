const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {billUnits, compareBill} = require('./payout.js');
const html = fs.readFileSync(path.join(__dirname, 'demo/index.html'), 'utf8');
const first = JSON.parse(html.split('<script id="data" type="application/json">')[1].split('</script>')[0]);
const scans = [first, first.comparison];
const plan = (amount, bp, symbol = 'WSOL') => compareBill(scans, symbol, billUnits(amount), bp);

test('the offline demo uses exactly the decision code under test', () => {
  assert.ok(html.includes(fs.readFileSync(path.join(__dirname, 'payout.js'), 'utf8')));
});
test('USDC from a decimal string without binary floating point', () => {
  assert.equal(billUnits(' 0.000001 '), 1n);
  assert.equal(billUnits('005.9'), 5900000n);
  assert.equal(billUnits('18446744073709.551615'), (1n << 64n) - 1n);
  for (const invalid of ['0', '', '0.000000', '-1', '1e4', '5.', '.2', '1,000', '1.0000001', '18446744073709.551616']) {
    assert.equal(billUnits(invalid), null);
  }
});
test('a price limit cannot change a recorded minimum', () => {
  for (const bp of [109, 500]) {
    const {checks, smallest} = plan('56500', bp);
    assert.equal(smallest, null);
    assert.equal(checks[3].margin, -5846512n);
    assert.equal(checks[3].needed, 109);
    assert.equal(checks[4].needed, 970);
  }
});
test('equality counts on both limits and one unit over fails', () => {
  assert.equal(plan('56494.153488', 108).smallest, null);
  assert.equal(plan('56494.153488', 109).smallest.size, '1000');
  assert.equal(plan('56494.153489', 109).smallest, null);
  assert.equal(plan('56490', 109).smallest.margin, 4153488n);
});
test('gaps in the JUP ladder stay unknown', () => {
  const p = plan('190', 96, 'JUP');
  assert.equal(p.smallest.size, '1000');
  assert.deepEqual(p.checks.slice(-2).map(x => x.missing), [[1,2],[1,2]]);
  assert.equal(plan('1900', 500, 'JUP').smallest, null);
});
test('order by exact quantity even beyond Number precision, allow nonmonotone ladders', () => {
  const r = (key, floor, gap) => ({symbol:'JUP', size:key, inputUnits:key, status:'Quoted', floorUnits:floor, budgetNeeded:gap});
  const a = r('9007199254740993','5',20), b = r('9007199254740992','10',-10);
  const left = {rows:[a,b,r('2','90',55)]}, right = {rows:[r('3','50',22),b,a]};
  const p = compareBill([left,right],'JUP',4n,40);
  assert.equal(p.smallest.key,b.inputUnits);
  assert.equal(p.smallest.needed,0);
  assert.equal(p.smallest.at,'both');
  assert.equal(p.capacity.key,b.inputUnits);
  assert.equal(p.capacity.lower,10n);
  assert.deepEqual(p.checks.slice(0,2).map(r=>r.missing),[[2],[1]]);
});
test('capacity uses only matched pairs within the price limit', () => {
  assert.equal(plan('56000',63).capacity,null);
  assert.equal(plan('56500',108).capacity.lower,5672529882n);
  assert.equal(plan('56500',109).capacity.lower,56494153488n);
  assert.equal(plan('56500',500).capacity.margin,-5846512n);
  assert.equal(plan('1900',500,'JUP').capacity.lower,1890538545n);
});
test('reject impossible inputs and exclude observations lacking quotes', () => {
  for (const bp of [-1, 501, 0.5, NaN]) assert.throws(()=>plan('1',bp),RangeError);
  assert.throws(()=>compareBill([first],'JUP',1n,10),RangeError);
  assert.throws(()=>compareBill(scans,'JUP',0n,10),RangeError);
  assert.equal(compareBill([first,{rows:[]}],'WSOL',1n,500).smallest,null);
});
test('all 501 slider settings agree with exact integer thresholds at every recorded cash boundary', () => {
  const meets = (r, amount, bp) => r.status === 'Quoted' && BigInt(r.floorUnits) >= amount &&
    BigInt(r.floorUnits)*BigInt(r.refDenominator)*10000n >= BigInt(r.refNumerator)*BigInt(10000-bp);
  for (const symbol of ['WSOL','JUP']) {
    const rows = first.rows.filter(r=>r.symbol===symbol);
    const peer = r => scans[1].rows.find(t=>t.symbol===symbol && t.inputUnits===r.inputUnits);
    for (const row of rows.filter(r=>r.status==='Quoted')) {
      for (const record of [row,peer(row)]) {
        for (const step of [-1n,0n,1n]) {
          const amount=BigInt(record.floorUnits)+step;
          for (let bp=0;bp<=500;bp++) {
            const result=compareBill(scans,symbol,amount,bp);
            const valid=rows.filter(r=>meets(r,amount,bp) && meets(peer(r),amount,bp));
            assert.deepEqual(result.checks.filter(r=>r.pass).map(r=>r.key),valid.map(r=>r.inputUnits));
            assert.equal(result.smallest?.key,valid[0]?.inputUnits);
            const floors=rows.filter(r=>meets(r,0n,bp) && meets(peer(r),0n,bp))
              .map(r=>[BigInt(r.floorUnits), BigInt(peer(r).floorUnits)].reduce((a,b)=>a<b?a:b));
            const highest=floors.reduce((a,b)=>a===null||a<b?b:a,null);
            assert.equal(result.capacity?.lower??null,highest);
          }
        }
      }
    }
  }
});
