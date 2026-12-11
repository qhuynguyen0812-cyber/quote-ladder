import copy
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from ladder import ASSETS, HERE, build, score, order_sizes

class RecordedQuotes(unittest.TestCase):
    def setUp(self):
        self.bundle=json.loads((HERE/'demo/evidence.json').read_text())
        self.sample=self.bundle['quotes'][0]
        self.quote=self.sample['quote']['body']['data']

    def verify(self):
        return score(self.bundle,self.sample)

    def test_reference_uses_both_dollar_prices(self):
        prices=self.bundle['prices']['body']
        prices['wrapped-solana']['usd']='60'
        prices['usd-coin']['usd']='0.96'
        row=self.verify()
        self.assertEqual(Decimal(row['ref']),Decimal('62.5'))

    def test_raw_minimum_and_signed_gap(self):
        row=self.verify()
        minimum=Decimal(self.quote['otherAmountThreshold'])/10**6
        self.assertEqual(Decimal(row['minimum']),minimum)
        gap=(1-minimum/Decimal(row['ref']))*10000
        self.assertEqual(Decimal(row['gap']),gap)
        self.assertGreaterEqual(row['budgetNeeded'],gap)
        self.assertLess(row['budgetNeeded']-gap,1)
        self.bundle['prices']['body']['wrapped-solana']['usd']='30'
        self.assertLess(Decimal(self.verify()['gap']),0)

    def test_stale_and_future_reference_and_age_boundary(self):
        t=self.sample['quote']['received']
        for age,expected in [(300,'Quoted'),(301,'Unavailable'),(-1,'Unavailable')]:
            with self.subTest(age=age):
                self.bundle['prices']['body']['wrapped-solana']['last_updated_at']=t-age
                self.assertEqual(self.verify()['status'],expected)

    def test_budget_immediately_above_and_at_exact_threshold(self):
        prices=self.bundle['prices']['body']
        prices['usd-coin']['usd']='0.99'
        self.assertEqual(self.sample['size'],'1')
        minimum=Decimal(self.quote['otherAmountThreshold']) / 10**6
        prices['wrapped-solana']['usd']=format(minimum,'f')
        self.assertEqual(self.verify()['budgetNeeded'],100)
        prices['wrapped-solana']['usd']=format(minimum,'.30f')+'1'
        self.assertEqual(self.verify()['budgetNeeded'],101)

    def test_zero_or_invalid_price(self):
        for v in ['0','-0.5','NaN','Infinity']:
            self.bundle['prices']['body']['usd-coin']['usd']=v
            self.assertEqual(self.verify()['status'],'Unavailable')

    def test_chain_and_mint_checks(self):
        for path,value in [
            (('chain','body','result'),'devnet'),
            (('mints','request','params',1,'commitment'),'processed'),
            (('mints','body','result','value',0,'owner'),'unexpected program'),
            (('mints','body','result','value',0,'data','parsed','info','decimals'),8),
            (('mapping','USDC','body','solana','contract_address'),'wrong mint')]:
            with self.subTest(path=path):
                d=copy.deepcopy(self.bundle);o=d
                for k in path[:-1]: o=o[k]
                o[path[-1]]=value
                self.assertEqual(score(d,self.sample)['status'],'Unavailable')

    def test_quote_binding(self):
        for key,value in [('swapType','BaseOut'),('inputMint','other'),('outputMint','other'),
                          ('inputAmount','1000001'),('actualInputAmount','5'),
                          ('slippageBps',75),('otherAmountThreshold','3'),('routePlan',[])]:
            with self.subTest(key=key):
                s=copy.deepcopy(self.sample);s['quote']['body']['data'][key]=value
                self.assertEqual(score(self.bundle,s)['status'],'Unavailable')

    def test_network_error_and_missing_route(self):
        self.sample['quote']['status']=429
        self.assertEqual(self.verify()['status'],'Unavailable')
        missing=[s for s in self.bundle['quotes'] if s['quote'].get('body',{}).get('success') is False]
        for s in missing:
            row=score(self.bundle,s)
            self.assertEqual(row['status'],'No quote')
            self.assertNotIn('minimum',row)
        self.assertTrue(missing)

    def test_market_comparison_matches_independent_integer_math(self):
        from fractions import Fraction
        for s in self.bundle['quotes']:
            row=score(self.bundle,s)
            if row['status']!='Quoted': continue
            prices=self.bundle['prices']['body']
            ref=Fraction(s['size'])*Fraction(str(prices[ASSETS[s['symbol']][0]]['usd']))/Fraction(str(prices['usd-coin']['usd']))
            minimum=Fraction(int(s['quote']['body']['data']['otherAmountThreshold']),10**6)
            exact=10000*(ref-minimum)/ref
            self.assertEqual(row['budgetNeeded'],-(-exact.numerator//exact.denominator))

    def test_replay_keeps_evidence_and_builds_offline_html(self):
        with tempfile.TemporaryDirectory() as folder:
            rows=build(self.bundle,Path(folder))
            self.assertEqual(len(rows),10)
            self.assertEqual(self.bundle,json.loads((Path(folder)/'evidence.json').read_text()))
            self.assertNotIn('__DATA__',(Path(folder)/'index.html').read_text(encoding='utf-8'))

    def test_paired_scan_preserves_each_observation(self):
        second=copy.deepcopy(self.bundle)
        candidate=second['quotes'][0]
        candidate['size']='1.000000000'
        candidate['quote']['body']={'success':False,'msg':'INSUFFICIENT_LIQUIDITY'}
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)
            build(self.bundle,dest,second)
            self.assertEqual(json.loads((dest/'comparison-evidence.json').read_text()),second)
            self.assertEqual(json.loads((dest/'evidence.json').read_text()),self.bundle)
            html=(dest/'index.html').read_text(encoding='utf-8')
            model=json.loads(html.split('<script id="data" type="application/json">')[1].split('</script>')[0])
            left,right=model['rows'][0],model['comparison']['rows'][0]
            self.assertEqual(left['status'],'Quoted')
            self.assertEqual(right['status'],'No quote')
            self.assertEqual(left['inputUnits'],right['inputUnits'])
            self.assertNotIn('budgetNeeded',right)


class OrderSizes(unittest.TestCase):
    def test_fractional_and_sorted(self):
        self.assertEqual(order_sizes(["WSOL=5,0.000000001"])["WSOL"],[Decimal("0.000000001"),5])

    def test_boundary(self):
        self.assertEqual(order_sizes(["JUP=18446744073709.551615"])["JUP"][0]*10**6,2**64-1)

    def test_fractional_units_at_large_magnitudes(self):
        for value in ["10000000000.00000000000000000001","18446744073.70955161500000000001"]:
            with self.subTest(value=value),self.assertRaises(ValueError):
                order_sizes(["WSOL="+value])
        self.assertEqual(order_sizes(["WSOL=18446744073.70955161500000000000"])["WSOL"][0],
                         Decimal("18446744073.709551615"))

    def test_reject_invalid_sizes(self):
        for arg in ["JUP=0.0000001","WSOL=-1","USDC=1","JUP=NaN","JUP=1e9","JUP=0",
                    "JUP=18446744073709.551616","WSOL=1,1.0","WSOL=1,2,3,4,5,6,7,8,9"]:
            with self.subTest(arg=arg),self.assertRaises(ValueError):
                order_sizes([arg])
