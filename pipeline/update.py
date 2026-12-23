"""Daily job: register + market data -> data/nav.csv and data/portfolio.json.

Usage: python update.py trade_register.xlsx [--out data]
If anything is missing the job stops before writing, and the site keeps the
last valid data.
"""
import argparse
import csv
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import market
import nav
import register as reg

REVISION_TOLERANCE = 0.0001  # 1 bp on a past point of the index


def log_revisions(out_dir, days, today):
    """Any past point that moves is recorded, never changed silently."""
    path = out_dir / "nav.csv"
    if not path.exists():
        return []
    new = {d["date"]: d for d in days}
    with path.open(newline="") as f:
        old = {row["date"]: row for row in csv.DictReader(f)}
    revisions = []
    for day, row in old.items():
        for name in ("portfolio", "benchmark"):
            before = float(row[name])
            after = new[day][name] if day in new else None
            if after is None or abs(after / before - 1) > REVISION_TOLERANCE:
                revisions.append([today.isoformat(), day, name, before, after])
    for day in new:
        if day not in old and day < max(old):
            revisions.append([today.isoformat(), day, "added", None, new[day]["portfolio"]])
    return revisions


def keep_closes(out_dir, prices, end):
    """Remembers closes that the price history does not hold yet.

    Yahoo gives the latest close as a quote and can leave it out of the history
    for days. Without this, a published day would vanish at the next run. The
    history wins as soon as it has the day.
    """
    path = out_dir / "kept_closes.json"
    kept = json.loads(path.read_text()) if path.exists() else {}
    result = {}
    for series in prices.values():
        for day, close in kept.get(series.symbol, {}).items():
            day = date.fromisoformat(day)
            if day <= end and (day not in series.close or day in series.from_quote):
                series.close[day] = close
                series.from_quote.add(day)
        pending = {d.isoformat(): series.close[d] for d in sorted(series.from_quote) if d in series.close}
        if pending:
            result[series.symbol] = pending
    return path, result


def group(holdings, key):
    totals = {}
    for holding in holdings.values():
        totals[holding[key]] = totals.get(holding[key], 0) + holding["bps"]
    return dict(sorted(totals.items(), key=lambda item: -item[1]))


def contributions(days, gains, start_nav):
    """Points of return brought by each line, since the start and for each month.

    No money goes in or out, so the lines add up to the return of the portfolio.
    """
    def points(now, before, nav_before):
        return {t: round((gain - before.get(t, 0)) / nav_before * 100, 4) for t, gain in now.items()}

    ends = {day["date"][:7]: (gain, day["nav_chf"]) for day, gain in zip(days, gains)}
    months, before, nav_before = {}, {}, start_nav
    for month, (gain, nav_end) in ends.items():
        months[month] = points(gain, before, nav_before)
        before, nav_before = gain, nav_end
    return {"since_start": points(gains[-1], {}, start_nav), "months": months}


def run(register_path, out_dir, today):
    book = reg.load(register_path)
    end = today - timedelta(days=1)  # previous close only
    if book.start > end:
        raise reg.RegisterError(f"Start date {book.start} has no close yet")
    symbols = {book.etf: market.yahoo_symbol(book.etf, book.etf_exchange)}
    for trade in book.trades[1:]:
        symbols[trade.ticker] = market.yahoo_symbol(trade.ticker, trade.exchange)
    prices = {t: market.fetch_prices(s, book.start, end) for t, s in symbols.items()}
    fx = market.fetch_fx({book.etf_currency} | {t.currency for t in book.trades[1:]}
                         | {d.currency for d in book.dividends}, book.start, end)
    out_dir.mkdir(parents=True, exist_ok=True)
    kept_path, kept = keep_closes(out_dir, prices, end)
    result = nav.compute(book, prices, fx)

    revisions = log_revisions(out_dir, result.days, today)
    if revisions:
        path = out_dir / "revisions.csv"
        is_new = not path.exists()
        with path.open("a", newline="") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(["run_date", "date", "series", "old", "new"])
            writer.writerows(revisions)
        result.warnings.append(f"{len(revisions)} past point(s) revised, see revisions.csv")
    kept_path.write_text(json.dumps(kept, indent=1) + "\n")
    with (out_dir / "nav.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=result.days[0].keys())
        writer.writeheader()
        writer.writerows(result.days)
    (out_dir / "portfolio.json").write_text(json.dumps({
        "as_of": result.days[-1]["date"],
        "benchmark": "MSCI World (iShares Core MSCI World UCITS ETF, in CHF, after 0.20% TER)",
        "series": [[d["date"], d["portfolio"], d["benchmark"]] for d in result.days],
        "holdings": result.holdings,
        "exposure": {key: group(result.holdings, key) for key in ("sector", "country", "currency")},
        "contribution": contributions(result.days, result.gains, book.start_nav),
        "launch": result.launch, "trades": result.trades, "corrections": book.corrections}, indent=1))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register")
    parser.add_argument("--out", default="data", type=Path)
    args = parser.parse_args()
    try:
        result = run(args.register, args.out, datetime.now(timezone.utc).date())
    except (reg.RegisterError, market.MarketDataError) as error:
        sys.exit(f"STOPPED, nothing published: {error}")
    last = result.days[-1]
    print(f"{last['date']}  NAV CHF {last['nav_chf']:,.2f}  portfolio {last['portfolio'] - 100:+.2f}%  "
          f"MSCI World {last['benchmark'] - 100:+.2f}%")
    for warning in result.warnings:
        print("CHECK:", warning)


if __name__ == "__main__":
    main()
