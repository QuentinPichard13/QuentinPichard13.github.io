"""Daily NAV and time-weighted return of the model portfolio, in CHF."""
import math
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from register import RegisterError

STALE_DAYS = 7          # calendar days without a close before a price is flagged
FX_TOLERANCE = 0.015    # typed FX rate vs ECB
PRICE_TOLERANCE = 0.005  # typed price vs the day's low/high
DIVIDEND_WINDOW = 75    # days between ex-date and pay date


class Lookup:
    """Last known value on or before a date. Never looks ahead."""

    def __init__(self, values, label):
        self.values, self.days, self.label = values, sorted(values), label

    def at(self, day):
        i = bisect_right(self.days, day)
        if not i:
            raise RegisterError(f"{self.label}: no data on or before {day}")
        return self.values[self.days[i - 1]], self.days[i - 1]


@dataclass
class Result:
    days: list = field(default_factory=list)      # one dict per valuation day
    holdings: dict = field(default_factory=dict)  # ticker -> closing state
    gains: list = field(default_factory=list)     # per valuation day, ticker -> gain in CHF since the start
    trades: list = field(default_factory=list)
    launch: dict = field(default_factory=dict)    # the opening ETF purchase
    warnings: list = field(default_factory=list)


def commission(register, currency, quantity, gross):
    rate, minimum, per_share, cap = register.fees.get(currency, (None,) * 4)
    if per_share:
        return min(max(per_share * quantity, minimum), cap * gross)
    if rate is None or minimum is None:
        raise RegisterError(f"IBKR fee grid not filled for {currency} (Parameters sheet)")
    return max(rate * gross, minimum)


def fx_fee(register, amount_chf):
    return max(register.fx_rate * amount_chf, register.fx_min)


def share_out(lots, amount):
    """Splits an amount received for a stock between its lots, by number of shares."""
    total = sum(lot["units"] for lot in lots)
    for lot in lots:
        if total:
            lot["received"] += amount * lot["units"] / total


def total_return(lots, value):
    """Percentage gained on what was paid, for shares now worth `value`."""
    return round(((value + sum(lot["received"] for lot in lots)) / sum(lot["paid"] for lot in lots) - 1) * 100, 2)


def close_part(lots, share, proceeds):
    """Sells the same share of every lot; returns the gain on the part sold, with its dividends."""
    cost = share * sum(lot["cost_held"] for lot in lots)
    dividends = share * sum(lot["dividends_held"] for lot in lots)
    share_out(lots, proceeds)
    for lot in lots:
        for key in ("units", "cost_held", "dividends_held"):
            lot[key] *= 1 - share
    return round(((proceeds + dividends) / cost - 1) * 100, 2)


def compute(register, prices, fx):
    """prices: {ticker: market.Series}; fx: {currency: {date: CHF per unit}}."""
    out = Result()
    warn = out.warnings.append
    etf = register.etf
    close = {t: Lookup(s.close, t) for t, s in prices.items()}
    rate = {c: Lookup(v, f"FX {c}") for c, v in fx.items()}
    info = {t.ticker: t for t in register.trades if t.ticker}
    currency = {etf: register.etf_currency, **{t: x.currency for t, x in info.items()}}
    for ticker, expected in currency.items():
        if prices[ticker].currency != expected:
            raise RegisterError(f"{ticker}: register says {expected}, "
                                f"{prices[ticker].symbol} trades in {prices[ticker].currency}")

    def checked_fx(typed, cur, trade):
        official = rate[cur].at(trade.date)[0]
        if typed is None:
            return official
        if abs(typed / official - 1) > FX_TOLERANCE:
            warn(f"{trade.id}: {cur} rate {typed} is far from the ECB rate {official:.4f}")
        return typed

    def checked_price(typed, ticker, trade):
        series = prices[ticker]
        if trade.type == "INIT" and trade.date not in series.close:
            # Launch on a day SIX is closed (1 January): use the last close before it.
            last, last_day = close[ticker].at(trade.date)
            if typed is not None and abs(typed / last - 1) > PRICE_TOLERANCE:
                warn(f"{trade.id}: {ticker} price {typed} differs from the last close {last} ({last_day})")
            return (last if typed is None else typed), "last close"
        if typed is None:
            if trade.date not in series.close:
                raise RegisterError(f"{trade.id}: no {ticker} close on {trade.date}, enter the price")
            return series.close[trade.date], "close"
        if trade.date not in series.low or trade.date not in series.high:
            warn(f"{trade.id}: {ticker} has no price on {trade.date}, typed price not verified")
        elif not (series.low[trade.date] * (1 - PRICE_TOLERANCE) <= typed
                  <= series.high[trade.date] * (1 + PRICE_TOLERANCE)):
            warn(f"{trade.id}: {ticker} price {typed} is outside the range of {trade.date} "
                 f"({series.low[trade.date]:.2f} to {series.high[trade.date]:.2f})")
        return typed, "register"

    def stock_leg(trade):
        """Price, its source, gross amount and costs of the stock side of a trade, in CHF."""
        price, source = checked_price(trade.price, trade.ticker, trade)
        rate_used = checked_fx(trade.fx, trade.currency, trade)
        gross_local = trade.quantity * price
        gross = gross_local * rate_used
        if trade.actual_fees is not None:
            return price, source, gross, trade.actual_fees
        if trade.country not in register.tax:
            raise RegisterError(f"{trade.id}: no tax line for {trade.country} (Parameters sheet)")
        costs = commission(register, trade.currency, trade.quantity, gross_local) * rate_used
        # Opening purchases are paid from the starting cash, in CHF, not from the ETF.
        if trade.currency != "CHF" and (trade.currency != register.etf_currency or is_opening(trade)):
            costs += fx_fee(register, gross)
        costs += gross * (register.tax[trade.country][0 if trade.type == "BUY" else 1] or 0)
        return price, source, gross, costs

    def is_opening(trade):
        return trade.type == "BUY" and trade.date == register.start

    legs = {id(t): stock_leg(t) for t in register.trades if t.type != "INIT" and t.date <= max(prices[etf].close)}
    opening_cost = sum(legs[id(t)][2] + legs[id(t)][3] for t in register.trades if is_opening(t))
    dividends = plan_dividends(register, prices, info, warn)
    # One point per SIX trading day of the ETF, plus trade days if SIX was closed.
    days = sorted({d for d in prices[etf].close if d >= register.start} | {t.date for t in register.trades})
    last_close = max(prices[etf].close)
    if any(t.date > last_close for t in register.trades):
        warn("Trades after the last available close are not included yet")
        days = [d for d in days if d <= last_close]
    if not days:
        raise RegisterError("No market close available since the start date")

    units = defaultdict(float)
    # One lot per purchase, so that each has its own return. "received" collects
    # its share of net dividends and of net sale proceeds.
    lots = defaultdict(list)
    opening = None
    cash = register.start_nav
    nav = register.start_nav
    base = None
    previous = days[0] - timedelta(days=1)
    for day in days:
        # Events dated since the last valuation day: splits, dividends, then trades.
        for ticker in list(units):
            for split_day, ratio in prices[ticker].splits.items():
                if previous < split_day <= day and units[ticker]:
                    units[ticker] *= ratio
                    for lot in lots[ticker] + ([opening] if ticker == etf else []):
                        lot["units"] *= ratio
                    warn(f"{ticker}: {ratio:g}-for-1 split applied on {split_day}")
        for dividend in [d for d in dividends if previous < d["date"] <= day]:
            held = units[dividend["ticker"]] if dividend["shares"] is None else dividend["shares"]
            if held:
                fx_used = dividend["fx"] or rate[dividend["currency"]].at(dividend["date"])[0]
                amount = held * dividend["per_share"] * fx_used * (1 - dividend["wht"])
                cash += amount
                held_lots = lots[dividend["ticker"]]
                share_out(held_lots, amount)
                for lot in held_lots:
                    lot["dividends_held"] += amount * lot["units"] / (sum(x["units"] for x in held_lots) or 1)

        for trade in [t for t in register.trades if previous < t.date <= day]:
            etf_price, _ = checked_price(trade.etf_price, etf, trade)
            etf_fx = checked_fx(trade.etf_fx, register.etf_currency, trade)
            unit_chf = etf_price * etf_fx
            leg = costs = gross = 0.0
            if trade.type == "INIT":
                etf_units = math.floor((register.start_nav - register.cash_target - opening_cost) / unit_chf)
                if etf_units < 0:
                    raise RegisterError("The opening purchases cost more than the starting cash")
            else:
                price, source, gross, costs = legs[id(trade)]
                buy = trade.type == "BUY"
                if not buy and trade.quantity > units[trade.ticker] + 1e-9:
                    raise RegisterError(f"{trade.id}: sells {trade.quantity:g} {trade.ticker}, "
                                        f"only {units[trade.ticker]:g} held")
                leg = -(gross + costs) if buy else gross - costs
                units[trade.ticker] += trade.quantity if buy else -trade.quantity
                if not buy:
                    share = trade.quantity / (units[trade.ticker] + trade.quantity)
                    sale_return = close_part(lots[trade.ticker], share, leg)
                # 1e-9 keeps a whole number of units from rounding up on float noise.
                if is_opening(trade):
                    etf_units = 0
                else:
                    etf_units = -math.ceil(-leg / unit_chf - 1e-9) if buy else math.floor(leg / unit_chf + 1e-9)
                if units[etf] + etf_units < 0:
                    raise RegisterError(f"{trade.id}: not enough {etf} left to fund this purchase")
            etf_costs = 0.0
            if etf_units:
                etf_costs = max(register.etf_rate * abs(etf_units) * etf_price, register.etf_min) * etf_fx
                if register.etf_currency != "CHF" and trade.currency != register.etf_currency:
                    etf_costs += fx_fee(register, abs(etf_units) * unit_chf)
            units[etf] += etf_units
            cash += leg - etf_units * unit_chf - etf_costs
            if cash < 0:
                warn(f"{trade.id}: cash falls to CHF {cash:.2f}")
            if trade.type == "INIT":
                gross = etf_units * unit_chf
                opening = {"units": etf_units, "paid": gross + etf_costs, "received": 0.0, "entry": out.launch}
                out.launch.update({
                    "date": trade.date.isoformat(), "ticker": etf, "currency": register.etf_currency,
                    "price": etf_price, "price_date": close[etf].at(trade.date)[1].isoformat(),
                    "bps": round(gross / nav * 10000), "costs_chf": round(etf_costs, 2)})
            else:
                out.trades.append({
                    "id": trade.id, "date": trade.date.isoformat(), "side": trade.type, "ticker": trade.ticker,
                    "name": trade.name, "currency": trade.currency, "price": price, "price_source": source,
                    "bps": round(gross / nav * 10000), "costs_chf": round(costs + etf_costs, 2),
                    "etf_units": etf_units, "note": trade.note})
                if buy:
                    lots[trade.ticker].append({
                        "units": trade.quantity, "paid": -leg, "received": 0.0,
                        "cost_held": -leg, "dividends_held": 0.0, "entry": out.trades[-1]})
                else:
                    out.trades[-1]["return_pct"] = sale_return

        values = {}
        for ticker, quantity in units.items():
            if abs(quantity) > 1e-9:
                price, price_day = close[ticker].at(day)
                if (day - price_day).days > STALE_DAYS and day == days[-1]:
                    warn(f"{ticker}: last close is from {price_day}")
                values[ticker] = quantity * price * rate[currency[ticker]].at(day)[0]
        nav = cash + sum(values.values())
        benchmark = close[etf].at(day)[0] * rate[register.etf_currency].at(day)[0]
        base = base or benchmark
        out.days.append({
            "date": day.isoformat(), "nav_chf": round(nav, 2),
            # No money goes in or out after day 1, so the TWR is the NAV ratio.
            "portfolio": round(nav / register.start_nav * 100, 4),
            "benchmark": round(benchmark / base * 100, 4),
            "etf_weight": round(values.get(etf, 0) / nav, 6), "cash_weight": round(cash / nav, 6)})
        # The ETF takes the rest: its own gain, the cost of switching in and out of it, and cash.
        gains = {t: values.get(t, 0) + sum(lot["received"] - lot["paid"] for lot in held) for t, held in lots.items()}
        out.gains.append({etf: nav - register.start_nav - sum(gains.values()), **gains})
        previous = day

    # In CHF, after purchase costs, with net dividends. The opening ETF purchase is
    # followed as if all of it had been kept: part of it pays for the stocks.
    for ticker, lot in [(etf, opening)] + [(t, lot) for t, held in lots.items() for lot in held]:
        value = lot["units"] * close[ticker].at(days[-1])[0] * rate[currency[ticker]].at(days[-1])[0]
        lot["entry"]["return_pct"] = total_return([lot], value)

    for ticker, value in values.items():
        trade = info.get(ticker)
        out.holdings[ticker] = {
            "name": trade.name if trade else "MSCI World ETF", "currency": currency[ticker],
            "country": trade.country if trade else "Global",
            "sector": register.sectors.get(ticker, "Not classified") if trade else "MSCI World ETF",
            "bps": round(value / nav * 10000), "price_date": close[ticker].at(days[-1])[1].isoformat(),
            "return_pct": total_return(lots[ticker], value) if trade else out.launch["return_pct"]}
    out.holdings["CASH"] = {"name": "Cash", "currency": "CHF", "country": "Cash", "sector": "Cash",
                            "bps": round(cash / nav * 10000), "price_date": days[-1].isoformat()}
    return out


def plan_dividends(register, prices, info, warn):
    """Book each dividend once, on its ex-date.

    A line typed in the register wins over the one detected on Yahoo. A detected
    dividend that is not in the register yet is booked with the default
    withholding tax and flagged, so that the NAV does not drop on the ex-date.
    """
    plan, used = [], set()
    for line in register.dividends:
        if line.ticker not in info:
            raise RegisterError(f"Dividend {line.ticker}: stock never traded in the register")
        wht = line.wht_override
        if wht is None:
            wht = register.tax.get(line.country, (None,) * 3)[2]
        if wht is None:
            raise RegisterError(f"Dividend {line.ticker} {line.pay_date}: withholding tax rate missing")
        candidates = [d for d in prices[line.ticker].dividends
                      if 0 <= (line.pay_date - d).days <= DIVIDEND_WINDOW and (line.ticker, d) not in used]
        # Quarterly payers can have two candidates: prefer the same amount, then the latest.
        ex_date = max(candidates, default=None, key=lambda d: (
            abs(prices[line.ticker].dividends[d] / line.per_share - 1) < 0.02, d))
        if ex_date is None:
            warn(f"Dividend {line.ticker} {line.pay_date}: ex-date not found, booked on the pay date")
        else:
            used.add((line.ticker, ex_date))
        plan.append({"date": ex_date or line.pay_date, "ticker": line.ticker, "currency": line.currency,
                     "shares": line.shares, "per_share": line.per_share, "fx": line.fx, "wht": wht})
    for ticker, trade in info.items():
        for ex_date, amount in prices[ticker].dividends.items():
            if (ticker, ex_date) in used or ex_date <= register.start or not held_before(register, ticker, ex_date):
                continue
            wht = register.tax.get(trade.country, (None,) * 3)[2]
            if wht is None:
                warn(f"{ticker}: dividend of {ex_date} NOT booked, no withholding tax rate for {trade.country}")
                continue
            warn(f"{ticker}: dividend of {amount:g} {trade.currency} (ex {ex_date}) taken from Yahoo, "
                 f"add it to the register once paid")
            plan.append({"date": ex_date, "ticker": ticker, "currency": trade.currency, "shares": None,
                         "per_share": amount, "fx": None, "wht": wht})
    return plan


def held_before(register, ticker, day):
    return sum(t.quantity if t.type == "BUY" else -t.quantity
               for t in register.trades if t.ticker == ticker and t.date < day) > 0
