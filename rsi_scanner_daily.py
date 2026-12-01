#!/usr/bin/env python3
"""
Daily RSI-7 Crossover Scanner — Binance + Bitget + Gate.io (Daily v1, multi-exchange v3)
==================================================================
Strategy (atif ki strategy, exactly as given):
  * Timeframe: DAILY (1d candles)
  * RSI period: 7
  * BULLISH: Daily RSI-7 crosses ABOVE 57  -> 🟢 Telegram alert
  * BEARISH: Daily RSI-7 crosses BELOW 43  -> 🔴 Telegram alert
  * LIVE PRICE: signal closing candle par NAHI, current live price par
    check hota hai. Matlab: pichli band daily candles + aaj ki live
    price ko maujooda day ki candle ka close maan kar RSI nikala
    jata hai. Jaise hi RSI 57 se upar ya 43 se neeche jaye, usi waqt
    alert — din ke end ka wait nahi.
  * NO REPEAT: ek hi crossover dobara NAHI bheja jata jab tak
    condition dobara reset na ho. Misal: RSI 57 se upar gaya -> ek
    bullish alert. Phir RSI 57 se neeche gir kar dobara upar jaye
    tab hi dusra bullish alert. Beech mein RSI 57 se upar hi rahe
    to koi dobara alert nahi.

v2 CHANGES (atif, 26 Nov 2026):
  * Sirf Top 150 NAHI — Binance Futures ke TAMAM USDT Perpetual
    coins scan hote hain (aaj ~518 coins, exchangeInfo se live list).
  * BATCHING: har run mein sirf 100 coins scan hote hain.
    Har 5 minute par agle 100 coins, phir bot sleep (run khatam),
    tamam coins scan kar ke dobara pehle 100 se start.
    Aaj 518 coins = 6 batches = poora cycle 30 minute.
    Har coin har ~30 minute par check hota hai.
  * HAR BATCH ke baad Telegram par ek status message bhi aata hai:
    signal ho to signal + status, signal na ho to bhi status
    (taake pata chale bot zinda hai aur batch mukammal hua).
    Band karna ho to SEND_SUMMARY=false kar do (guide dekho).
  * FAIL-SAFE (v2.1): agar batch Binance/API ki wajah se fail bhi
    ho jaye to bhi Telegram par ⚠️ error message aata hai — kabhi
    khamoshi nahi hoti. Agla batch 5 min mein dobara try karta hai.
  * SKIP RULE (v2.2): kisi coin ka data (klines ya live price) na
    mile to sirf woh coin skip hota hai — poora batch fail nahi
    hota, error message nahi aata. Summary mein "Skip" count
    dikhta hai. Error sirf tab aata hai jab batch ke KISI coin ka
    bhi data na mile (matlab Binance/API hi down hai).

v3 CHANGES (atif, 1 Dec 2026):
  * Coins ab sirf Binance Futures se nahi — Binance, Bitget aur
    Gate.io TEENO exchanges ke FUTURES + SPOT coins scan hote hain.
    Har coin sirf EK dafa aata hai (coin name se dedupe).
    Data source ki priority: Binance Futures > Binance Spot >
    Bitget Futures > Bitget Spot > Gate.io Futures > Gate.io Spot.
  * Aaj ~5,600 unique coins (Binance ~500 fut + ~770 spot,
    Bitget ~860 fut + ~3,500 spot, Gate ~1,000 fut + ~1,500 spot).
    Batch 100 coins, ~56 batches = poora cycle ~4 ghante 40 min
    (5-min cadence par). Har coin roz ~5 dafa check hota hai —
    daily RSI ke cross pakadne ke liye kaafi hai (cross din mein
    ek dafa se zyada nahi hota).
  * Bitget ki daily candle 00:00 UTC+8 se shuru hoti hai
    (Binance/Gate ki 00:00 UTC se 8 ghante pehle) — Bitget
    se data lene wale coin ka RSI halka sa farq ho sakta hai.
  * UPGRADE NOTE: v3 ke baad pehla poora cycle BASELINE hai —
    purani state (Binance symbols) nayi coin keys se nahi milti,
    is liye pehle cycle mein alert nahi aayenge. Ye sahi hai.

Coins: Binance, Bitget, Gate.io — futures + spot, quote USDT.
       Stablecoins (USDC/USDT waghera), gold (PAXG/XAUT),
       leveraged tokens (UP/DOWN/BULL/BEAR, 3L/3S) aur tokenized
       stocks nikaal diye jate hain. (Note: kuch chhote stock
       tokens naam se pehchane nahi ja sakte — agar koi dikhe to
       naam bata do, blocklist mein daal doon ga.)
       Batch order alphabetical hai — taake koi coin chhoote nahi
       aur koi dobara na aaye.

Free data: teeno exchanges ki public APIs — koi API key nahi chahiye.
  Binance: www.binance.com/fapi pehle (kam blocked hota hai),
  phir fapi.binance.com / data-fapi.binance.vision fallback.
  Spot data: data-api.binance.vision.
  Bitget: api.bitget.com (spot + USDT-FUTURES).
  Gate.io: api.gateio.ws (spot + USDT futures).

State:
  * state.json — har coin ki aakhri state (bull/bear/neutral),
    isi se repeat alerts roke jate hain. (v3 mein keys coin ke
    naam hain, jaise BTC — purani Binance symbol keys nahi.)
  * rotation.json — agla batch kaun sa hai (0, 1, 2, ...).
    GitHub Actions par dono files har run ke baad repo mein wapas
    commit ho jati hain (workflow mein likha hai).
  * cache_daily.json — band daily closes (din badalne par hi refetch).
  * universe.json — teeno exchanges ki coin list (fallback ke liye).

Run:
  python3 rsi_scanner_daily.py                  # GitHub mode: EK batch (100 coins), phir exit/sleep
  python3 rsi_scanner_daily.py --dry-run        # Telegram NAHI bhejega, sirf print karega
  python3 rsi_scanner_daily.py --test-telegram  # Telegram par test message bhejega
  python3 rsi_scanner_daily.py --loop           # PC/VM mode: hamesha chalta rahega, har 5 min agla batch
  python3 rsi_scanner_daily.py --all            # Ek hi run mein TAMAM coins (test ke liye)
  python3 rsi_scanner_daily.py --batch 2        # Sirf batch number 2 scan kare (0 se shuru)
"""

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9 fallback
    ZoneInfo = None

import requests

# ---------------- Config ----------------
RSI_PERIOD = 7
BULL_LEVEL = 57.0
BEAR_LEVEL = 43.0
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "100"))
BATCH_INTERVAL_SEC = int(os.environ.get("BATCH_INTERVAL_SEC", "300"))  # 5 minute
SEND_SUMMARY = os.environ.get("SEND_SUMMARY", "true").strip().lower() not in ("0", "false", "no", "off")
TIMEFRAME = "1d"
KLINES_LIMIT = 60  # kitni pichli daily candles RSI ke liye chahiye (7 se zyada honi chahiye)

# Binance Futures public endpoints. www.binance.com pehle — yeh
# fapi.binance.com ke muqable mein kam blocked hota hai.
BASE_URLS = [
    "https://www.binance.com",
    "https://fapi.binance.com",
    "https://data-fapi.binance.vision",
    "https://api.binance.com",
]

# Binance Spot public endpoint (klines + bulk prices).
BINANCE_SPOT_URL = "https://data-api.binance.vision"

# Har timeframe ke liye har exchange ka candle interval naam.
# Binance: 1w / 1d. Bitget futures: 1W / 1D. Bitget spot: 1week / 1day.
# Gate.io: 1w / 1d.
INTERVAL_MAP = {
    "1w": {"binance": "1w", "bitget_fut": "1W", "bitget_spot": "1week", "gate": "1w"},
    "1d": {"binance": "1d", "bitget_fut": "1D", "bitget_spot": "1day", "gate": "1d"},
}

# Yeh coins scan nahi honge (stablecoins / gold / leveraged / tokenized stocks)
STABLE_BASES = {
    "USDT", "USDC", "FDUSD", "TUSD", "USDP", "DAI", "USD1", "AEUR",
    "EUR", "BUSD", "USTC",
}
NON_CRYPTO_BASES = {
    "XAUT", "PAXG", "XAU", "XAG",  # gold / silver
    "SOXLB", "NVDAB", "SPCXB", "SOXL", "SOXS", "SPCX", "NVDA", "SNDK",
    "AAPL", "TSLA", "MSFT", "AMZN", "GOOGL", "META", "NFLX", "COIN",
    "MSTR", "AMD", "INTC", "PLTR", "HOOD", "CRCL", "BMNR",
    "ADVANTEST", "AEHR", "AXON", "AVAV",  # tokenized stocks (Bitget/Gate)
}
LEVERAGED_MARKERS = ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT")

# Denomination alias: 1MBABYDOGE (Binance) = BABYDOGE (Bitget/Gate).
BASE_ALIASES = {"MBABYDOGE": "BABYDOGE"}

_HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(_HERE, "state.json")
CACHE_FILE = os.path.join(_HERE, "cache_daily.json")
ROTATION_FILE = os.path.join(_HERE, "rotation.json")
UNIVERSE_FILE = os.path.join(_HERE, "universe.json")

PKT = ZoneInfo("Asia/Karachi") if ZoneInfo else timezone.utc

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "RSI-Daily-Scanner/1.0"})


# ---------------- Helpers ----------------
def log(msg):
    now = datetime.now(PKT).strftime("%d %b %Y, %I:%M %p PKT")
    print(f"[{now}] {msg}", flush=True)


def pkt_now_str():
    return datetime.now(PKT).strftime("%d %b %Y, %I:%M:%S %p PKT")


def fmt_price(p):
    """Price ko readable format mein: $61,023.80 ya $0.0234 waghera."""
    if p >= 1000:
        return f"${p:,.2f}"
    if p >= 1:
        return f"${p:,.2f}"
    if p >= 0.01:
        return f"${p:.4f}"
    return f"${p:.6f}"


def get_json(path, params=None):
    """Binance Futures ke kisi ek base URL se data lao — pehla kaam karne wala URL use karo."""
    last_err = None
    for base in BASE_URLS:
        try:
            r = SESSION.get(base + path, params=params, timeout=20)
            if r.status_code == 200:
                return r.json()
            last_err = f"{base} -> HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001 - koi bhi network error ho to agla URL try karo
            last_err = f"{base} -> {e}"
    raise RuntimeError(f"Binance Futures se data nahi mila. Last error: {last_err}")


def fetch_json(url, params=None, timeout=20):
    """Kisi bhi public API se JSON lao (Bitget / Gate.io / Binance Spot)."""
    r = SESSION.get(url, params=params, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"{url} -> HTTP {r.status_code}: {r.text[:150]}")
    return r.json()


# ---------------- Coin name normalization (v3) ----------------
def norm_base(raw):
    """1000PEPE -> PEPE, 1000000MOG -> MOG (denomination hatana).
    Sirf tab strip karo jab baaqi naam kam az kam 2 harf ka ho —
    warna '0G' -> 'G' jaisa ghalat naam ban jata hai (0G asal coin hai)."""
    stripped = re.sub(r"^\d+", "", raw)
    base = stripped if len(stripped) >= 2 else raw
    return BASE_ALIASES.get(base, base)


def is_blocked_base(base):
    """Stablecoin / gold / tokenized stock / leveraged token -> True."""
    if not base or base.isdigit() or len(base) < 2:
        return True
    if base in STABLE_BASES or base in NON_CRYPTO_BASES:
        return True
    if base.endswith(("3L", "3S", "5L", "5S", "STOCK")):
        return True
    return False


def base_from_usdt_symbol(sym):
    """BTCUSDT -> BTC. Leveraged tokens (BTCUPUSDT waghera) -> None."""
    if not sym.endswith("USDT"):
        return None
    if any(m in sym for m in LEVERAGED_MARKERS):
        return None
    base = norm_base(sym[:-4])
    return None if is_blocked_base(base) else base


def base_from_gate_name(name):
    """BTC_USDT -> BTC."""
    if not name.endswith("_USDT"):
        return None
    base = norm_base(name[:-5])
    return None if is_blocked_base(base) else base


# ---------------- RSI (Wilder's) ----------------
def compute_rsi(closes, period=RSI_PERIOD):
    """Wilder's RSI. closes = band daily closes + live price (aakhri)."""
    if closes is None or len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i - 1]
        gains.append(max(ch, 0.0))
        losses.append(max(-ch, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


# ---------------- Multi-exchange universe (v3) ----------------
# Teeno exchanges — Binance, Bitget, Gate.io — har ek ke FUTURES + SPOT.
# Har coin sirf EK dafa aata hai (base asset se dedupe).
# Data source ki priority: Binance Futures > Binance Spot >
# Bitget Futures > Bitget Spot > Gate.io Futures > Gate.io Spot.
def fetch_binance_futures():
    data = get_json("/fapi/v1/exchangeInfo")
    out = {}
    for s in data.get("symbols", []):
        if s.get("quoteAsset") != "USDT":
            continue
        if s.get("contractType") != "PERPETUAL":
            continue
        if s.get("status") != "TRADING":
            continue
        b = base_from_usdt_symbol(s.get("symbol", ""))
        if b:
            out.setdefault(b, s["symbol"])
    return out


def fetch_binance_spot():
    data = fetch_json(BINANCE_SPOT_URL + "/api/v3/ticker/24hr")
    out = {}
    for x in data:
        b = base_from_usdt_symbol(x.get("symbol", ""))
        if b:
            out.setdefault(b, x["symbol"])
    return out


def fetch_bitget_futures():
    # Bitget ki list badi hoti hai — timeout 30 sec (20 par kabhi timeout hota hai).
    data = fetch_json("https://api.bitget.com/api/v2/mix/market/tickers",
                      {"productType": "USDT-FUTURES"}, timeout=30)
    out = {}
    for x in data.get("data", []):
        b = base_from_usdt_symbol(x.get("symbol", ""))
        if b:
            out.setdefault(b, x["symbol"])
    return out


def fetch_bitget_spot():
    # Bitget spot ki list sab se badi hoti hai (~3,500 coins, 1.1 MB) —
    # timeout 40 sec, warna 20 sec par timeout ho jata hai.
    data = fetch_json("https://api.bitget.com/api/v2/spot/market/tickers",
                      timeout=40)
    out = {}
    for x in data.get("data", []):
        b = base_from_usdt_symbol(x.get("symbol", ""))
        if b:
            out.setdefault(b, x["symbol"])
    return out


def fetch_gate_futures():
    data = fetch_json("https://api.gateio.ws/api/v4/futures/usdt/contracts")
    out = {}
    for x in data:
        if x.get("in_delisting"):
            continue
        b = base_from_gate_name(x.get("name", ""))
        if b:
            out.setdefault(b, x["name"])
    return out


def fetch_gate_spot():
    data = fetch_json("https://api.gateio.ws/api/v4/spot/currency_pairs")
    out = {}
    for x in data:
        if x.get("trade_status") and x.get("trade_status") != "tradable":
            continue
        b = base_from_gate_name(x.get("id", ""))
        if b:
            out.setdefault(b, x["id"])
    return out


# Priority order: pehle wala source mile to wahi use hota hai.
SOURCE_ORDER = [
    ("binance", "futures", fetch_binance_futures),
    ("binance", "spot", fetch_binance_spot),
    ("bitget", "futures", fetch_bitget_futures),
    ("bitget", "spot", fetch_bitget_spot),
    ("gate", "futures", fetch_gate_futures),
    ("gate", "spot", fetch_gate_spot),
]


def build_universe():
    """Teeno exchanges se coin list lao, base se dedupe karo.
    Returns: {base: [{"ex":..., "mkt":..., "sym":...}, ...]} priority order mein."""
    universe = {}
    counts = {}
    failed = []
    for ex, mkt, fn in SOURCE_ORDER:
        try:
            got = fn()
            counts[f"{ex}-{mkt}"] = len(got)
            for base, sym in got.items():
                universe.setdefault(base, []).append({"ex": ex, "mkt": mkt, "sym": sym})
        except Exception as e:  # noqa: BLE001 - ek exchange fail ho to baaqi se kaam chalega
            failed.append(f"{ex}-{mkt}: {e}")
            log(f"  ⚠️ {ex} {mkt} ki list nahi mili ({e}) — baaqi exchanges se kaam chalega.")
    if not universe:
        # Sab fail — purani saved universe use karo agar hai.
        try:
            with open(UNIVERSE_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            universe = {b: srcs for b, srcs in saved.get("coins", {}).items()}
            log(f"  Sab lists fail — saved universe.json se {len(universe)} coins liye.")
        except Exception:
            raise RuntimeError(
                "Kisi exchange se coin list nahi mili aur saved universe bhi nahi: "
                + "; ".join(failed))
    # Universe save karo (fallback ke liye).
    try:
        with open(UNIVERSE_FILE, "w", encoding="utf-8") as f:
            json.dump({"updated_pkt": pkt_now_str(), "coins": universe}, f)
    except Exception as e:  # noqa: BLE001
        log(f"  universe.json save nahi hua: {e}")
    log("Universe: " + ", ".join(f"{k} {v}" for k, v in counts.items())
        + f" — unique coins: {len(universe)}"
        + (f" (fail: {'; '.join(failed)})" if failed else ""))
    return universe


def get_all_bases(universe):
    bases = sorted(universe.keys())  # alphabetical — rotation stable rahe
    log(f"Total unique coins: {len(bases)} (Binance + Bitget + Gate.io, futures + spot).")
    return bases


# ---------------- Multi-exchange prices (v3) ----------------
def fetch_bulk_prices(ex, mkt):
    """Ek exchange/market ki tamam live prices ek hi request mein.
    Returns: {native_symbol: price}."""
    if ex == "binance":
        if mkt == "futures":
            data = get_json("/fapi/v1/ticker/price")
        else:
            data = fetch_json(BINANCE_SPOT_URL + "/api/v3/ticker/price")
        return {d["symbol"]: float(d["price"]) for d in data if "symbol" in d and "price" in d}
    if ex == "bitget":
        if mkt == "futures":
            data = fetch_json("https://api.bitget.com/api/v2/mix/market/tickers",
                              {"productType": "USDT-FUTURES"}, timeout=30)
        else:
            data = fetch_json("https://api.bitget.com/api/v2/spot/market/tickers",
                              timeout=40)
        return {d["symbol"]: float(d["lastPr"]) for d in data.get("data", [])
                if d.get("lastPr")}
    if ex == "gate":
        if mkt == "futures":
            data = fetch_json("https://api.gateio.ws/api/v4/futures/usdt/tickers")
            return {d["contract"]: float(d["last"]) for d in data if d.get("last")}
        data = fetch_json("https://api.gateio.ws/api/v4/spot/tickers")
        return {d["currency_pair"]: float(d["last"]) for d in data if d.get("last")}
    return {}


def fetch_single_price(src):
    """Ek coin ki live price us ke source se (bulk fail ho to fallback)."""
    ex, mkt, sym = src["ex"], src["mkt"], src["sym"]
    if ex == "binance":
        if mkt == "futures":
            d = get_json("/fapi/v1/ticker/price", params={"symbol": sym})
        else:
            d = fetch_json(BINANCE_SPOT_URL + "/api/v3/ticker/price", {"symbol": sym})
        return float(d["price"])
    if ex == "bitget":
        if mkt == "futures":
            d = fetch_json("https://api.bitget.com/api/v2/mix/market/ticker",
                           {"symbol": sym, "productType": "USDT-FUTURES"})
        else:
            d = fetch_json("https://api.bitget.com/api/v2/spot/market/tickers",
                           {"symbol": sym})
        return float(d["data"][0]["lastPr"])
    if ex == "gate":
        if mkt == "futures":
            d = fetch_json("https://api.gateio.ws/api/v4/futures/usdt/tickers",
                           {"contract": sym})
        else:
            d = fetch_json("https://api.gateio.ws/api/v4/spot/tickers",
                           {"currency_pair": sym})
        return float(d[0]["last"])
    raise RuntimeError(f"Unknown exchange {ex}")


def get_batch_prices(batch_bases, universe):
    """Is batch ke coins ki live price — har coin apne primary source se.
    Pehle har exchange ki bulk prices ek hi request mein lao (tez).
    Jis coin ki price phir bhi na mile, use alag se try karo.
    Jis coin ki price phir bhi na mile, use SKIP kar do — poora
    batch fail nahi hoga."""
    needed = {}
    for base in batch_bases:
        for src in universe.get(base, []):
            needed.setdefault((src["ex"], src["mkt"]), set()).add(src["sym"])
    bulk = {}
    for (ex, mkt) in needed:
        try:
            bulk[(ex, mkt)] = fetch_bulk_prices(ex, mkt)
        except Exception as e:  # noqa: BLE001 - is source ke coins alag se try honge
            log(f"  Bulk price fetch fail ({ex} {mkt}): {e} — is source ke coins alag se try honge.")
    got = {}
    for base in batch_bases:
        for src in universe.get(base, []):
            p = bulk.get((src["ex"], src["mkt"]), {}).get(src["sym"])
            if p is not None:
                got[base] = p
                break
    missing = [b for b in batch_bases if b not in got]
    for base in missing:
        for src in universe.get(base, []):
            try:
                got[base] = fetch_single_price(src)
                break
            except Exception:  # noqa: BLE001 - agla source try karo
                continue
        if base not in got:
            log(f"  {base} ki live price nahi mili, skip.")
    return got


def day_start_utc():
    """Aaj ki tareekh UTC mein (cache key) — daily closes roz badalte hain."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f)


def fetch_klines_for_source(src):
    """Ek source se BAND candles ke closes lao (maujooda khuli candle ke baghair).
    Har exchange ka format alag hai — yahan sab ko ek jaisa banaya jata hai.
    Binance: [t, o, h, l, close, ...] (futures + spot).
    Bitget: [ts, o, h, l, close, ...] (futures granularity 1W/1D, spot 1week/1day).
    Gate futures: {t, o, h, l, c, ...} dict. Gate spot: [t, volume, close, h, l, o, ...]."""
    ex, mkt, sym = src["ex"], src["mkt"], src["sym"]
    iv = INTERVAL_MAP[TIMEFRAME]
    if ex == "binance":
        if mkt == "futures":
            klines = get_json("/fapi/v1/klines",
                              params={"symbol": sym, "interval": iv["binance"],
                                      "limit": KLINES_LIMIT})
        else:
            klines = fetch_json(BINANCE_SPOT_URL + "/api/v3/klines",
                                {"symbol": sym, "interval": iv["binance"],
                                 "limit": KLINES_LIMIT})
        # Aakhri kline maujooda (khuli hui) candle hai — uska close
        # live price se replace hoga, is liye sirf BAND candles rakho.
        closed = [float(k[4]) for k in klines[:-1]]
    elif ex == "bitget":
        if mkt == "futures":
            data = fetch_json("https://api.bitget.com/api/v2/mix/market/candles",
                              {"symbol": sym, "granularity": iv["bitget_fut"],
                               "productType": "USDT-FUTURES", "limit": KLINES_LIMIT})
        else:
            data = fetch_json("https://api.bitget.com/api/v2/spot/market/candles",
                              {"symbol": sym, "granularity": iv["bitget_spot"],
                               "limit": KLINES_LIMIT})
        rows = sorted(data.get("data", []), key=lambda r: int(r[0]))
        closed = [float(r[4]) for r in rows[:-1]]
    elif ex == "gate":
        if mkt == "futures":
            data = fetch_json("https://api.gateio.ws/api/v4/futures/usdt/candlesticks",
                              {"contract": sym, "interval": iv["gate"],
                               "limit": KLINES_LIMIT})
            rows = sorted(data, key=lambda r: int(r["t"]))
            closed = [float(r["c"]) for r in rows[:-1]]
        else:
            data = fetch_json("https://api.gateio.ws/api/v4/spot/candlesticks",
                              {"currency_pair": sym, "interval": iv["gate"],
                               "limit": KLINES_LIMIT})
            rows = sorted(data, key=lambda r: int(r[0]))
            closed = [float(r[2]) for r in rows[:-1]]
    else:
        raise RuntimeError(f"Unknown exchange {ex}")
    if len(closed) < RSI_PERIOD + 1:
        raise RuntimeError(
            f"{ex}-{mkt} {sym}: sirf {len(closed)} band candles mili "
            f"(kam az kam {RSI_PERIOD + 1} chahiye)")
    return closed


def get_daily_closed_closes(bases, universe):
    """
    Har coin ki BAND hui daily candles ke closes — us ke primary
    source (Binance > Bitget > Gate) se. Primary fail ho to agla
    source try karo. Daily closes roz badalte hain (00:00 UTC par),
    is liye cache karte hain — har batch par klines dobara nahi bhejte.
    Returns: {base: [close1, close2, ...]}  (maujooda khuli candle SHAMIL NAHI)
    """
    day = day_start_utc()
    cache = load_cache()
    # v3 mein cache keys coin ke naam hain (BTC), purani Binance symbol
    # keys (BTCUSDT) se nahi milti — source badal gaya to dobara fetch karo.
    if cache.get("source") != "multi-daily-v1" or cache.get("day_start") != day:
        cache = {"source": "multi-daily-v1", "day_start": day, "closes": {}}
    cached = cache.get("closes", {})
    missing = [b for b in bases if b not in cached]
    if not missing:
        log(f"Daily closes cache se liye (din {day}).")
        return cached
    if len(missing) < len(bases):
        log(f"Cache mein {len(missing)} coins ke closes nahi — sirf woh fetch kar raha hoon.")
    else:
        log(f"Naya din ({day}) — is batch ke daily closes fetch kar raha hoon...")
    closes_map = dict(cached)
    per_source = {}
    for i, base in enumerate(missing, 1):
        got = None
        for src in universe.get(base, []):
            try:
                got = fetch_klines_for_source(src)
                key = f"{src['ex']}-{src['mkt']}"
                per_source[key] = per_source.get(key, 0) + 1
                break
            except Exception:  # noqa: BLE001 - agla source try karo
                continue
        if got is not None:
            closes_map[base] = got
        else:
            log(f"  {base} ki klines kisi exchange se nahi mili, skip.")
        if i % 50 == 0:
            log(f"  ... {i}/{len(missing)} klines fetch ho gaye")
        time.sleep(0.05)  # Rate limit se bachne ke liye halki si pause
    save_cache({"source": "multi-daily-v1", "day_start": day, "closes": closes_map})
    if per_source:
        log("  Closes sources: " + ", ".join(f"{k} {v}" for k, v in sorted(per_source.items())))
    return closes_map


# ---------------- State (repeat rokne ke liye) ----------------
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def load_rotation():
    try:
        with open(ROTATION_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return int(data.get("next_batch", 0)) if isinstance(data, dict) else 0
    except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError):
        return 0


def save_rotation(next_batch, total_symbols, num_batches):
    with open(ROTATION_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "next_batch": next_batch,
            "total_symbols": total_symbols,
            "num_batches": num_batches,
            "batch_size": BATCH_SIZE,
            "updated_pkt": pkt_now_str(),
        }, f, indent=2)


def state_for(rsi):
    if rsi is None:
        return "neutral"
    if rsi > BULL_LEVEL:
        return "bull"
    if rsi < BEAR_LEVEL:
        return "bear"
    return "neutral"


# ---------------- Telegram ----------------
def send_telegram(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    r = SESSION.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Telegram error {r.status_code}: {r.text[:300]}")
    return r.json()


def bullish_msg(base, price, rsi):
    return (
        "🟢🟢🟢\n"
        "<b>BULLISH CROSSOVER</b>\n"
        f"<b>Coin:</b> {base} / USDT\n"
        f"<b>Price:</b> {fmt_price(price)}\n"
        f"<b>Daily RSI (7):</b> {rsi:.2f} — crossed ABOVE 57\n"
        f"<b>Time (PKT):</b> {pkt_now_str()}\n"
        "<i>Live price par signal — closing candle ka wait nahi kiya.</i>"
    )


def bearish_msg(base, price, rsi):
    return (
        "🔴🔴🔴\n"
        "<b>BEARISH CROSSDOWN</b>\n"
        f"<b>Coin:</b> {base} / USDT\n"
        f"<b>Price:</b> {fmt_price(price)}\n"
        f"<b>Daily RSI (7):</b> {rsi:.2f} — crossed BELOW 43\n"
        f"<b>Time (PKT):</b> {pkt_now_str()}\n"
        "<i>Live price par signal — closing candle ka wait nahi kiya.</i>"
    )


def batch_summary_msg(batch_idx, num_batches, batch_bases, bullish, bearish, scanned, total_symbols, skipped=0):
    """Har batch ke baad status — signal ho ya na ho, yeh bhi bheja jata hai."""
    next_batch = (batch_idx + 1) % num_batches
    if bullish or bearish:
        lines = []
        for base, rsi in bullish:
            lines.append(f"🟢 {base} — RSI {rsi:.2f} (ABOVE 57)")
        for base, rsi in bearish:
            lines.append(f"🔴 {base} — RSI {rsi:.2f} (BELOW 43)")
        signal_txt = "\n".join(lines)
        head = f"📊 <b>Batch {batch_idx + 1}/{num_batches} mukammal — {len(bullish) + len(bearish)} signal mila</b>"
    else:
        signal_txt = "Koi signal nahi — is batch mein koi coin 57 se upar ya 43 se neeche cross nahi hua."
        head = f"📊 <b>Batch {batch_idx + 1}/{num_batches} mukammal — koi signal nahi</b>"
    skip_line = f"<b>Skip kiye:</b> {skipped} coins (data nahi mila)\n" if skipped else ""
    return (
        f"{head}\n"
        f"<b>Coins scan kiye:</b> {scanned} ({batch_bases[0]} se {batch_bases[-1]} tak)\n"
        f"<b>Bullish:</b> {len(bullish)}  |  <b>Bearish:</b> {len(bearish)}\n"
        f"{skip_line}"
        f"<b>Total coins:</b> {total_symbols} (Binance + Bitget + Gate.io)  |  <b>Agla batch:</b> {next_batch + 1}/{num_batches} (5 min mein)\n"
        f"<b>Time (PKT):</b> {pkt_now_str()}\n"
        f"<i>{signal_txt}</i>"
    )


def notify_error(token, chat_id, context, err, dry_run=False):
    """FAIL-SAFE: batch fail ho bhi jaye to Telegram par message aaye — khamoshi nahi.
    Yeh function kabhi crash nahi karta — Telegram fail ho to sirf log karta hai."""
    text = (
        "⚠️ <b>Scanner batch fail ho gaya</b>\n"
        f"<b>Batch:</b> {context}\n"
        f"<b>Wajah:</b> {str(err)[:200]}\n"
        f"<b>Time (PKT):</b> {pkt_now_str()}\n"
        "<i>Agla batch 5 min mein dobara try karega.</i>"
    )
    log(f"⚠️ Batch fail ({context}): {err}")
    if dry_run:
        print("\n--- Error message (dry-run, Telegram nahi bheja) ---")
        print(text.replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", ""))
        return
    try:
        send_telegram(token, chat_id, text)
    except Exception as e:  # noqa: BLE001 - Telegram khud down ho to bhi crash nahi
        log(f"  Error message bhi nahi bheja ja saka: {e}")


# ---------------- One batch ----------------
def run_one_batch(token, chat_id, bases, batch_idx, dry_run, universe):
    num_batches = max(1, math.ceil(len(bases) / BATCH_SIZE))
    batch_idx = batch_idx % num_batches
    batch_bases = bases[batch_idx * BATCH_SIZE:(batch_idx + 1) * BATCH_SIZE]
    log(f"Batch {batch_idx + 1}/{num_batches} — {len(batch_bases)} coins "
        f"({batch_bases[0]} se {batch_bases[-1]} tak), tamam {len(bases)} mein se.")

    state = load_state()
    # SKIP RULE: kisi coin ki price na mile to sirf woh coin skip hota hai.
    prices = get_batch_prices(batch_bases, universe)
    closes_map = get_daily_closed_closes(batch_bases, universe)

    bullish, bearish, scanned = [], [], 0
    skipped = []
    for base in batch_bases:
        closed = closes_map.get(base)
        price = prices.get(base)
        if not closed or price is None:
            # Data nahi mila (klines ya live price) — coin skip, batch chalta rahega.
            skipped.append(base)
            continue
        # LIVE RSI: band daily closes + aaj ki LIVE price (maujooda day ka close maan kar)
        try:
            rsi = compute_rsi(closed + [price])
        except Exception as e:  # noqa: BLE001 - is coin ko skip karo, baaqi chalte rahein
            skipped.append(base)
            log(f"  {base} skip — RSI nahi nikal saka: {e}")
            continue
        if rsi is None:
            skipped.append(base)
            continue
        scanned += 1
        new_state = state_for(rsi)
        # PEHLI BAAR: coin pehli dafa dikha to sirf baseline set karo,
        # alert NAHI bhejo — warna pehle hi cycle mein un sab coins ke
        # alert aa jayenge jo pehle se 57 se upar / 43 se neeche hain.
        is_first_seen = base not in state
        old_state = state.get(base, {}).get("state", "neutral")

        if new_state == "bull" and old_state != "bull" and not is_first_seen:
            msg = bullish_msg(base, price, rsi)
            bullish.append((base, rsi))
            log(f"🟢 BULLISH {base}  RSI {rsi:.2f}  {fmt_price(price)}")
            if not dry_run:
                try:
                    send_telegram(token, chat_id, msg)
                except Exception as e:  # noqa: BLE001
                    log(f"  Telegram fail ({base}): {e}")
        elif new_state == "bear" and old_state != "bear" and not is_first_seen:
            msg = bearish_msg(base, price, rsi)
            bearish.append((base, rsi))
            log(f"🔴 BEARISH {base}  RSI {rsi:.2f}  {fmt_price(price)}")
            if not dry_run:
                try:
                    send_telegram(token, chat_id, msg)
                except Exception as e:  # noqa: BLE001
                    log(f"  Telegram fail ({base}): {e}")

        # State update: bull/bear/neutral — is se dobara alert tab hi
        # aayega jab RSI wapas 43–57 ke beech aakar phir cross kare.
        state[base] = {"state": new_state, "rsi": round(rsi, 2),
                       "price": price, "updated_pkt": pkt_now_str()}

    if scanned == 0:
        # Batch ke KISI coin ka bhi data nahi mila — ye ek coin ka masla
        # nahi, exchange/API ka masla hai. Is liye error message banta hai.
        raise RuntimeError(
            f"is batch mein kisi coin ka data nahi mila (skip: {len(skipped)} coins)")

    save_state(state)
    next_batch = (batch_idx + 1) % num_batches
    save_rotation(next_batch, len(bases), num_batches)
    log(f"Batch {batch_idx + 1}/{num_batches} done — scanned {scanned}, "
        f"skipped {len(skipped)}, bullish: {len(bullish)}, bearish: {len(bearish)}. "
        f"Agla batch: {next_batch + 1}/{num_batches}.")

    # Har batch ke baad status bhi bhejo — signal ho ya na ho.
    if SEND_SUMMARY and not dry_run:
        try:
            send_telegram(
                token, chat_id,
                batch_summary_msg(batch_idx, num_batches, batch_bases,
                                  bullish, bearish, scanned, len(bases),
                                  skipped=len(skipped)),
            )
        except Exception as e:  # noqa: BLE001
            log(f"  Batch summary Telegram fail: {e}")
    elif dry_run:
        print("\n--- Batch summary (dry-run, Telegram nahi bheja) ---")
        print(batch_summary_msg(batch_idx, num_batches, batch_bases,
                                bullish, bearish, scanned, len(bases),
                                skipped=len(skipped))
               .replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", ""))
    return {"batch": batch_idx, "num_batches": num_batches,
            "bullish": len(bullish), "bearish": len(bearish), "scanned": scanned,
            "skipped": len(skipped)}


# ---------------- Main ----------------
def main():
    global BATCH_SIZE
    ap = argparse.ArgumentParser(description="Daily RSI-7 crossover scanner — Binance + Bitget + Gate.io, batched")
    ap.add_argument("--dry-run", action="store_true",
                    help="Telegram NAHI bhejega, sirf print karega (test ke liye)")
    ap.add_argument("--test-telegram", action="store_true",
                    help="Telegram par ek test message bhejega aur band ho jayega")
    ap.add_argument("--batch", type=int, default=None,
                    help="Sirf yeh batch number scan kare (0 se shuru). Default: rotation se agla batch.")
    ap.add_argument("--batch-size", type=int, default=BATCH_SIZE,
                    help=f"Ek batch mein kitne coins (default {BATCH_SIZE})")
    ap.add_argument("--all", action="store_true",
                    help="Ek hi run mein TAMAM coins scan kare (rotation nahi, test ke liye)")
    ap.add_argument("--loop", action="store_true",
                    help="PC/VM mode: hamesha chalta rahega — har batch ke baad 5 min sleep, phir agla batch")
    ap.add_argument("--interval", type=int, default=BATCH_INTERVAL_SEC,
                    help=f"--loop mein batches ke beech kitne seconds sleep (default {BATCH_INTERVAL_SEC} = 5 min)")
    args = ap.parse_args()

    BATCH_SIZE = args.batch_size

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if args.test_telegram:
        if not token or not chat_id:
            print("ERROR: TELEGRAM_BOT_TOKEN aur TELEGRAM_CHAT_ID set karein, phir --test-telegram chalaye.")
            sys.exit(1)
        send_telegram(token, chat_id,
                      "✅ <b>RSI Daily Scanner v3 test — OK</b>\n"
                      "Binance + Bitget + Gate.io, futures + spot, 100-coin batches.\n"
                      f"Time (PKT): {pkt_now_str()}")
        print("Test message Telegram par bhej diya gaya. ✅")
        return

    if not args.dry_run and (not token or not chat_id):
        print("ERROR: TELEGRAM_BOT_TOKEN aur TELEGRAM_CHAT_ID environment variables mein set karein.")
        print("Baghair in ke Telegram nahi bhej sakta. Test ke liye: python3 rsi_scanner_daily.py --dry-run")
        sys.exit(1)

    log(f"Scanner Daily start — Daily RSI {RSI_PERIOD}, Bull &gt; {BULL_LEVEL:.0f}, "
        f"Bear &lt; {BEAR_LEVEL:.0f}, Batch {BATCH_SIZE} coins, har {args.interval // 60} min")
    try:
        universe = build_universe()
        bases = get_all_bases(universe)
    except Exception as e:  # noqa: BLE001 - coin list hi na mile to bhi Telegram par batao
        notify_error(token, chat_id, "coin list lena", e, args.dry_run)
        sys.exit(1)

    if args.all:
        # Test mode: tamam coins ek hi run mein, batches mein tod kar.
        num_batches = max(1, math.ceil(len(bases) / BATCH_SIZE))
        for b in range(num_batches):
            try:
                run_one_batch(token, chat_id, bases, b, args.dry_run, universe)
            except Exception as e:  # noqa: BLE001
                notify_error(token, chat_id, f"Batch {b + 1}/{num_batches}", e, args.dry_run)
        return

    if args.loop:
        batch_idx = load_rotation()
        while True:
            try:
                run_one_batch(token, chat_id, bases, batch_idx, args.dry_run, universe)
            except Exception as e:  # noqa: BLE001 - ek batch fail ho to bhi Telegram par batao, agla phir bhi try karo
                notify_error(token, chat_id, f"Batch {batch_idx + 1} (loop)", e, args.dry_run)
            batch_idx = load_rotation()
            # List refresh: naye coins aa sakte hain — har cycle par dobara lao.
            if batch_idx == 0:
                try:
                    universe = build_universe()
                    bases = get_all_bases(universe)
                except Exception as e:  # noqa: BLE001
                    log(f"Universe refresh fail: {e}")
            log(f"Sleeping {args.interval // 60} min — phir agla batch...")
            time.sleep(args.interval)
        return

    # GitHub Actions mode (default): EK batch, phir exit — bot sleep, cron 5 min baad jagayega.
    batch_idx = args.batch if args.batch is not None else load_rotation()
    try:
        run_one_batch(token, chat_id, bases, batch_idx, args.dry_run, universe)
    except Exception as e:  # noqa: BLE001 - batch fail ho to bhi Telegram par batao, phir fail ho kar niklo
        notify_error(token, chat_id, f"Batch {batch_idx + 1}", e, args.dry_run)
        sys.exit(1)


if __name__ == "__main__":
    main()
