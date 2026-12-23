"""All prices below are invented round numbers, used only to check the arithmetic."""
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import market
import nav
import register as reg
import update

REGISTER = Path(__file__).parent / "template.xlsx"
D = [date(2026, 3, 2) + timedelta(days=i) for i in range(5)]


def series(symbol, currency, closes, **extra):
    c = dict(zip(D, closes))
    return market.Series(symbol, currency, c, low=dict(c), high=dict(c), **extra)


def book(tmp_path, rows, dividends=(), etf=(100, 0.8)):
    wb = openpyxl.load_workbook(REGISTER)
    ws = wb["Trades"]
    wb["Parameters"]["B2"] = datetime(2026, 3, 2)
    ws["B2"], ws["V2"], ws["W2"] = datetime(2026, 3, 2), etf[0], etf[1]
    for r, row in enumerate(rows, 3):
        for column, value in row.items():
            ws[f"{column}{r}"] = value
    for r, row in enumerate(dividends, 2):
        for c, value in enumerate(row, 1):
            wb["Dividends"].cell(r, c, value)
    path = tmp_path / "register.xlsx"
    wb.save(path)
    return path


def buy(day, ticker, exchange, country, currency, quantity, price, fx, kind="BUY", etf=(100, 0.8), **more):
    return {"A": f"{kind}-{ticker}", "B": datetime(day.year, day.month, day.day), "C": kind, "D": ticker,
            "E": ticker, "G": exchange, "H": country, "I": currency, "J": quantity, "K": price, "L": fx,
            "V": etf[0], "W": etf[1], **more}


def flat_fx(**rates):
    return {c: {d: r for d in D} for c, r in {"CHF": 1.0, "USD": 0.8, **rates}.items()}


def test_etf_only_tracks_benchmark_minus_entry_costs(tmp_path):
    r = reg.load(book(tmp_path, []))
    out = nav.compute(r, {"SWDA": series("SWDA.SW", "USD", [100, 110, 121, 121, 121])}, flat_fx())
    # floor(99,000 / 80) = 1237 units; cost = 0.05% x 123,700 x 0.8 + max(0.2bp, 2) = 49.48 + 2 (minimum ETF fee not reached)
    assert out.days[0]["nav_chf"] == pytest.approx(100_000 - 51.48)
    assert out.days[1]["nav_chf"] == pytest.approx(100_000 - 51.48 + 1237 * 8)
    assert [d["benchmark"] for d in out.days[:3]] == [100, 110, 121]


def test_matches_the_excel_formulas(tmp_path):
    rows = [buy(D[0], "BBB", "NASDAQ", "US", "USD", 100, 150, 0.8),
            buy(D[0], "DDD", "PARIS", "FR", "EUR", 60, 60, 0.95),
            buy(D[1], "AAA", "SIX", "CH", "CHF", 40, 100, 1),
            buy(D[1], "BBB", "NASDAQ", "US", "USD", 30, 150, 0.8),
            buy(D[2], "CCC", "LSE", "GB", "GBP", 200, 20, 1.1),
            buy(D[2], "DDD", "PARIS", "FR", "EUR", 50, 60, 0.95, M=12.5),
            buy(D[3], "BBB", "NASDAQ", "US", "USD", 10, 150, 0.8, kind="SELL")]
    path = book(tmp_path, rows)
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", tmp_path / "calc", path],
                   check=True, capture_output=True)
    calc = openpyxl.load_workbook(tmp_path / "calc" / "register.xlsx", data_only=True)["Trades"]
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5), "AAA": series("A", "CHF", [100] * 5),
              "BBB": series("B", "USD", [150] * 5), "CCC": series("C", "GBP", [20] * 5),
              "DDD": series("D", "EUR", [60] * 5)}
    out = nav.compute(reg.load(path), prices, flat_fx(GBP=1.1, EUR=0.95))
    assert [t["etf_units"] for t in out.trades] == [calc[f"X{r}"].value for r in range(3, 10)]
    assert out.launch["bps"] == round(calc["Y2"].value / 10)
    assert [t["costs_chf"] for t in out.trades] == [
        pytest.approx(calc[f"T{r}"].value + calc[f"Z{r}"].value, abs=0.01) for r in range(3, 10)]
    assert out.days[-1]["cash_weight"] * out.days[-1]["nav_chf"] == pytest.approx(calc["AC9"].value, abs=0.1)
    assert out.warnings == []


def test_opening_purchases_are_paid_from_the_starting_cash(tmp_path):
    path = book(tmp_path, [buy(D[0], "BBB", "NASDAQ", "US", "USD", 500, 50, 0.8)])
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5), "BBB": series("B", "USD", [50] * 5)}
    out = nav.compute(reg.load(path), prices, flat_fx())
    # 500 x 50 x 0.8 = 20,000; costs: 500 x USD 0.005 x 0.8 + CHF 2 conversion = 4.
    # ETF: floor((99,000 - 20,004) / 80) = 987 units, nothing sold to fund the stock.
    assert (out.trades[0]["bps"], out.trades[0]["costs_chf"], out.trades[0]["etf_units"]) == (2000, 4.0, 0)
    assert out.launch["bps"] == round(987 * 80 / 10)


def test_split_does_not_move_nav(tmp_path):
    path = book(tmp_path, [buy(D[1], "BBB", "NASDAQ", "US", "USD", 30, 150, 0.8)])
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5),
              "BBB": series("B", "USD", [150, 150, 150, 75, 75], splits={D[3]: 2.0})}
    out = nav.compute(reg.load(path), prices, flat_fx())
    assert out.days[2]["nav_chf"] == out.days[4]["nav_chf"]


def dividend_case(tmp_path, lines):
    path = book(tmp_path, [buy(D[0], "BBB", "NASDAQ", "US", "USD", 100, 50, 0.8)], lines)
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5),
              "BBB": series("B", "USD", [50, 50, 49, 49, 49], dividends={D[2]: 1.0})}
    return nav.compute(reg.load(path), prices, flat_fx())


def test_dividend_booked_once_on_ex_date(tmp_path):
    auto = dividend_case(tmp_path, [])
    # 100 shares: price -80 CHF, dividend +80 less 15% WHT
    assert auto.days[2]["nav_chf"] - auto.days[1]["nav_chf"] == pytest.approx(-12)
    typed = dividend_case(tmp_path, [(datetime(2026, 3, 20), "BBB", "US", "USD", 100, 1.0, 0.8)])
    assert [d["nav_chf"] for d in typed.days] == [d["nav_chf"] for d in auto.days]
    assert len(auto.warnings) == 1 and not typed.warnings


def test_errors_and_warnings(tmp_path):
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5), "BBB": series("B", "USD", [150] * 5)}
    typo = book(tmp_path, [buy(D[1], "BBB", "NASDAQ", "US", "USD", 30, 105, 0.8)])
    assert "outside the range" in nav.compute(reg.load(typo), prices, flat_fx()).warnings[0]
    short = book(tmp_path, [buy(D[1], "BBB", "NASDAQ", "US", "USD", 30, 150, 0.8, kind="SELL")])
    with pytest.raises(reg.RegisterError, match="only 0 held"):
        nav.compute(reg.load(short), prices, flat_fx())
    prices["BBB"].currency = "EUR"
    with pytest.raises(reg.RegisterError, match="trades in EUR"):
        nav.compute(reg.load(typo), prices, flat_fx())


def test_yahoo_parsing_pence_and_split():
    stamp = [int(datetime(2026, 3, d, 8, tzinfo=market.timezone.utc).timestamp()) for d in (2, 3)]
    quote = {"close": [1000, 1010], "low": [990, None], "high": [1005, 1015]}
    s = market.parse_yahoo("X.L", {"chart": {"result": [{
        "meta": {"currency": "GBp", "gmtoffset": 0}, "timestamp": stamp, "indicators": {"quote": [quote]},
        "events": {"splits": {"1": {"date": stamp[1], "numerator": 2, "denominator": 1}}}}]}})
    assert s.currency == "GBP" and s.close == {D[0]: pytest.approx(20), D[1]: pytest.approx(10.1)}


def test_ecb_cross_rates(monkeypatch):
    text = "CURRENCY,TIME_PERIOD,OBS_VALUE\nCHF,2026-03-02,0.9\nUSD,2026-03-02,1.2\n"
    monkeypatch.setattr(market, "_get", lambda url: text)
    fx = market.fetch_fx({"USD"}, D[0], D[0])
    assert fx["USD"][D[0]] == pytest.approx(0.75) and fx["EUR"][D[0]] == 0.9


def test_full_run_logs_revisions(tmp_path, monkeypatch):
    path = book(tmp_path, [])
    closes = [100, 110, 121, 121, 121]
    monkeypatch.setattr(market, "fetch_prices", lambda s, a, b: series(s, "USD", closes))
    monkeypatch.setattr(market, "fetch_fx", lambda c, a, b: flat_fx())
    out = tmp_path / "data"
    update.run(path, out, date(2026, 3, 10))
    update.run(path, out, date(2026, 3, 11))
    assert not (out / "revisions.csv").exists()
    closes[1] = 111
    update.run(path, out, date(2026, 3, 12))
    assert "2026-03-03,portfolio" in (out / "revisions.csv").read_text()


def test_latest_close_taken_from_quote_when_history_is_empty():
    stamp = [int(datetime(2026, 3, d, 8, tzinfo=market.timezone.utc).timestamp()) for d in (2, 3)]
    quote = {"close": [100, None], "low": [99, None], "high": [101, None]}
    s = market.parse_yahoo("X", {"chart": {"result": [{
        "meta": {"currency": "CHF", "gmtoffset": 0, "regularMarketPrice": 102, "regularMarketTime": stamp[1] + 30000},
        "timestamp": stamp, "indicators": {"quote": [quote]}}]}})
    assert s.close == {D[0]: 100, D[1]: 102}


def test_launch_on_a_closed_day_uses_the_last_close(tmp_path):
    wb = openpyxl.load_workbook(book(tmp_path, [], etf=(None, None)))
    wb["Trades"]["B2"] = datetime(2026, 3, 4)
    wb.save(tmp_path / "r.xlsx")
    etf = series("SWDA.SW", "USD", [100, 110, 0, 121, 121])
    for values in (etf.close, etf.low, etf.high):
        del values[D[2]]
    out = nav.compute(reg.load(tmp_path / "r.xlsx"), {"SWDA": etf}, flat_fx())
    assert out.days[0]["date"] == "2026-03-04"
    assert out.days[1]["benchmark"] == pytest.approx(110)


def test_return_of_each_purchase(tmp_path):
    path = book(tmp_path, [
        buy(D[0], "BBB", "NASDAQ", "US", "USD", 100, 50, 0.8, M=0),
        buy(D[1], "BBB", "NASDAQ", "US", "USD", 100, 60, 0.8, M=100),
        buy(D[3], "BBB", "NASDAQ", "US", "USD", 100, 40, 0.8, kind="SELL", M=0)])
    prices = {"SWDA": series("SWDA.SW", "USD", [100, 100, 100, 100, 110]),
              "BBB": series("B", "USD", [50, 60, 40, 40, 45], splits={D[2]: 2.0}, dividends={D[2]: 1.0})}
    out = nav.compute(reg.load(path), prices, flat_fx())
    # After the split each lot holds 200 shares. Dividend: 200 x 0.8 x 0.85 = 136 a lot.
    # The sale takes 50 shares of each: 50 x 40 x 0.8 = 1,600. The other 150 are worth 150 x 45 x 0.8 = 5,400.
    assert out.trades[0]["return_pct"] == pytest.approx((5400 + 1600 + 136) / 4000 * 100 - 100, abs=0.01)
    assert out.trades[1]["return_pct"] == pytest.approx((5400 + 1600 + 136) / 4900 * 100 - 100, abs=0.01)
    # Sold: 100 shares for 3,200, bought for (4,000 + 4,900) / 4, with 68 of dividends.
    assert out.trades[2]["return_pct"] == pytest.approx((3200 + 68) / 2225 * 100 - 100, abs=0.01)
    assert out.holdings["BBB"]["return_pct"] == pytest.approx((2 * 7136) / 8900 * 100 - 100, abs=0.01)
    assert out.holdings["SWDA"]["return_pct"] == out.launch["return_pct"]
    # Opening ETF: (99,000 - 4,000 of stock) / 80 = 1,187 units, for 94,960 plus 49.48 of costs, now at 110.
    assert out.launch["return_pct"] == pytest.approx(1187 * 88 / 95009.48 * 100 - 100, abs=0.01)
    assert (out.launch["price"], out.launch["price_date"]) == (100, "2026-03-02")


def test_return_of_a_closed_position_stays_fixed(tmp_path):
    path = book(tmp_path, [
        buy(D[0], "BBB", "NASDAQ", "US", "USD", 100, 50, 0.8, M=0),
        buy(D[1], "BBB", "NASDAQ", "US", "USD", 100, 60, 0.8, kind="SELL", M=0)])
    prices = {"SWDA": series("SWDA.SW", "USD", [100] * 5), "BBB": series("B", "USD", [50, 60, 1, 1, 1])}
    out = nav.compute(reg.load(path), prices, flat_fx())
    assert [t["return_pct"] for t in out.trades] == [pytest.approx(20), pytest.approx(20)]


def test_published_day_survives_a_gap_in_the_history(tmp_path, monkeypatch):
    path, out = book(tmp_path, []), tmp_path / "data"
    monkeypatch.setattr(market, "fetch_fx", lambda c, a, b: flat_fx())
    quoted = series("SWDA.SW", "USD", [100, 110, 121], from_quote={D[2]})
    monkeypatch.setattr(market, "fetch_prices", lambda s, a, b: quoted)
    update.run(path, out, D[3])
    gap = series("SWDA.SW", "USD", [100, 110, 121, 130])
    del gap.close[D[2]]
    monkeypatch.setattr(market, "fetch_prices", lambda s, a, b: gap)
    days = update.run(path, out, D[4]).days
    assert [d["benchmark"] for d in days] == [100, 110, 121, 130]
    assert not (out / "revisions.csv").exists()
    # Once the history holds the day, it is no longer kept.
    full = series("SWDA.SW", "USD", [100, 110, 121, 130])
    monkeypatch.setattr(market, "fetch_prices", lambda s, a, b: full)
    update.run(path, out, D[4])
    assert (out / "kept_closes.json").read_text() == "{}\n"


def test_contributions_add_up_to_the_return(tmp_path):
    path = book(tmp_path, [
        buy(D[0], "BBB", "NASDAQ", "US", "USD", 100, 50, 0.8, M=0),
        buy(D[1], "AAA", "SIX", "CH", "CHF", 40, 100, 1, M=0),
        buy(D[2], "BBB", "NASDAQ", "US", "USD", 100, 60, 0.8, kind="SELL", M=0)])
    prices = {"SWDA": series("SWDA.SW", "USD", [100, 100, 100, 110, 110]),
              "AAA": series("A", "CHF", [100, 100, 100, 100, 90]), "BBB": series("B", "USD", [50, 60, 60, 1, 1])}
    out = nav.compute(reg.load(path), prices, flat_fx())
    # Two of the five days are moved to the next month, to check the split.
    days = [{**d, "date": day} for d, day in zip(out.days, ["2026-03-27", "2026-03-30", "2026-03-31", "2026-04-01", "2026-04-02"])]
    result = update.contributions(days, out.gains, 100_000)
    total = result["since_start"]
    # BBB: bought for 4,000 and sold for 4,800, then no longer moves. AAA: 40 shares x -10.
    assert (total["BBB"], total["AAA"]) == (pytest.approx(0.8), pytest.approx(-0.4))
    assert sum(total.values()) == pytest.approx(days[-1]["nav_chf"] / 1000 - 100, abs=0.001)
    march, april = result["months"]["2026-03"], result["months"]["2026-04"]
    assert (march["BBB"], april["BBB"], march["AAA"]) == (pytest.approx(0.8), 0, 0)
    assert sum(april.values()) == pytest.approx((days[-1]["nav_chf"] / days[2]["nav_chf"] - 1) * 100, abs=0.001)
