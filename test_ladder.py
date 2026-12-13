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

    def test_floor_is_exact_to_one_micro_usdc(self):
        observed=int(self.quote['otherAmountThreshold'])
        for shift in (-1,1):
            self.quote['otherAmountThreshold']=str(observed+shift)
            self.assertEqual(self.verify()['status'],'Unavailable')

    def test_amounts_are_whole_token_units_in_range(self):
        for name in ('inputAmount','actualInputAmount','outputAmount','otherAmountThreshold'):
            for value in (int(self.quote[name])+0.5, True, 2**64, '0', '-1', '1e9'):
                with self.subTest(field=name, value=value):
                    sample=copy.deepcopy(self.sample)
                    sample['quote']['body']['data'][name]=value
                    self.assertEqual(score(self.bundle,sample)['status'],'Unavailable')

    def test_request_and_response_must_refer_to_the_same_order(self):
        url=self.sample['quote']['url']
        for altered in (url.replace('amount=1000000000','amount=9'),url+'&amount=1000000000',
                        url.replace('Bps=50','Bps=20'),url.replace('raydium.io','example.org')):
            self.sample['quote']['url']=altered
            self.assertEqual(self.verify()['status'],'Unavailable')

    def test_malformed_route_is_not_evidence(self):
        self.quote['routePlan']=[None]
        self.assertEqual(self.verify()['status'],'Unavailable')

    def test_every_budget_for_both_scans_matches_the_cash_floor(self):
        from fractions import Fraction
        seen=0
        for bundle in (self.bundle,json.loads((HERE/'demo/comparison-evidence.json').read_text())):
            for sample in bundle['quotes']:
                row=score(bundle,sample)
                if sample['quote']['body'].get('success') is False:
                    self.assertNotIn('floorUnits',row)
                    continue
                self.assertEqual(row['status'],'Quoted')
                seen+=1
                prices=bundle['prices']['body']
                base=Fraction(str(prices[ASSETS[sample['symbol']][0]]['usd']))
                usdc=Fraction(str(prices['usd-coin']['usd']))
                reference=Fraction(sample['size'])*base*10**6/usdc
                self.assertEqual(reference,Fraction(int(row['refNumerator']),int(row['refDenominator'])))
                observed=int(sample['quote']['body']['data']['otherAmountThreshold'])
                self.assertEqual(int(row['floorUnits']),observed)
                for bp in range(501):
                    raw=reference*(10000-bp)/10000
                    required=-(-raw.numerator//raw.denominator)
                    self.assertEqual(observed>=required,bp>=row['budgetNeeded'])
        self.assertEqual(seen,16)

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


    def test_missing_or_fractional_update_cannot_change_a_decision(self):
        stamp=self.sample["quote"]["received"]
        for value in (stamp+0.25, stamp-0.5, None, True, str(stamp)):
            self.bundle["prices"]["body"]["wrapped-solana"]["last_updated_at"]=value
            self.assertEqual(self.verify()["status"],"Unavailable")

    def test_scan_rejects_ambiguous_sizes_even_with_different_spellings(self):
        clone=copy.deepcopy(self.sample)
        clone["size"]="1.000000000"
        self.bundle["quotes"].append(clone)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Duplicate order size"):
                build(self.bundle, Path(folder))
            self.assertFalse((Path(folder)/"index.html").exists())

    def test_bad_scan_time_cannot_break_the_generated_page(self):
        for bad in (None, True, -1, 10**16, 123.1):
            self.sample["quote"]["received"]=bad
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaisesRegex(ValueError, "Invalid scan timestamp"):
                    build(self.bundle, Path(folder))

    def test_invalid_start_time_only_excludes_that_row(self):
        self.sample["quote"]["started"]=self.sample["quote"]["received"]-0.5
        self.assertEqual(self.verify()["status"],"Unavailable")
        self.assertEqual(score(self.bundle,self.bundle["quotes"][1])["status"],"Quoted")

    def test_second_scan_margin_bridge_in_micro_usdc(self):
        from fractions import Fraction
        import math
        bundle=json.loads((HERE/"demo/comparison-evidence.json").read_text())
        sample=next(s for s in bundle["quotes"] if s["symbol"]=="WSOL" and s["size"]=="1000")
        row=score(bundle,sample)
        reference=Fraction(int(row["refNumerator"]),int(row["refDenominator"]))
        output=int(row["outputUnits"])
        minimum=int(row["floorUnits"])
        for bp in (100,108,109):
            target=math.ceil(reference*(10000-bp)/10000)
            margin=output-target
            change=minimum-output
            self.assertEqual(change,-283890219)
            self.assertEqual(margin+change,minimum-target)
            self.assertEqual(margin+change>=0,bp==109)
            if bp==100:
                self.assertEqual((margin,margin+change),(236879847,-47010372))

    def test_which_side_of_the_target_changes_in_the_two_scans(self):
        from fractions import Fraction
        second=json.loads((HERE/"demo/comparison-evidence.json").read_text())
        found=set()
        for bundle in (self.bundle,second):
            for sample in bundle["quotes"]:
                row=score(bundle,sample)
                if row["status"]!="Quoted":
                    self.assertNotIn("outputUnits",row)
                    continue
                raw=sample["quote"]["body"]["data"]
                self.assertEqual(row["outputUnits"],str(raw["outputAmount"]))
                ref=Fraction(int(row["refNumerator"]),int(row["refDenominator"]))
                for limit in range(501):
                    target=ref*(10000-limit)/10000
                    output=int(row["outputUnits"])
                    minimum=int(row["floorUnits"])
                    self.assertLessEqual(minimum,output)
                    self.assertEqual(minimum>=target,row["budgetNeeded"]<=limit)
                    found.add((minimum>=target,output>=target))
        self.assertEqual(found,{(False,False),(False,True),(True,True)})


    def test_no_lookahead_between_reference_and_quote(self):
        prices = self.bundle["prices"]
        published = prices["body"]["wrapped-solana"]
        quote = self.sample["quote"]
        quote["started"] = prices["received"] + 1
        for record, field, value in [
            (prices, "received", quote["started"] + 1),
            (prices, "started", prices["received"] + 1),
            (prices, "received", True),
            (published, "last_updated_at", prices["received"] + 1),
        ]:
            with self.subTest(field=field, value=value):
                original = record[field]
                record[field] = value
                self.assertEqual(self.verify()["status"], "Unavailable")
                record[field] = original
        self.assertEqual(self.verify()["status"], "Quoted")

    def test_reference_query_matches_source_assets_and_units(self):
        prices = self.bundle["prices"]
        url = prices["url"]
        for wrong in (url.replace("=usd", "=eur"), url + "&vs_currencies=usd",
                      url.replace("wrapped-solana", "solana"), url.replace("=true", "=false"),
                      url.replace("api.coingecko.com", "example.org"), None):
            with self.subTest(url=wrong):
                prices["url"] = wrong
                self.assertEqual(self.verify()["status"], "Unavailable")
        prices["url"] = url.replace("api.coingecko.com", "pro-api.coingecko.com")
        self.assertEqual(self.verify()["status"], "Quoted")

    def test_reference_receipt_is_reproducible_for_each_order(self):
        for filename in ("evidence.json", "comparison-evidence.json"):
            bundle = json.loads((HERE / "demo" / filename).read_bytes())
            prices = bundle["prices"]
            for sample in bundle["quotes"]:
                row = score(bundle, sample)
                if row["status"] != "Quoted":
                    self.assertNotIn("reference", row)
                    continue
                expected = {sym: prices["body"][ASSETS[sym][0]] for sym in (row["symbol"], "USDC")}
                self.assertEqual(row["reference"], expected)
                self.assertEqual(row["priceAt"], prices["received"])
                self.assertEqual(row["at"], sample["quote"]["received"])
                self.assertEqual(row["age"], max(row["at"]-x["last_updated_at"] for x in expected.values()))

    def test_incomplete_mint_evidence_never_passes(self):
        from ladder import describe_scan
        for value in (None, {}, {"context": None}, {"context": {"slot": True}}):
            self.bundle["mints"]["body"]["result"] = value
            scan = describe_scan(self.bundle)
            self.assertIsNone(scan["slot"])
            self.assertTrue(all(r["status"] == "Unavailable" for r in scan["rows"]))

    def test_finalized_slot_and_initialized_flag_are_required(self):
        actual = self.bundle["mints"]["body"]["result"]
        for slot in (None, False, 0, -1, 0.5, "480051154"):
            actual["context"]["slot"] = slot
            self.assertEqual(self.verify()["status"], "Unavailable")
        actual["context"]["slot"] = 480051154
        actual["value"][0]["data"]["parsed"]["info"]["isInitialized"] = "false"
        self.assertEqual(self.verify()["status"], "Unavailable")

    def test_corrupt_route_or_size_excludes_only_that_order(self):
        from ladder import describe_scan
        hop = self.quote["routePlan"][0]
        for record, key, bad in [(hop, "poolId", "?"), (hop, "poolId", {}),
                                 (hop, "poolId", "1"*44), (self.sample, "size", True),
                                 (self.sample, "size", "1e900000")]:
            original = record[key]
            record[key] = bad
            rows = describe_scan(self.bundle)["rows"]
            self.assertEqual(rows[0]["status"], "Unavailable")
            self.assertEqual(rows[1]["status"], "Quoted")
            record[key] = original

    def test_bad_or_missing_sample_fails_before_writing_output(self):
        from ladder import describe_scan
        for invalid in (None, {}, {"symbol":"WSOL", "size":"1"}, {"symbol":"USD","size":"1","quote":{}}):
            self.bundle["quotes"][0] = invalid
            with self.assertRaisesRegex(ValueError, "Invalid sample"):
                describe_scan(self.bundle)

    def test_unavailable_prices_have_no_link_or_computed_budget(self):
        from ladder import describe_scan
        for missing in ({}, {"status":429}, None, {"url":"https://example.org", "status":200}):
            self.bundle["prices"] = missing
            scan = describe_scan(self.bundle)
            self.assertIsNone(scan["priceUrl"])
            self.assertFalse(any("budgetNeeded" in r for r in scan["rows"]))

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
