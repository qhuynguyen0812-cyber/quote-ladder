const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {billUnits} = require('./payout.js');
const {windowCoverage,readWindow,nextScan} = require('./window-bill.js');
const page = fs.readFileSync(path.join(__dirname,'demo/stability/index.html'), 'utf8');
const rows = JSON.parse(page.split('<script type="application/json" id="data">')[1].split('</script>')[0]);
const evaluate = (text, bp) => windowCoverage(rows, billUnits(text), bp);

test('browser runs the same USDC parser and window calculation as these tests', () => {
  for (const file of ['payout.js', 'window-bill.js']) {
    assert.ok(page.includes(fs.readFileSync(path.join(__dirname, file),'utf8')));
  }
});

test('the lowest amount and strictest price come from different observations', () => {
  const at105 = evaluate('57570',105);
  const r = at105.capacity;
  assert.equal(r.size,'1000');
  assert.equal(r.priceScan,0);
  assert.equal(r.cashScan,2);
  assert.equal(r.margin,-7717734n);
  assert.equal(at105.smallest,null);
  assert.equal(at105.firstLimit.needed,112);
  assert.equal(evaluate('57570',111).smallest,null);
  assert.equal(evaluate('57570',112).smallest.size,'1250');
  assert.equal(evaluate('57562.282266',105).smallest.size,'1000');
  assert.equal(evaluate('57562.282267',105).smallest,null);
  assert.equal(evaluate('57562.282266',104).smallest,null);
});

test('a gap never counts as a clearance, even when seven samples pass', () => {
  for (let j=0; j<8; j++) {
    const partial = structuredClone(rows);
    partial['1000'][j] = {reason:'No quote'};
    const answer = windowCoverage(partial,billUnits('50000'),105);
    assert.equal(answer.smallest,null);
    assert.equal(answer.capacity.size,'750');
    assert.equal(answer.firstLimit.size,'1250');
  }
  const missing = windowCoverage({'1':rows['1'].slice(1)},1n,250);
  assert.equal(missing.capacity,null);
  assert.equal(missing.firstLimit,null);
  assert.equal(missing.smallest,null);
});

test('a smaller sample may offer more cash, and the first qualifying limit can tie', () => {
  const eight = v => Array.from({length:8},()=>({minimum:v,needed:7}));
  const data = {'100':eight('9007199254740993'), '500':eight('9007199254740992')};
  const result = windowCoverage(data,9007199254740992n,7);
  assert.equal(result.smallest.size,'100');
  assert.equal(result.capacity.size,'100');
  assert.equal(result.firstLimit.size,'100');
  assert.equal(result.capacity.margin,1n);
  assert.equal(result.capacity.cashScan,0);
});

test('reject out-of-range inputs without suggesting a trade', () => {
  for (const bad of [null, 0n, 1, -1n, 2n**64n]) assert.throws(()=>windowCoverage(rows,bad,100),RangeError);
  for (const bp of [0.5,-1,501,NaN]) assert.throws(()=>windowCoverage(rows,1n,bp),RangeError);
  assert.equal(windowCoverage(rows,2n**64n-1n,250).firstLimit,null);
});

test('all price settings and cash boundaries agree with integer cross products on all 56 samples', () => {
  const sizes = Object.keys(rows);
  assert.equal(sizes.length,7);
  const bills = new Set();
  for (const size of sizes) {
    assert.equal(rows[size].length,8);
    for (const c of rows[size]) {
      const m = BigInt(c.minimum);
      bills.add(m); bills.add(m+1n);
    }
  }
  for (let bp=0; bp<=500; bp++) {
    const valid = sizes.filter(s=>rows[s].every(c=>
      BigInt(c.minimum)*BigInt(c.d)*10000n >= BigInt(c.n)*BigInt(10000-bp)));
    const maxima = valid.map(s=>rows[s].map(c=>BigInt(c.minimum)).reduce((a,b)=>a<b?a:b));
    const capacity = maxima.reduce((a,b)=>a>b?a:b,0n);
    for (const bill of bills) {
      const got = windowCoverage(rows,bill,bp);
      const match = valid.find(s=>rows[s].every(c=>BigInt(c.minimum)>=bill));
      assert.equal(got.smallest?.size,match);
      assert.equal(got.capacity?.minimum ?? 0n,capacity);
      assert.equal(Boolean(match),!!got.firstLimit && got.firstLimit.needed<=bp);
    }
  }
});

test('every size, scan and whole-bp limit opens the specified observation', () => {
  for (const size of Object.keys(rows)) for (let scan=0;scan<8;scan++) {
    for (let bp=0;bp<=500;bp++) {
      const actual=readWindow('?size='+size+'&bp='+bp+'&round='+(scan+1),rows);
      assert.deepEqual(actual,{size,scan,bp,notice:''});
    }
  }
});

test('a grid link can only name a real cell, and never sets a private bill', () => {
  for (const bad of ['size=750','bp=010','bp=501','bp=20&bp=20','bp=0&round=1',
    'bp=0&size=1000&round=0','bp=1&size=1000&round=9','bp=10&size=17&round=5',
    'bp=3&size=1000&size=1','bp=5&size=toString','bp=1&size=1&round=2&round=4']) {
    assert.match(readWindow(bad,rows).notice,/Invalid/);
  }
  assert.equal(readWindow('',rows),null);
  assert.deepEqual(readWindow('?bp=333&bill=500',rows),{size:'1000',scan:0,bp:333,notice:''});
  const missing=readWindow('bp=77&size=10000',rows);
  assert.match(missing.notice,/did not sample/);
  assert.equal(missing.bp,77);
  assert.equal(missing.size,'1000');
});

test('100 bp replay reports both reversals, down to one micro-USDC', () => {
  const pairs=nextScan(rows,100);
  assert.deepEqual(pairs.map(p=>p.size),['750','1500','1250','1500','1500','1000','1000']);
  const lost=pairs.filter(p=>p.state==='lost');
  assert.deepEqual(lost.map(p=>p.i),[1,4]);
  assert.deepEqual(lost.map(p=>{
    const c=rows[p.size][p.i+1];
    return BigInt(c.minimum)-BigInt(c.target);
  }),[-30523813n,-116685363n]);
});

test('all 3,507 choices and outcomes agree with exact, independent price comparisons', () => {
  for (let bp=0;bp<=500;bp++) {
    const ok = c => BigInt(c.minimum)*BigInt(c.d)*10000n >= BigInt(c.n)*BigInt(10000-bp);
    const result=nextScan(rows,bp);
    assert.equal(result.length,7);
    for (let i=0;i<7;i++) {
      const size=Math.max(0,...Object.keys(rows).filter(s=>ok(rows[s][i])).map(Number));
      const expected=size===0 ? {i,state:'none'} :
        {i,size:String(size),state:ok(rows[size][i+1])?'held':'lost'};
      assert.deepEqual(result[i],expected);
    }
  }
});

test('unavailable quotes break a pair without replacing the choice or bridging a gap', () => {
  const data=structuredClone(rows);
  data['1500'][2]={reason:'No quote'};
  const replay=nextScan(data,100);
  assert.deepEqual(replay[1],{i:1,size:'1500',state:'gap'});
  assert.deepEqual(replay[2],{i:2,state:'gap'});
  assert.deepEqual(replay.slice(3),nextScan(rows,100).slice(3));
  data['1'][2]={reason:'No quote'};
  data['1500'][2]=rows['1500'][2];
  assert.equal(nextScan(data,100)[1].state,'lost');
  assert.equal(nextScan(data,100)[2].state,'gap');
  assert.ok(nextScan(rows,0).every(p=>p.state==='none'));
  for (const bp of [NaN,0.1,-1,501,'100']) assert.throws(()=>nextScan(rows,bp),RangeError);
});

test('later quotes cannot change an earlier choice even if all future sizes fail', () => {
  for(let i=0;i<7;i++){
    const changed=structuredClone(rows);
    for(const cells of Object.values(changed)) {
      for(let j=i+1;j<8;j++) cells[j].needed=501;
    }
    const pair=nextScan(changed,100)[i];
    assert.equal(pair.size,nextScan(rows,100)[i].size);
    assert.equal(pair.state,'lost');
  }
});
