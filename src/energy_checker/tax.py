"""Climate Change Levy and VAT on business energy in Great Britain. Read on 27 December 2026.

Levy:  https://www.gov.uk/guidance/climate-change-levy-rates
VAT:   https://www.gov.uk/guidance/vat-on-fuel-and-power-notice-70119
Small: a business that uses little at one site pays no levy, and the reduced rate of VAT (notice 701/19, sections 4.2 and 5.2,
       and excise notice CCL1/3, section 2.5).
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

# Pounds per kWh. Electricity and gas have had the same rate since April 2024
LEVY = [(date(2024, 4, 1), D("0.00775")), (date(2026, 4, 1), D("0.00801")), (date(2027, 4, 1), D("0.00827"))]
LEVY_KNOWN_UNTIL = date(2028, 3, 31)
SMALL_USE = {"electricity": 33, "gas": 145}          # kWh per day, on average
STANDARD, REDUCED, ZERO = D(20), D(5), D(0)
# The notice also names 31 March 2027 in its list of changes; its introduction has the later date of the Budget
ZERO_RATE = (date(2026, 10, 1), date(2027, 6, 30))   # electricity for qualifying use


def is_small(fuel: str, kwh: D, days: int) -> bool:
    return kwh <= SMALL_USE[fuel] * days


def levy_rate(start: date, end: date, small: bool) -> D | None:
    """None if the period is outside the known rates, or crosses a change of the rate: then a person must look."""
    if small:
        return D(0)
    if start < LEVY[0][0] or end > LEVY_KNOWN_UNTIL:
        return None
    rates = {[rate for since, rate in LEVY if since <= day][-1] for day in (start, end)}
    return rates.pop() if len(rates) == 1 else None


def vat_percent(fuel: str, start: date, end: date, small: bool) -> D | None:
    if not small:
        return STANDARD
    if fuel == "gas":
        return REDUCED
    inside = [ZERO_RATE[0] <= day <= ZERO_RATE[1] for day in (start, end)]
    if all(inside):
        return ZERO
    crosses = any(inside) or start < ZERO_RATE[0] <= end
    return None if crosses else REDUCED


def days(start: date, end: date) -> int:
    return (end - start + timedelta(days=1)).days
