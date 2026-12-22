"""Reads the inputs of the Excel trade register (yellow cells only).

The grey formula cells are recomputed in nav.py, so the file does not need to
have been recalculated by Excel before it is sent.
"""
from dataclasses import dataclass
from datetime import date, datetime

import openpyxl


class RegisterError(Exception):
    pass


@dataclass
class Trade:
    id: str
    date: date
    type: str
    ticker: str
    name: str
    exchange: str
    country: str
    currency: str
    quantity: float
    price: float | None
    fx: float | None
    actual_fees: float | None
    etf_price: float | None
    etf_fx: float | None
    note: str


@dataclass
class Dividend:
    pay_date: date
    ticker: str
    country: str
    currency: str
    shares: float
    per_share: float
    fx: float | None
    wht_override: float | None


@dataclass
class Register:
    start: date
    start_nav: float
    cash_target: float
    etf: str
    etf_exchange: str
    etf_currency: str
    etf_rate: float
    etf_min: float
    fx_rate: float
    fx_min: float
    fees: dict       # currency -> (rate, min, per share, max rate)
    tax: dict        # country -> (tax on buy, tax on sell, dividend WHT)
    trades: list
    dividends: list
    sectors: dict
    corrections: list


def _date(value, where):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raise RegisterError(f"{where}: missing or invalid date ({value!r})")


def _number(value, where, required=True):
    if value is None or value == "":
        if required:
            raise RegisterError(f"{where}: value missing")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RegisterError(f"{where}: number expected, found {value!r}")
    return float(value)


def load(path):
    book = openpyxl.load_workbook(path, data_only=False)
    p = book["Parameters"]
    fees = {p[f"A{r}"].value: tuple(p[f"{c}{r}"].value for c in "BCDE") for r in range(18, 33) if p[f"A{r}"].value}
    tax = {p[f"A{r}"].value: tuple(p[f"{c}{r}"].value for c in "BCD") for r in range(37, 53) if p[f"A{r}"].value}

    trades = []
    for row in book["Trades"].iter_rows(min_row=2):
        cell = {c.column_letter: c.value for c in row}
        where = f"Trades row {row[0].row}"
        if not cell["C"]:
            if cell["D"] or cell["J"]:
                raise RegisterError(f"{where}: type (BUY or SELL) missing")
            continue
        kind = str(cell["C"]).strip().upper()
        if kind not in ("INIT", "BUY", "SELL"):
            raise RegisterError(f"{where}: unknown type {kind}")
        init = kind == "INIT"
        if not init:
            for column, label in (("D", "ticker"), ("G", "exchange"), ("H", "issuer country"), ("I", "currency")):
                if not cell[column]:
                    raise RegisterError(f"{where}: {label} missing")
        trade = Trade(
            id=str(cell["A"] or f"row {row[0].row}"),
            date=_date(cell["B"] or (p["B2"].value if init else None), where),
            type=kind,
            ticker="" if init else str(cell["D"]).strip().upper(),
            name=cell["E"] or cell["D"], exchange=cell["G"],
            country=str(cell["H"] or "").strip().upper(),
            currency="" if init else str(cell["I"]).strip().upper(),
            quantity=0.0 if init else _number(cell["J"], where + " quantity"),
            price=_number(cell["K"], where + " price", False),
            fx=_number(cell["L"], where + " FX", False),
            actual_fees=_number(cell["M"], where + " fees", False),
            etf_price=_number(cell["V"], where + " ETF price", False),
            etf_fx=_number(cell["W"], where + " ETF FX", False),
            note="" if init else str(cell["AF"] or ""))
        if not init and trade.quantity <= 0:
            raise RegisterError(f"{where}: quantity must be positive (the type gives the direction)")
        trades.append(trade)
    if not trades or trades[0].type != "INIT" or any(t.type == "INIT" for t in trades[1:]):
        raise RegisterError("Trades: the first row, and only that one, must be INIT")
    if any(a.date > b.date for a, b in zip(trades, trades[1:])):
        raise RegisterError("Trades: rows must be in chronological order")

    dividends = []
    for row in book["Dividends"].iter_rows(min_row=2, max_col=8, values_only=True):
        if row[1]:
            where = f"Dividend {row[1]}"
            dividends.append(Dividend(
                _date(row[0], where), str(row[1]).strip().upper(), str(row[2] or "").strip().upper(),
                str(row[3] or "").strip().upper(), _number(row[4], where + " shares"),
                _number(row[5], where + " per share"), _number(row[6], where + " FX", False),
                _number(row[7], where + " WHT", False)))

    sectors = {str(r[0]).strip().upper(): r[3]
               for r in book["Positions"].iter_rows(min_row=3, max_row=41, values_only=True) if r[0] and r[3]}
    corrections = [[str(v.date()) if isinstance(v, datetime) else v for v in r[:6]]
                   for r in book["Corrections"].iter_rows(min_row=2, values_only=True)
                   if r[0] and str(r[6] or "Yes").strip().lower() != "no"]
    return Register(
        start=trades[0].date, start_nav=float(p["B3"].value), cash_target=float(p["B4"].value),
        etf=p["B5"].value, etf_exchange=p["B7"].value, etf_currency=p["B8"].value,
        etf_rate=p["B10"].value, etf_min=p["B11"].value, fx_rate=p["B12"].value, fx_min=p["B13"].value,
        fees=fees, tax=tax, trades=trades, dividends=dividends, sectors=sectors, corrections=corrections)
