# Quote Ladder

A Solana treasury has an order size and a maximum tolerable shortfall. At which sampled sizes did Raydium’s minimum meet the treasury’s target? Quote Ladder compares the quoted minimum USDC for five sale sizes against the same CoinGecko cross-rate. The slider changes the treasury's risk budget while the venue quotes stay fixed.

[Open the interactive demo](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/) · [Inspect the source observations](demo/evidence.json)

**[What changed between scans?](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/#comparison)** With the same 100 bp limit, the largest WSOL sample within budget fell from **1,000 to 100 WSOL**. Move the limit to see when the two scans agree. Both are recorded quotes. They show how a decision changes with market data and cannot predict the price of a future fill.

## What if only the venue quote updates?

[Try a one-scan delay](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/repeat/switches.html). A treasury can refresh the minimum it would receive but still compare it with an old price. In the 15 Dec recording, **1,250 WSOL went from a pass in scan 07 to a miss in scan 08**. Holding the earlier CoinGecko target would conceal the change.

| Margin above the higher of the price target and the 57,570 USDC bill | 07 target | 08 target |
| --- | ---: | ---: |
| [07 minimum](demo/repeat/07.json) | +17.268163 | −27.406802 |
| [08 minimum](demo/repeat/08.json) | +10.459380 | −34.215585 |

Only the diagonal uses matching inputs. The minimum fell by 6.808783 USDC while the required price target rose by 44.674965 USDC. Updating just the target would have caught the miss even with the previous minimum.

Across both recordings there were 98 adjacent, same-size comparisons. We excluded 35 pairs that touched an invalid scan. In the other 63 pairs, reusing the previous target with the current minimum gave one false pass and four false misses relative to updating both. These are overlapping pairs in a retrospective stress test. The mismatch was simulated. No feed failure or execution is implied.

[Download the full comparison](demo/repeat/pairs.csv) in micro-USDC. Run `python switches.py` to regenerate the CSV and interactive page offline, then `python -m unittest test_switches` to check every pair against the underlying prices and outputs. The two frozen choices below are unchanged.

## Did the same choice work the next day?

[Check two days side by side](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/repeat/index.html). At 100 bp, the largest size that met all eight price targets on 14 Dec was **750 WSOL**. Looking only at the final scan gave **1,500 WSOL**. We fixed these two rules before a second run on 15 Dec. Both use the largest qualifying sample under their rule. Each new quote has a new reference.

| Frozen choice | Price target met | 57,570 USDC covered | Both |
| --- | ---: | ---: | ---: |
| 750 WSOL | 5 of 5 | 0 of 5 | 0 of 5 |
| 1,500 WSOL | 0 of 5 | 5 of 5 | 0 of 5 |

**The price limit alone missed the payment risk.** Among all seven sizes, just one of 35 validated quotes met both tests. Inspect [1,250 WSOL, scan 07](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/repeat/index.html#size-1250-scan-07). The [minimum](demo/repeat/07.json) was 68,854.278935 USDC against a target of 68,837.010772, a margin of 17.268163. This example was identified after capture. Neither frozen rule selected it.

**[Could the gaps reverse the result?](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/repeat/index.html#bounds)** Even if all three missing price tests went against 750 WSOL and in favour of 1,500 WSOL, the smaller size would still lead 5 to 3 on price. The payment test gives the opposite result. Neither size has a guaranteed lead on the combined test.

| Confirmed passes through maximum possible passes, out of eight | 750 WSOL | 1,500 WSOL |
| --- | ---: | ---: |
| Price | 5–8 | 0–3 |
| Bill | 0–3 | 5–8 |
| Both in the same scan | 0–3 | 0–3 |

This retrospective stress test lets every gap go either way. It keeps the recorded outcomes fixed and never fills a gap in the source data. The ranges bound counts for these scans only. Run `python -m unittest test_repeat` to enumerate the possible assignments for each pair of ranges.

**Why only five scans?** All 56 Raydium quotes came back. In [03](demo/repeat/03.json), [05](demo/repeat/05.json) and [06](demo/repeat/06.json) the WSOL price timestamp is one second ahead of the recorded price response. The original check rejects future timestamps. Those 21 quotes stay visible as gaps in both tests. Their outcomes do not enter the table above. We cannot tell which clock was off.

The [local plan](demo/repeat/plan.json) was written before collection, without an independent timestamp. The second run started at 10:28:37 UTC on 15 Dec 2026 with eight scans 150 seconds apart and a 50 bp Raydium allowance. These two short windows sample different times and the choices differ in size. They cannot establish a future success rate. No trade was placed. Network and account costs are excluded.

Run `python repeat.py` to rebuild the comparison offline. Run `python -m unittest test_repeat` to compare fractional arithmetic with an independent decimal calculation, test one-unit boundaries and verify that stale, malformed or missing observations cannot pass.


## Would the same order still qualify at the next scan?

[Replay seven decisions at 100 bp](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/stability/index.html?bp=100#recheck). In each of scans 01–07, take the largest sampled size whose Raydium minimum met that scan’s price target. Keep the size fixed and check it against the next minimum and the next [CoinGecko](https://www.coingecko.com/en/api) reference.

**Five choices still qualified. Two fell short.** Both misses were 1,500 WSOL. At that same size the 04 → 05 comparison still passed. Choose either side of any row to inspect its target, minimum and original JSON.

| Scans | Size in WSOL | Limit needed before → after | Next minimum minus next target (USDC) |
|---|---:|---:|---:|
| 02 → 03 | 1,500 | 95 → 104 bp | −30.523813 |
| 04 → 05 | 1,500 | 95 → 95 bp | +48.118729 |
| 05 → 06 | 1,500 | 95 → 114 bp | −116.685363 |

This is an exploratory replay of the existing eight scans, added after capture. The [original plan](demo/stability/plan.json) specified the 100 bp benchmark and sampling schedule. A missing size at selection time blocks that choice. A missing recheck stays unknown. A scan with no qualifying size makes no choice. Changing the limit reruns selection as well as the check. The pairs overlap, so these counts describe only this window and cannot estimate future odds. No orders were executed.

## Follow one price limit across two studies

[Start with the 1,000 WSOL order at 104 bp](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/?asset=WSOL&size=1000&bp=104&scan=2#comparison). Open **Check eight WSOL scans** near the top. The study carries over the limit and selects the same comparison size when sampled. These are separate recordings. A JUP comparison carries over only its limit. The payment field stays private.

[Inspect the first of the eight observations at 104 bp](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/stability/index.html?bp=104&size=1000&round=1#inspect). Switch to **105 bp** and compare the minimum with the new target. Use **Link to this cell** to reproduce a specific result with its size, scan and limit. The adjacent JSON link opens the underlying recording.

## Eight scans of the same seven sizes

[Explore all 56 quotes offline or in the browser](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/stability/index.html). At a **100 bp** shortfall limit, all 56 expected amounts met their targets. Only 48 quoted minimums did. A treasury relying on the expected amount would have missed eight shortfalls.

| WSOL sold in each hypothetical order | Minimum met target | Changes between adjacent scans | Tightest margin in USDC |
|---|---:|---:|---:|
| 750 | 8 of 8 | 0 | +14.651778 |
| 1,000 | 7 of 8 | 1 | −24.693389 |
| 1,250 | 5 of 8 | 3 | −85.789266 |
| 1,500 | 4 of 8 | 5 | −168.869345 |

Select **1,000 WSOL** in [scan 01](demo/stability/01.json). Its minimum fell 24.693389 USDC short. The same size cleared the next target by 120.611599 USDC. Try 104 bp, then 105 bp. Only the target moves. At 105 bp, every 1,000 WSOL minimum meets it.

The [recorded plan](demo/stability/plan.json) fixed the sizes, 50 bp Raydium allowance and 150-second interval before collection. Requests started at 06:05:26 UTC on 14 Dec 2026 and the last quote arrived at 06:23:00 UTC. The older of the two [CoinGecko](https://www.coingecko.com/en/api) prices was 8 to 36 seconds old at each quote. All eight scans returned every size. Gaps break adjacent comparisons and prevent a size from qualifying across all eight. This short window cannot establish future reliability or actual fills.

Run `python stability.py` to rebuild the view entirely from the archived scans, then `python -m unittest discover` to check it. For a new capture, a provider rate limit can leave a row unavailable. Keep that observation separate from the fixed study.

### Would every minimum cover a 57,570 USDC payment?

[Try the fixed bill](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/stability/index.html#bill-panel). The price grid answers one question. The payment panel adds a second check on actual USDC units. One sampled size must meet both conditions in all eight recordings.

- At **105 bp**, 1,000 WSOL clears every price target. [Scan 01](demo/stability/01.json) sets that limit. The lowest minimum comes from [scan 03](demo/stability/03.json) at **57,562.282266 USDC**, leaving the bill **7.717734 USDC short**.
- Click **Try 112 bp with 1,250 WSOL**. That is the first whole-bp limit at which a sampled size covers this bill across the window. Its lowest minimum is 71,897.951104 USDC.
- Click **105 bp**. Enter `57562.282266` and then `57562.282267`. One micro-USDC changes the answer. Missing observations exclude a size. The amount stays in this tab.

The minimum is conditional on successful execution. Network fees and account costs are excluded. This comparison uses recorded quotes and makes no forecast.

![The 1,000 WSOL minimum meets the price limit in all eight scans but misses the payment in scan 03](screenshots/window-bill.png)

## Could both scans cover a 56,500 USDC payment?

[Check the same bill at 109 bp](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/?asset=WSOL&size=1000&bp=109&scan=2#payout). Selling 1,000 WSOL met the price limit in both recordings. The second minimum was **56,494.153488 USDC**, leaving **5.846512 USDC** uncovered before costs. The 10,000 WSOL sample cleared the bill but needed 970 bp. None of the five sampled sizes passed both tests.

1. Choose **Use maximum**. The amount now equals the largest minimum that both scans covered within the limit. At equality, 1,000 WSOL passes.
2. Choose **Add 0.000001 USDC**. One more unit rules it out. Changing the price limit cannot raise the recorded proceeds.
3. Choose **Compare** on that row to see the quotes, the CoinGecko references and the timestamps. The comparison link omits the bill amount.

For each size, take the lower Raydium minimum and the higher of the two required shortfall limits. The tool checks every size independently and reports the smallest qualifying input. It excludes orders missing either quote and never interpolates or adds orders. A smaller order can have a better price. The historical amounts exclude network fees and account costs.

## Why the 1,000 WSOL decision flipped

In **Same order, two scans**, leave the order at 1,000 WSOL and the shortfall limit at 100 bp. Each scan has its own CoinGecko cross-rate. The required amount is 99% of that reference, rounded up to the smallest USDC unit.

| Recorded scan | Required USDC | Raydium minimum | Difference in USDC | First passing limit |
|---|---:|---:|---:|---:|
| [First](demo/evidence.json) | 57,288.268899 | 57,475.353608 | +187.084709 | 68 bp |
| [Second](demo/comparison-evidence.json) | 56,541.163860 | 56,494.153488 | −47.010372 | 109 bp |

Why did the second scan fall short? The venue quoted **56,778.043707 USDC**, which clears the target by 236.879847. Its fixed 50 bp allowance leaves a minimum 283.890219 below that quote, putting the minimum **47.010372 below the target**. This allowance describes a possible range of outcomes. It is neither a fee nor a measured trading loss.

[Compare at 109 bp](https://qhuynguyen0812-cyber.github.io/quote-ladder/demo/?asset=WSOL&size=1000&bp=109&scan=2#comparison) and choose **Try 108 bp** on the second card. The last three rows show the quote’s margin, the change from quote to minimum and their sum. Right-click **Link to this comparison** to copy the asset, size, limit and scan in one URL. Both venue amounts stay fixed as the minimum crosses the moving target. Choose 10,000 WSOL to see an order where even the quote misses the target. Choose 100,000 JUP for a missing quote. No trade is placed.

Expand **Check the reference** below either result to inspect the original USD prices of WSOL and USDC, their individual ages when that quote arrived, and the multiplication behind the cash target. Each card links to its own evidence file. The scan selector shows when the last response arrived. The two cards show when the selected order was observed.

![One order compared with the cash target at two observation times](screenshots/cash-target.png)

## Try the recorded scan

Open `demo/index.html` in any modern browser after downloading the project. The page, chart, filters and inspector run offline. Online links open the data providers. Alternatively, from the project folder run `python -m http.server 8000` and visit `http://localhost:8000/demo/`.

1. Choose WSOL and leave the budget at 100 bp. The largest passing sample is 1,000 WSOL. Its minimum was 57,475.353608 USDC against a reference of 57,866.938281 USDC. The 10,000 WSOL quote's minimum was 969.01 bp below the reference.
2. Set the budget to 30 bp. Only the 1 and 10 WSOL samples pass. No claim is made about unmeasured sizes between samples.
3. Switch to JUP and restore 100 bp. The 1,000 JUP sample passes. The 10,000 JUP sample returns a quote outside the budget. Raydium returned INSUFFICIENT_LIQUIDITY for 100,000 and 1,000,000 JUP. Use Inspect to see a pool link or the venue's reason.
4. Switch **Inspect scan** to the second observation. At 100 bp, the largest qualifying WSOL sample changes from 1,000 WSOL to 100 WSOL. **Same order, two scans** shows both outcomes at each shared size as you move the slider. **Download evidence** follows the scan you select. The panels use each observation’s own market prices, timestamp and venue response.

![WSOL sale sizes and budget](screenshots/wsol.png)
![JUP sizes, including missing quotes](screenshots/jup.png)

## Capture and reproduce

Python 3.10+ with the standard library. No wallet, account, external package or API key is needed. Run these commands at the repository root:

```sh
python -m unittest -v
python ladder.py replay --input demo/evidence.json --out scan-replay
python ladder.py capture --out scan-new
python ladder.py replay --input demo/evidence.json --compare-with demo/comparison-evidence.json --out scan-pair
```

For the additional browser calculation tests, run `node --test test_payout.cjs test_window.cjs` with Node.js 20 or later. This optional suite checks the embedded script, all 501 price limits and one-unit boundaries for each usable quote. The eight-scan tests independently check all 501 price settings against each recorded minimum and one micro-USDC above it.

To test a proposed order size, use e.g. `python ladder.py capture --sizes WSOL=0.5,5,50 --sizes JUP=250,2500 --out scan-custom`. Each size is validated in integer token units. Up to eight distinct sizes per asset are supported.

Open `scan-new/index.html` to inspect the new observations. A replay reads its JSON file without making network requests. Each capture writes new evidence and a self-contained HTML view to the output directory. Use a fresh output path to retain historical scans. The collector keeps timing, status, route responses, raw units and the identity fields it consumed. The optional Analyst/Pro key is configured via the process environment (`.env.example` lists the variable). The collector sends it only in a CoinGecko Pro request header.

## How CoinGecko API is used

CoinGecko's coin-details endpoint binds each of the three asset IDs to its Solana contract and precision. Simple Price supplies USD prices **and update times for both sides**. The cross-rate divides the input USD price by the USDC USD price, so a move away from the dollar peg affects the comparison. The oldest reference age among the valid quotes in the first scan was 34 seconds. Missing, future-dated or more-than-five-minute-old prices exclude a quote from sizing. [Data provided by CoinGecko](https://www.coingecko.com/en/api).

## How Solana is used

The collector checks the Solana mainnet genesis hash. A finalized getMultipleAccounts call reads the input and output mints, their program, initialization state and decimals. It then requests read-only, exact-input WSOL/USDC and JUP/USDC quotes from Raydium. Each returned size, route and slippage setting is checked against the request. Mint verification used finalized slot 480051154 in this scan. Raydium quotes are off-chain API observations, and their recorded timestamps are local receipt times. No swaps were submitted.

## Checking a replay

The collector finishes reading CoinGecko before sending any quote request. A replay checks that sequence and the original USD request. For each asset it checks that the update time is no later than price receipt, then measures age at quote receipt. Equal timestamps are allowed because the clock records whole seconds. A missing finalized mint slot, a malformed pool address or an inconsistent reference excludes affected orders. A missing sample identity or receipt time makes the scan ambiguous and stops the build. These checks establish internal consistency. They cannot authenticate an edited JSON file or prove a pool is still active.

## Calculation and limits

Reference in USDC = quantity × CoinGecko input USD / CoinGecko USDC USD. Quoted minimum and expected output come from Raydium in integer base units. Both are converted with the finalized USDC decimals. Minimum-output gap in bp = 10,000 × (1 − minimum / reference). Negative values are preserved. The collector uses decimal arithmetic and rounds the threshold **up** to a whole bp when classifying a sample; displayed rounded figures never decide eligibility. The cash view rounds the required minimum up to the smallest USDC unit using integer arithmetic. The replay accepts a quote only when the recorded request matches the order, all quantities are whole base units in range and the venue minimum equals the quoted output times 0.995 rounded down to whole units. A different rounding convention is flagged for review. A scan with duplicate sizes for the same asset is rejected so neither observation can silently replace the other. Tests independently check all 501 slider settings against the 16 valid recorded quotes using exact rational arithmetic.

The venue's 50 bp slippage setting applies to the venue quote. The dashboard's adjustable budget applies to the external market reference. Market movement and venue differences affect the gap. The quotes at different sizes are independent, may overlap in liquidity and can expire. They cannot be added together. Minimum output depends on successful execution. Missing quotes, network fees, account costs, slippage beyond a failing limit and unsampled sizes are outside the estimate. Only the two named SPL assets and USDC are supported.

Built during the December 2026 Long Tail hackathon as a separate Trading & Financial Markets project. AI assistance was used for the implementation, tests and presentation. The data in the shipped scan was captured from the public providers.

