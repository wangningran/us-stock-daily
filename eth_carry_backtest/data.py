"""Data fetching + local cache. Every source is a free public API.

Produces one daily (UTC) table with columns:
    eth_close, eth_high      Hyperliquid ETH perp daily candles
    fund_bin, fund_hl        funding summed over the day (decimal, not annualized). Binance settles every 8h,
                             Hyperliquid every hour; both are summed per day, annualized = daily sum × 365
    steth_apy                Lido stETH APY (decimal)
    aave_apy                 Aave v3 USDC (Ethereum mainnet) supply APY
    susde_apy                sUSDe APY
    steth_peg                stETH / ETH price (1.0 = at par)
    susde_price              sUSDe USD price (real-price benchmark)
Prices (eth_close, eth_high) come from Hyperliquid, where the short sits.
"""
from __future__ import annotations

import io
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

UA = {"User-Agent": "carry-backtest/1.0"}
DAY_MS = 86_400_000

BINANCE = "https://fapi.binance.com"
BINANCE_VISION = "https://data.binance.vision/data/futures/um"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
LLAMA_YIELDS = "https://yields.llama.fi"
LLAMA_COINS = "https://coins.llama.fi"

STETH_TOKEN = "ethereum:0xae7ab96520DE3A18E5e111B5EaAb095312D7fE84"
ETH_COIN = "coingecko:ethereum"
SUSDE_TOKEN = "ethereum:0x9D39A5DE30e57443BfF2A8307A4256c8797A3497"

# DefiLlama pools: look up the highest-TVL match for (project, chain, symbol) in /pools; fall back to these IDs
POOLS = {
    "steth": dict(project="lido", chain="Ethereum", symbol="STETH",
                  fallback="747c1d2a-c668-4682-b9f9-296708a3dd90"),
    "aave": dict(project="aave-v3", chain="Ethereum", symbol="USDC",
                 fallback="aa70268e-4b52-42bf-a116-608b370f9501"),
    "susde": dict(project="ethena-usde", chain="Ethereum", symbol="SUSDE",
                  fallback="66985a81-9c51-46ca-9977-42b4fe7bc6df"),
}


def _get(url, params=None, retries=4):
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            if r.status_code == 429:
                time.sleep(2 ** i * 2)
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == retries - 1:
                raise
            time.sleep(2 ** i)


def _post(url, body, retries=4):
    for i in range(retries):
        try:
            r = requests.post(url, json=body, headers=UA, timeout=60)
            if r.status_code == 429:
                time.sleep(2 ** i * 2)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == retries - 1:
                raise
            time.sleep(2 ** i)


def _ms(d: datetime) -> int:
    return int(d.timestamp() * 1000)


def _to_day(ms_series) -> pd.Series:
    return pd.to_datetime(ms_series, unit="ms", utc=True).dt.floor("D").dt.tz_localize(None)


# ---------------------------------------------------------------- Binance
def binance_klines(start: datetime, end: datetime) -> pd.DataFrame:
    rows, cur = [], _ms(start)
    while cur < _ms(end):
        r = _get(f"{BINANCE}/fapi/v1/klines", dict(symbol="ETHUSDT", interval="1d",
                                                  startTime=cur, endTime=_ms(end), limit=1500)).json()
        if not r:
            break
        rows += r
        cur = r[-1][0] + DAY_MS
    df = pd.DataFrame(rows).iloc[:, :5]
    df.columns = ["t", "open", "high", "low", "close"]
    df["date"] = _to_day(df["t"])
    return (df.set_index("date")[["close", "high"]].astype(float)
            .rename(columns={"close": "eth_close", "high": "eth_high"}))


def binance_funding(start: datetime, end: datetime) -> pd.Series:
    rows, cur = [], _ms(start)
    while cur < _ms(end):
        r = _get(f"{BINANCE}/fapi/v1/fundingRate", dict(symbol="ETHUSDT", startTime=cur,
                                                       endTime=_ms(end), limit=1000)).json()
        if not r:
            break
        rows += r
        cur = r[-1]["fundingTime"] + 1
        if len(r) < 1000:
            break
    df = pd.DataFrame(rows)
    df["date"] = _to_day(df["fundingTime"])
    return df.assign(r=df["fundingRate"].astype(float)).groupby("date")["r"].sum().rename("fund_bin")


def _vision_months(start, end):
    m = datetime(start.year, start.month, 1)
    while m <= end:
        yield m
        m = datetime(m.year + (m.month == 12), m.month % 12 + 1, 1)


def _vision_csv(path: str) -> pd.DataFrame | None:
    r = requests.get(f"{BINANCE_VISION}/{path}", headers=UA, timeout=60)
    if r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        raw = z.read(z.namelist()[0]).decode()
    first = raw.splitlines()[0]
    return pd.read_csv(io.StringIO(raw), header=0 if first[0].isalpha() else None)


def binance_vision_fallback(start: datetime, end: datetime):
    """When the API is geo-blocked (HTTP 451/403), use the monthly archives on data.binance.vision. The latest month may be missing."""
    kl, fr = [], []
    for m in _vision_months(start, end):
        tag = m.strftime("%Y-%m")
        k = _vision_csv(f"monthly/klines/ETHUSDT/1d/ETHUSDT-1d-{tag}.zip")
        if k is not None:
            k = k.iloc[:, :5]
            k.columns = ["t", "open", "high", "low", "close"]
            kl.append(k)
        f = _vision_csv(f"monthly/fundingRate/ETHUSDT/ETHUSDT-fundingRate-{tag}.zip")
        if f is not None:
            f = f.iloc[:, [0, 2]] if f.shape[1] >= 3 else f
            f.columns = ["t", "r"]
            fr.append(f)
    k = pd.concat(kl)
    k["date"] = _to_day(pd.to_numeric(k["t"]))
    k = (k.set_index("date")[["close", "high"]].astype(float)
         .rename(columns={"close": "eth_close", "high": "eth_high"}))
    f = pd.concat(fr)
    f["date"] = _to_day(pd.to_numeric(f["t"]))
    f = f.groupby("date")["r"].sum().astype(float).rename("fund_bin")
    print(f"  [binance.vision] klines through {k.index.max().date()}, funding through {f.index.max().date()}")
    return k, f


# ---------------------------------------------------------------- Hyperliquid
def hyperliquid_funding(start: datetime, end: datetime) -> pd.Series:
    rows, cur, end_ms = [], _ms(start), _ms(end)
    while cur < end_ms:
        r = _post(HYPERLIQUID, {"type": "fundingHistory", "coin": "ETH",
                                "startTime": cur, "endTime": end_ms})
        if not r:
            break
        rows += r
        nxt = r[-1]["time"] + 1
        if nxt <= cur:
            break
        cur = nxt
        time.sleep(0.25)
    df = pd.DataFrame(rows).drop_duplicates("time")
    df["date"] = _to_day(df["time"])
    return df.assign(r=df["fundingRate"].astype(float)).groupby("date")["r"].sum().rename("fund_hl")


def hyperliquid_candles(start: datetime, end: datetime) -> pd.DataFrame:
    """ETH perp daily candles from Hyperliquid (the venue the short sits on)."""
    r = _post(HYPERLIQUID, {"type": "candleSnapshot",
                            "req": {"coin": "ETH", "interval": "1d", "startTime": _ms(start), "endTime": _ms(end)}})
    df = pd.DataFrame(r)
    df["date"] = _to_day(df["t"])
    return (df.set_index("date")[["c", "h"]].astype(float)
            .rename(columns={"c": "eth_close", "h": "eth_high"}))


# ---------------------------------------------------------------- DefiLlama
def resolve_pools() -> dict:
    ids = {k: v["fallback"] for k, v in POOLS.items()}
    try:
        pools = pd.DataFrame(_get(f"{LLAMA_YIELDS}/pools").json()["data"])
        for k, v in POOLS.items():
            m = pools[(pools.project == v["project"]) & (pools.chain == v["chain"])
                      & (pools.symbol.str.upper() == v["symbol"])]
            if len(m):
                ids[k] = m.sort_values("tvlUsd", ascending=False).iloc[0]["pool"]
    except Exception as e:  # noqa: BLE001
        print(f"  [defillama] /pools lookup failed, using fallback IDs: {e}")
    return ids


def llama_apy(pool_id: str, name: str) -> pd.Series:
    d = pd.DataFrame(_get(f"{LLAMA_YIELDS}/chart/{pool_id}").json()["data"])
    d["date"] = pd.to_datetime(d["timestamp"], utc=True).dt.floor("D").dt.tz_localize(None)
    return (d.groupby("date")["apy"].last() / 100).rename(name)


def llama_prices(coins: list[str], start: datetime, end: datetime) -> dict[str, pd.Series]:
    """Daily USD prices from DefiLlama coins, fetched in 180-day chunks."""
    raw = {c: [] for c in coins}
    for c in coins:  # one coin per request: the API rejects long multi-coin spans
        cur = start
        while cur < end:
            span = min(180, (end - cur).days + 1)
            r = _get(f"{LLAMA_COINS}/chart/{c}",
                     dict(start=int(cur.timestamp()), span=span, period="1d")).json()["coins"]
            key = next((k for k in r if k.lower() == c.lower()), None)
            if key:
                raw[c] += r[key]["prices"]
            cur += timedelta(days=span)
            time.sleep(0.3)

    out = {}
    for c, prices in raw.items():
        d = pd.DataFrame(prices)
        # snapshots land at 00:00 or 23:59; round to the nearest day so different coins line up
        d["date"] = pd.to_datetime(d["timestamp"], unit="s").dt.round("D")
        out[c] = d.groupby("date")["price"].last()
    return out


def steth_and_susde(start: datetime, end: datetime) -> tuple[pd.Series, pd.Series]:
    """stETH/ETH = stETH USD / ETH USD (same source, consistent basis); sUSDe USD price for the real-price benchmark."""
    p = llama_prices([STETH_TOKEN, ETH_COIN, SUSDE_TOKEN], start, end)
    peg = (p[STETH_TOKEN] / p[ETH_COIN]).dropna()
    susde = p[SUSDE_TOKEN].dropna()
    return peg.rename("steth_peg"), susde.rename("susde_price")


# ---------------------------------------------------------------- Assemble
def load_all(days: int, cache_dir: Path, refresh: bool = False) -> pd.DataFrame:
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"daily_{days}d.csv"
    if f.exists() and not refresh:
        print(f"Reading cache {f}")
        return pd.read_csv(f, index_col=0, parse_dates=True)

    end = datetime.now(timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days + 30)  # 30 extra days to warm up rolling averages

    print("Hyperliquid ETH daily candles (price used for the backtest) ...")
    k = hyperliquid_candles(start, end)
    print("Binance funding (for the venue comparison) ...")
    try:
        fb = binance_funding(start, end)
    except requests.HTTPError as e:
        print(f"  Binance API unavailable ({e}), falling back to data.binance.vision")
        _, fb = binance_vision_fallback(start, end)
    print("Hyperliquid funding (hourly, paginated) ...")
    fh = hyperliquid_funding(start, end)
    print("DefiLlama pool yields ...")
    ids = resolve_pools()
    print(f"  pool IDs: {ids}")
    apys = [llama_apy(ids["steth"], "steth_apy"), llama_apy(ids["aave"], "aave_apy"),
            llama_apy(ids["susde"], "susde_apy")]
    print("stETH/ETH and sUSDe prices ...")
    peg, susde = steth_and_susde(start, end)

    df = k.join([fb, fh, *apys, peg, susde], how="left")
    df = df[(df.index >= start) & (df.index < end)]  # drop today's unfinished candle
    # keep only the window every series covers, so no scenario runs on filled-in data at the edges
    need = ["fund_bin", "fund_hl", "steth_apy", "aave_apy", "susde_apy", "steth_peg", "susde_price"]
    first = max(df[c].first_valid_index() for c in need)
    last = min(df[c].last_valid_index() for c in need)
    for c in need:
        if df[c].last_valid_index() == last:
            print(f"  common window ends {last.date()} (limited by {c})")
            break
    df = df.loc[first:last]
    df = clean(df)
    df.to_csv(f)
    print(f"Cached to {f}: {len(df)} days, {df.index.min().date()} → {df.index.max().date()}")
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_index()
    for c in ["steth_apy", "aave_apy", "susde_apy", "steth_peg", "susde_price"]:
        miss = df[c].isna().sum()
        if miss:
            print(f"  {c}: {miss} missing days, forward-filled")
        df[c] = df[c].ffill().bfill()
    for c in ["fund_bin", "fund_hl"]:
        miss = df[c].isna().sum()
        if miss:
            print(f"  {c}: {miss} missing days, treated as 0")
        df[c] = df[c].fillna(0.0)
    df["steth_peg"] = df["steth_peg"].clip(upper=1.0005)  # quote noise: stETH does not trade at a lasting premium
    return df


# ---------------------------------------------------------------- Synthetic data (offline testing)
def synthetic(days: int = 760, seed: int = 7) -> pd.DataFrame:
    """Not real market data. Only for exercising the engine: includes a negative-funding stretch, an ETH rally and a stETH depeg."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(end=pd.Timestamp.utcnow().tz_localize(None).normalize() - pd.Timedelta(days=1),
                        periods=days, freq="D")
    ret = rng.normal(0.0002, 0.035, days)
    ret[400:430] += 0.012                       # ~40% rally over one month
    close = 3500 * np.exp(np.cumsum(ret))
    high = close * (1 + np.abs(rng.normal(0, 0.02, days)))
    f_ann = np.empty(days)
    x = 0.08
    for i in range(days):
        target = -0.06 if 250 <= i < 280 else (0.25 if 400 <= i < 440 else 0.07)
        x += 0.15 * (target - x) + rng.normal(0, 0.03)
        f_ann[i] = x
    hl_ann = f_ann + 0.02 + rng.normal(0, 0.03, days)
    peg = 1 - np.abs(rng.normal(0, 0.0007, days))
    peg[550:562] -= np.r_[np.linspace(0, 0.014, 6), np.linspace(0.014, 0, 6)]
    return pd.DataFrame(dict(
        eth_close=close, eth_high=high,
        fund_bin=f_ann / 365, fund_hl=hl_ann / 365,
        steth_apy=0.03 + rng.normal(0, 0.002, days),
        aave_apy=np.clip(0.05 + 0.02 * np.sin(np.arange(days) / 90) + rng.normal(0, 0.004, days), 0.01, None),
        susde_apy=np.clip(f_ann * 0.6 + 0.02, 0.0, None),
        steth_peg=peg,
        susde_price=1.1 * np.cumprod(1 + np.clip(f_ann * 0.6 + 0.02, 0.0, None) / 365),
    ), index=idx)
