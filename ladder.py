"""Capture and replay a read-only Solana quote ladder. Python 3.10+, no dependencies."""
import argparse
import concurrent.futures
import json
import os
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from math import floor as floor_ratio
from pathlib import Path
from time import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
CG = "https://api.coingecko.com/api/v3"
CG_PRO = "https://pro-api.coingecko.com/api/v3"
RPC = "https://api.mainnet-beta.solana.com"
DEX = "https://transaction-v1.raydium.io/compute/swap-base-in"
GENESIS = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
ASSETS = {
    "WSOL": ("wrapped-solana", "So11111111111111111111111111111111111111112", 9),
    "JUP": ("jupiter-exchange-solana", "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", 6),
    "USDC": ("usd-coin", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", 6),
}
SIZES = {"WSOL": [1, 10, 100, 1000, 10000], "JUP": [100, 1000, 10000, 100000, 1000000]}
SLIPPAGE = 50
MAX_AGE = 300
PRICE_QUERY = {"ids": ",".join(asset[0] for asset in ASSETS.values()),
               "vs_currencies": "usd", "include_last_updated_at": "true", "precision": "full"}
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

def request(url, params=None, body=None, headers=None):
    url += ("?" + urlencode(params)) if params else ""
    started = int(time())
    req = Request(url, data=json.dumps(body).encode() if body else None,
                  headers={"User-Agent": "Quote-Ladder/1.0", "Content-Type": "application/json", **(headers or {})})
    record = {"url": url, "started": started}
    if body:
        record["request"] = body
    try:
        with urlopen(req, timeout=15) as res:
            record.update(status=res.status, body=json.loads(res.read(), parse_float=str))
    except HTTPError as err:
        record.update(status=err.code, error=err.reason)
    except (URLError, TimeoutError, ValueError, OSError) as err:
        record.update(status=0, error=type(err).__name__)
    record["received"] = int(time())
    return record

def base_units(amount, symbol):
    units = Fraction(amount) * 10**ASSETS[symbol][2]
    if units.denominator != 1 or not 1 <= units.numerator <= 2**64 - 1:
        raise ValueError("Order size must fit unsigned 64-bit whole token base units")
    return units.numerator


def order_sizes(overrides):
    """Convert user amounts without silently rounding fractional token units."""
    sizes = {symbol: list(values) for symbol,values in SIZES.items()}
    supplied = set()
    for spec in overrides:
        symbol, sep, raw = spec.partition("=")
        symbol = symbol.upper()
        if not sep or symbol not in sizes or symbol in supplied:
            raise ValueError("Use one SYMBOL=size,size list per supported input asset")
        amounts = raw.split(",")
        if not 1 <= len(amounts) <= 8:
            raise ValueError("Use one to eight sizes per asset")
        parsed = []
        for item in amounts:
            item = item.strip()
            if len(item) > 32 or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", item):
                raise ValueError("Order sizes must be positive decimal numbers")
            amount = Decimal(item)
            base_units(amount, symbol)
            parsed.append(amount)
        if len(set(parsed)) != len(parsed):
            raise ValueError("Each order size must be distinct")
        sizes[symbol] = sorted(parsed)
        supplied.add(symbol)
    return sizes

def capture(sizes):
    def rpc(method, params):
        return request(RPC, body={"jsonrpc":"2.0","id":1,"method":method,"params":params})
    def quote(pair):
        symbol, size = pair
        _, mint, _ = ASSETS[symbol]
        record = request(DEX, {"inputMint":mint, "outputMint":ASSETS["USDC"][1],
                              "amount":str(base_units(size, symbol)), "slippageBps":SLIPPAGE, "txVersion":"V0"})
        return {"symbol":symbol, "size":str(size), "quote":record}
    # Complete identity checks before capturing the time-sensitive quotes.
    key = os.getenv("COINGECKO_PRO_KEY")
    cg = CG_PRO if key else CG
    headers = {"x-cg-pro-api-key":key} if key else {}
    chain = rpc("getGenesisHash", [])
    mints = rpc("getMultipleAccounts", [[v[1] for v in ASSETS.values()],
                                        {"encoding":"jsonParsed","commitment":"finalized"}])
    maps = {sym:request(cg+"/coins/"+identity[0], {"localization":"false","tickers":"false",
            "market_data":"false","community_data":"false","developer_data":"false"}, headers=headers)
            for sym,identity in ASSETS.items()}
    price = request(cg+"/simple/price", PRICE_QUERY, headers=headers)
    pairs = [(sym,n) for sym,amounts in sizes.items() for n in amounts]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        quotes = list(pool.map(quote,pairs))
    # Store only the identity fields used. Quote bodies and timestamps remain intact.
    for record in maps.values():
        data = record.get("body", {})
        if isinstance(data, dict) and data:
            networks = data.get("detail_platforms")
            record["body"] = {"id": data.get("id"), "solana": networks.get("solana") if isinstance(networks, dict) else None}
    return {"version":1,"chain":chain,"mints":mints,"mapping":maps,"prices":price,"quotes":quotes}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def payload(record, title):
    require(record["status"] == 200, title+" unavailable (status "+str(record["status"])+")")
    return record["body"]

def valid_slot(bundle):
    try:
        mints = bundle["mints"]
        args = mints["request"]
        if (mints["status"] != 200 or args["method"] != "getMultipleAccounts"
                or args["params"][1].get("commitment") != "finalized"
                or args["params"][1].get("encoding") != "jsonParsed"):
            return None
        slot = mints["body"]["result"]["context"]["slot"]
        if type(slot) is int and 0 < slot < 2**53:
            return slot
    except (KeyError, TypeError, AttributeError, IndexError):
        pass
    return None


def price_source(bundle):
    """Only link a request the collector could have made for this basket."""
    record = bundle.get("prices")
    if isinstance(record, dict):
        for host in (CG, CG_PRO):
            expected = host + "/simple/price?" + urlencode(PRICE_QUERY)
            if record.get("url") == expected:
                return expected
    return None


def valid_address(text):
    if not isinstance(text, str) or not 32 <= len(text) <= 44:
        return False
    number = 0
    for char in text:
        if char not in BASE58:
            return False
        number = number * 58 + BASE58.index(char)
    leading = len(text) - len(text.lstrip("1"))
    return leading + (number.bit_length() + 7) // 8 == 32


def mint_check(bundle, sym):
    cid,mint,dp = ASSETS[sym]
    record = bundle["mapping"][sym]
    mapping = payload(record, "CoinGecko mapping")
    require(mapping["id"] == cid and mapping["solana"] and mapping["solana"]["contract_address"] == mint
            and mapping["solana"]["decimal_place"] == dp, "CoinGecko mint or decimals mismatch")
    require(payload(bundle["chain"],"Solana genesis").get("result")==GENESIS,"Solana network mismatch")
    mints = bundle["mints"]
    position = mints["request"]["params"][0].index(mint)
    require(valid_slot(bundle) is not None, "Missing finalized mint slot")
    acc = payload(mints,"Finalized mint metadata")["result"]["value"][position]
    parsed = acc["data"]["parsed"]
    require(acc["owner"]==TOKEN and parsed["type"]=="mint" and parsed["info"]["isInitialized"] is True
            and parsed["info"]["decimals"]==dp,"Onchain mint or decimals mismatch")

def price(bundle,sym,when):
    reading=payload(bundle["prices"],"CoinGecko prices")[ASSETS[sym][0]]
    updated=reading["last_updated_at"]
    require(type(updated) is int and 0 < updated <= bundle["prices"]["received"],
            "Reference must be timestamped by price receipt")
    age=when-updated
    require(0 <= age <= MAX_AGE,"Reference outside five-minute window")
    value=Decimal(str(reading["usd"]))
    require(value.is_finite() and value>0 and -40 <= value.adjusted() <= 40,"Invalid reference price")
    return value,age

def token_units(value):
    """Raydium amounts are integers in token base units. Never truncate."""
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value):
        value = int(value)
    require(type(value) is int and 0 < value < 2**64, "Expected positive u64 token units")
    return value


def validate_request(url, sym, required):
    path = urlsplit(url)
    params = parse_qs(path.query, keep_blank_values=True, strict_parsing=True)
    require(path._replace(query="").geturl() == DEX and params == {
        "inputMint": [ASSETS[sym][1]], "outputMint": [ASSETS["USDC"][1]],
        "amount": [str(required)], "slippageBps": [str(SLIPPAGE)], "txVersion": ["V0"],
    }, "Recorded quote request mismatch")


def score(bundle,sample):
    sym=sample["symbol"]
    result={"symbol":sym,"size":sample["size"],"status":"Unavailable"}
    try:
        require(sym in SIZES, "Unsupported input asset")
        amount = sample["size"]
        require(type(amount) in (str, int) and len(str(amount)) <= 40, "Invalid order size")
        size=Decimal(amount)
        require(size.is_finite() and size>0 and -ASSETS[sym][2] <= size.adjusted() <= 13,
                "Invalid order size")
        required=base_units(size, sym)
        result["inputUnits"]=str(required)
        raw=sample["quote"]
        mint_check(bundle,sym)
        mint_check(bundle,"USDC")
        validate_request(raw["url"],sym,required)
        d=payload(raw,"Raydium")
        if d.get("success") is False:
            msg=str(d.get("msg") or d.get("message") or "No quote returned")
            result.update(status="No quote",reason=msg[:180])
            return result
        require(d.get("success") is True,"Quote response missing success")
        q=d["data"]
        require(q["swapType"]=="BaseIn" and q["inputMint"]==ASSETS[sym][1]
                and q["outputMint"]==ASSETS["USDC"][1] and token_units(q["inputAmount"])==required
                and token_units(q.get("actualInputAmount",q["inputAmount"]))==required,"Quote identity or size mismatch")
        require(q["slippageBps"]==SLIPPAGE,"Slippage setting mismatch")
        out=token_units(q["outputAmount"])
        floor=token_units(q["otherAmountThreshold"])
        require(floor == out*(10000-SLIPPAGE)//10000,
                "Inconsistent minimum output")
        route=q["routePlan"]; current=ASSETS[sym][1]
        require(isinstance(route, list), "Invalid route plan")
        for hop in route:
            require(hop["inputMint"] == current and valid_address(hop["poolId"])
                    and valid_address(hop["outputMint"]) and hop["outputMint"] != current,
                    "Inconsistent route")
            current=hop["outputMint"]
        require(route and current==ASSETS["USDC"][1],"Incomplete route")
        require(all(type(raw[field]) is int and raw[field]>0 for field in ("started","received")),
                "Invalid observation timestamp")
        require(0<=raw["received"]-raw["started"]<=30,"Quote observation took over 30 seconds")
        require(price_source(bundle) is not None, "Unexpected CoinGecko price request")
        prices = bundle["prices"]
        require(all(type(prices.get(k)) is int for k in ("started", "received"))
                and 0 < prices["started"] <= prices["received"] <= raw["started"],
                "Reference must arrive before the quote request")
        p,age1=price(bundle,sym,raw["received"])
        usd,age2=price(bundle,"USDC",raw["received"])
        ref=size*p/usd
        expected=Decimal(out)/10**ASSETS["USDC"][2]
        minimum=Decimal(floor)/10**ASSETS["USDC"][2]
        gap=(1-minimum/ref)*10000
        # ceil(10000 * (1 - minimum/reference)) without rounding the reference.
        ref_units = Fraction(size) * Fraction(p) * 10**ASSETS["USDC"][2] / Fraction(usd)
        ratio = floor / ref_units
        needed = 10000 - floor_ratio(10000 * ratio)
        result["reference"] = {
            asset: {"usd": str(rate), "last_updated_at": raw["received"] - age}
            for asset, rate, age in ((sym, p, age1), ("USDC", usd, age2))
        }
        result["priceAt"] = prices["received"]
        result.update(outputUnits=str(out),floorUnits=str(floor),refNumerator=str(ref_units.numerator),
                      refDenominator=str(ref_units.denominator))
        result.update(status="Quoted",ref=str(ref),expected=str(expected),minimum=str(minimum),
                      gap=str(gap),budgetNeeded=needed,quotedGap=str((1-expected/ref)*10000),age=max(age1,age2),
                      pools=[h["poolId"] for h in route],at=raw["received"],quoteUrl=raw["url"])
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,InvalidOperation,ArithmeticError) as err:
        result["reason"]=str(err) or type(err).__name__
    return result

def describe_scan(bundle):
    require(bundle["version"]==1,"Unsupported evidence version")
    require(isinstance(bundle.get("quotes"), list) and bundle["quotes"], "Scan has no samples")
    for i, sample in enumerate(bundle["quotes"], 1):
        require(isinstance(sample, dict) and isinstance(sample.get("symbol"), str)
                and sample["symbol"] in SIZES and "size" in sample and isinstance(sample.get("quote"), dict),
                f"Invalid sample at row {i}")
    rows=[score(bundle,r) for r in bundle["quotes"]]
    keys=[(r["symbol"], r["inputUnits"]) for r in rows if "inputUnits" in r]
    require(len(keys)==len(set(keys)), "Duplicate order size in one scan")
    times=[s["quote"].get("received") for s in bundle["quotes"]]
    require(all(type(stamp) is int and 0<stamp<=253402300799 for stamp in times),
            "Invalid scan timestamp")
    return {"rows":rows,"when":max(times),
          "slot":valid_slot(bundle),
          "priceUrl":price_source(bundle),"slippage":SLIPPAGE}

def build(bundle, dest, comparison=None):
    data=describe_scan(bundle)
    if comparison is not None:
        data["comparison"]=describe_scan(comparison)
    dest.mkdir(parents=True,exist_ok=True)
    (dest/"evidence.json").write_text(json.dumps(bundle,indent=2,allow_nan=False),encoding="utf-8")
    if comparison is not None:
        (dest/"comparison-evidence.json").write_text(json.dumps(comparison,indent=2,allow_nan=False),encoding="utf-8")
    template=(HERE/"template.html").read_text(encoding="utf-8")
    template=template.replace("__PAYOUT_JS__", (HERE/"payout.js").read_text(encoding="utf-8"))
    link = '<p><a id="window-grid" href="stability/index.html">Check eight WSOL scans</a> · <a id="window-cash" href="stability/index.html#bill-panel">Test a separate example bill</a><br><span class="sub" id="window-note">The eight scans use a separate recording. Your bill stays here.</span></p>'
    if (dest/"repeat/index.html").is_file():
        link += '<p><a href="repeat/index.html">Did yesterday’s size hold up?</a> Compare two days at a fixed 100 bp.</p>'
    if (dest/"repeat/switches.html").is_file():
        link += '<p><a href="repeat/switches.html">What if the price feed lags?</a> Compare the same quote against two targets.</p>'
    template = template.replace("__WINDOW__", link if (dest/"stability/index.html").is_file() else "")
    (dest/"index.html").write_text(template.replace("__DATA__",json.dumps(data,allow_nan=False).replace("<","\\u003c")),encoding="utf-8",newline="\n")
    return data["rows"]

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["capture","replay"])
    parser.add_argument("--input",type=Path,default=HERE/"demo/evidence.json")
    parser.add_argument("--out",type=Path,default=HERE/"demo")
    parser.add_argument("--compare-with",type=Path,metavar="EVIDENCE.json",
                        help="Include another recorded scan for comparison at the same order sizes")
    parser.add_argument("--sizes",action="append",default=[],metavar="SYMBOL=n,n",
                        help="Override one asset's sample sizes for a fresh capture (repeat per asset)")
    args=parser.parse_args()
    if args.sizes and args.mode != "capture":
        parser.error("--sizes applies to a fresh capture")
    try:
        sizes=order_sizes(args.sizes)
    except ValueError as err:
        parser.error(str(err))
    evidence=capture(sizes) if args.mode=="capture" else json.loads(args.input.read_text(encoding="utf-8"))
    comparison=json.loads(args.compare_with.read_text(encoding="utf-8")) if args.compare_with else None
    for row in build(evidence,args.out,comparison):
        print(row["symbol"],row["size"],row["status"],row.get("gap",row.get("reason","")))

