"""Market data: daily closes from Yahoo Finance, FX from the ECB reference rates.

Nothing is ever estimated here: if a source does not answer or does not hold a
value, MarketDataError is raised and the previously published data stays as is.
"""
import csv
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
ECB = "https://data-api.ecb.europa.eu/service/data/EXR/"

# Register "Exchange" value -> Yahoo suffix.
SUFFIX = {
    "SIX": ".SW", "SWISS": ".SW", "EBS": ".SW",
    "NYSE": "", "NASDAQ": "", "AMEX": "", "US": "",
    "XETRA": ".DE", "IBIS": ".DE",
    "LSE": ".L", "LONDON": ".L",
    "PARIS": ".PA", "SBF": ".PA", "EURONEXT PARIS": ".PA",
    "AMSTERDAM": ".AS", "AEB": ".AS", "EURONEXT AMSTERDAM": ".AS",
    "BRUSSELS": ".BR", "EURONEXT BRUSSELS": ".BR",
    "MILAN": ".MI", "BVME": ".MI", "MADRID": ".MC", "BM": ".MC",
    "VIENNA": ".VI", "VSE": ".VI",
    "STOCKHOLM": ".ST", "SFB": ".ST", "COPENHAGEN": ".CO", "CSE": ".CO",
    "OSLO": ".OL", "OSE": ".OL", "HELSINKI": ".HE",
    "TOKYO": ".T", "TSE": ".T", "HONG KONG": ".HK", "SEHK": ".HK",
    "TORONTO": ".TO", "TSX": ".TO",
}
# Yahoo quotes some markets in hundredths of the currency.
MINOR_UNITS = {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}


class MarketDataError(Exception):
    pass


@dataclass
class Series:
    symbol: str
    currency: str
    close: dict                                   # date -> close actually traded that day
    low: dict = field(default_factory=dict)
    high: dict = field(default_factory=dict)
    dividends: dict = field(default_factory=dict)  # ex-date -> gross per share
    splits: dict = field(default_factory=dict)     # date -> ratio (2.0 for a 2-for-1)
    from_quote: set = field(default_factory=set)   # dates taken from the last price, not the history


def yahoo_symbol(ticker, exchange):
    ticker = str(ticker).strip().upper()
    if "." in ticker and "." + ticker.rsplit(".", 1)[1] in SUFFIX.values():
        return ticker
    key = str(exchange or "").strip().upper()
    if key not in SUFFIX:
        raise MarketDataError(f"{ticker}: unknown exchange '{exchange}'; known: {', '.join(SUFFIX)}")
    if SUFFIX[key] == ".HK":
        ticker = ticker.zfill(4)
    return ticker.replace(".", "-") + SUFFIX[key]


def _get(url, tries=4):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode()
        except (urllib.error.URLError, TimeoutError) as error:
            permanent = isinstance(error, urllib.error.HTTPError) and error.code not in (429, 500, 502, 503, 504)
            if permanent or attempt == tries - 1:
                raise MarketDataError(f"{url}: {error}") from error
            time.sleep(5 * 3 ** attempt)


def parse_yahoo(symbol, payload):
    results = (payload.get("chart") or {}).get("result")
    if not results:
        raise MarketDataError(f"{symbol}: no data returned by Yahoo")
    result = results[0]
    meta = result["meta"]
    offset = meta.get("gmtoffset", 0)
    scale = 0.01 if meta["currency"] in MINOR_UNITS else 1.0

    def day(timestamp):
        return datetime.fromtimestamp(timestamp + offset, timezone.utc).date()

    events = result.get("events") or {}
    splits = {day(s["date"]): s["numerator"] / s["denominator"]
              for s in (events.get("splits") or {}).values()}

    def undo_splits(value, on):
        # Yahoo restates past prices for later splits; go back to what was traded.
        for split_day, ratio in splits.items():
            if split_day > on:
                value *= ratio
        return value * scale

    quote = result["indicators"]["quote"][0]
    series = {"close": {}, "low": {}, "high": {}}
    for i, timestamp in enumerate(result.get("timestamp") or []):
        for name, values in series.items():
            if quote[name][i] is not None:
                values[day(timestamp)] = undo_splits(quote[name][i], day(timestamp))
    # Yahoo often leaves the latest close empty in the history for a day or more
    # but gives it as the last price, stamped after the closing auction.
    from_quote = set()
    last_day = day(meta["regularMarketTime"]) if meta.get("regularMarketTime") else None
    if last_day and last_day not in series["close"] and meta.get("regularMarketPrice"):
        series["close"][last_day] = meta["regularMarketPrice"] * scale
        from_quote.add(last_day)
    if not series["close"]:
        raise MarketDataError(f"{symbol}: Yahoo returned no close")
    dividends = {day(d["date"]): undo_splits(d["amount"], day(d["date"]))
                 for d in (events.get("dividends") or {}).values()}
    return Series(symbol, MINOR_UNITS.get(meta["currency"], meta["currency"]),
                  dividends=dividends, splits=splits, from_quote=from_quote, **series)


def fetch_prices(symbol, start, end):
    """Daily series from `start` to `end` inclusive."""
    def epoch(d):
        return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())
    # The range runs to now, so that recent splits are seen and undone.
    query = urllib.parse.urlencode({
        "period1": epoch(start - timedelta(days=10)), "period2": int(time.time()),
        "interval": "1d", "events": "div,splits"})
    series = parse_yahoo(symbol, json.loads(_get(YAHOO + urllib.parse.quote(symbol) + "?" + query)))
    for values in (series.close, series.low, series.high):
        for d in [d for d in values if d > end]:
            del values[d]
    return series


def parse_ecb(text):
    rates = {}
    for row in csv.DictReader(io.StringIO(text)):
        if row["OBS_VALUE"]:
            rates.setdefault(row["CURRENCY"], {})[date.fromisoformat(row["TIME_PERIOD"])] = float(row["OBS_VALUE"])
    return rates


def fetch_fx(currencies, start, end):
    """{currency: {date: CHF per 1 unit}}, crossed through the euro."""
    wanted = sorted((set(currencies) | {"CHF"}) - {"EUR"})
    url = (f"{ECB}D.{'+'.join(wanted)}.EUR.SP00.A?startPeriod={start - timedelta(days=10)}"
           f"&endPeriod={end}&format=csvdata")
    per_eur = parse_ecb(_get(url))
    missing = [c for c in wanted if c not in per_eur]
    if missing:
        raise MarketDataError(f"ECB has no rate for {', '.join(missing)}")
    chf = per_eur["CHF"]
    fx = {"CHF": {d: 1.0 for d in chf}, "EUR": dict(chf)}
    for currency in wanted:
        if currency != "CHF":
            fx[currency] = {d: chf[d] / v for d, v in per_eur[currency].items() if d in chf}
    return fx
