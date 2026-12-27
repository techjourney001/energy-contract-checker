"""Recalculates each bill from the confirmed contract, the readings and the tax rules. No language model is used here.

The mistakes are corrected one after the other, and each correction shows what it changes. So the amounts always add up to the
difference between the bill and the right total, and nothing is counted twice.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field, fields, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from energy_checker import tax

D = Decimal
SMALLEST = D("0.03")             # differences up to 2 pence come from rounding
# How each finding is treated. claim: ask the supplier for the money. advice: no mistake of the supplier, but it costs money.
# check: a person must decide
TREATMENT = {"arithmetic": "claim", "days": "claim", "readings": "claim", "usage": "claim", "unit_rate": "claim", "standing_charge": "claim",
             "ccl_rate": "claim", "vat_rate": "claim", "duplicate": "claim", "removed_meter": "claim", "after_contract_end": "advice",
             "overlap": "check", "back_billing": "check", "no_contract": "check", "missing_reading": "check", "tax_change": "check"}


@dataclass(frozen=True)
class Bill:
    bill_number: str
    supplier: str
    meter_number: str
    issued: date
    period_start: date
    period_end: date
    opening_read: D
    closing_read: D
    calorific_value: D | None      # gas only: the readings are in cubic metres
    usage_kwh: D
    unit_rate_p: D
    days: int
    standing_charge_p: D
    energy_gbp: D
    standing_gbp: D
    ccl_rate_gbp: D
    ccl_gbp: D
    vat_percent: D
    vat_gbp: D
    total_gbp: D


@dataclass(frozen=True)
class Agreement:
    """The confirmed terms for one meter."""
    contract_id: int
    supplier: str
    fuel: str
    start: date
    end: date
    micro_business: bool
    unit_rate: D
    standing_charge: D


@dataclass
class Finding:
    code: str
    detail: str
    amount: D | None = None        # what the bill asks too much; negative if too little

    @property
    def treatment(self) -> str:
        if self.amount is not None and self.amount < 0:
            return "too_little"
        return TREATMENT[self.code]


@dataclass
class Result:
    bill: Bill
    contract_id: int | None
    expected: D | None             # None if it cannot be calculated
    findings: list[Finding] = field(default_factory=list)


class BadFile(ValueError):
    """The person sees this message."""


def read_csv(content: bytes) -> list[Bill]:
    try:
        rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error) as error:
        raise BadFile("This is not a CSV file in UTF-8") from error
    if not rows:
        raise BadFile("The file has no bills")
    names = [f.name for f in fields(Bill)]
    if missing := [n for n in names if n not in rows[0]]:
        raise BadFile(f"These columns are missing: {', '.join(missing)}")
    bills = []
    for number, row in enumerate(rows, start=2):
        for f in fields(Bill):
            text = (row[f.name] or "").strip()
            try:
                row[f.name] = _value(f.type, text)
            except (ValueError, InvalidOperation) as error:
                raise BadFile(f"Line {number}: {f.name} has the value {text!r}") from error
        bill = Bill(**{n: row[n] for n in names})
        if bill.period_end < bill.period_start:
            raise BadFile(f"Line {number}: the period ends before it starts")
        bills.append(bill)
    numbers = [(b.supplier, b.bill_number) for b in bills]
    if len(set(numbers)) < len(numbers):
        raise BadFile("A bill number is in the file twice")
    return bills


def _value(kind: str, text: str):
    if kind == "str":
        if not text:
            raise ValueError
        return text
    if kind == "date":
        return date.fromisoformat(text)
    if kind == "int":
        return int(text)
    if kind == "D | None" and not text:
        return None
    number = D(text)
    if not number.is_finite():
        raise ValueError
    return number


def penny(value: D) -> D:
    return value.quantize(D("0.01"), ROUND_HALF_UP)


def recalculate(b: Bill) -> Bill:
    """The lines and the total that follow from the quantities and rates on the bill."""
    energy, standing = penny(b.usage_kwh * b.unit_rate_p / 100), penny(b.days * b.standing_charge_p / 100)
    levy = penny(b.usage_kwh * b.ccl_rate_gbp)
    vat = penny((energy + standing + levy) * b.vat_percent / 100)
    return replace(b, energy_gbp=energy, standing_gbp=standing, ccl_gbp=levy, vat_gbp=vat, total_gbp=energy + standing + levy + vat)


def to_kwh(b: Bill, opening: D) -> D:
    units = b.closing_read - opening
    return units if b.calorific_value is None else penny(units * D("1.02264") * b.calorific_value / D("3.6"))


def check_all(bills: list[Bill], agreements: dict[str, list[Agreement]], removed: dict[str, date]) -> list[Result]:
    """Bills are compared with earlier bills of the same meter, in the order in which they were issued."""
    results, earlier = [], {}
    for bill in sorted(bills, key=lambda b: (b.issued, b.bill_number)):
        before = earlier.setdefault(bill.meter_number, [])
        results.append(check(bill, before, agreements.get(bill.meter_number, []), removed.get(bill.meter_number)))
        before.append(bill)
    return results


def check(bill: Bill, before: list[Bill], agreements: list[Agreement], removed: date | None) -> Result:
    same = next((b for b in before if (b.period_start, b.period_end) == (bill.period_start, bill.period_end)), None)
    if same:
        return Result(bill, _contract(bill, agreements)[0], D(0), [Finding(
            "duplicate", f"The same period was already billed with {same.bill_number}", bill.total_gbp)])
    agreement_id, agreement, ended = _contract(bill, agreements)
    if removed and bill.period_start > removed:
        return Result(bill, agreement_id, D(0), [Finding("removed_meter", f"The meter was removed on {removed:%d/%m/%Y}", bill.total_gbp)])
    if agreement is None:
        return Result(bill, None, None, [Finding("no_contract", "There is no confirmed contract for this meter and period")])
    if over := next((b for b in before if b.period_start <= bill.period_end and bill.period_start <= b.period_end), None):
        return Result(bill, agreement_id, None, [Finding(
            "overlap", f"The period overlaps with {over.bill_number} ({over.period_start:%d/%m/%Y} to {over.period_end:%d/%m/%Y})")])

    findings: list[Finding] = []
    current = bill

    def correct(code: str, detail: str, **changes) -> None:
        nonlocal current
        better = recalculate(replace(current, **changes))
        amount = current.total_gbp - better.total_gbp
        if abs(amount) >= SMALLEST:
            findings.append(Finding(code, detail, amount))
        current = better

    correct("arithmetic", f"The lines of the bill give {recalculate(bill).total_gbp:.2f}, but the total is {bill.total_gbp:.2f}")
    days = tax.days(bill.period_start, bill.period_end)
    correct("days", f"{bill.days} days were charged for a period of {days} days", days=days)
    usage = to_kwh(bill, bill.opening_read)
    correct("usage", f"The readings give {usage:,.0f} kWh, but {bill.usage_kwh:,.0f} kWh were charged", usage_kwh=usage)
    last = max((b for b in before if b.period_end < bill.period_start), key=lambda b: b.period_end, default=None)
    if last and bill.opening_read < last.closing_read <= bill.closing_read:
        correct("readings", f"Opening reading {bill.opening_read:,.0f} is below the last closing reading {last.closing_read:,.0f}",
                usage_kwh=to_kwh(bill, last.closing_read))
    elif last and bill.opening_read != last.closing_read:
        findings.append(Finding("missing_reading", f"Opening reading {bill.opening_read:,.0f} does not follow the last closing reading "
                                                   f"{last.closing_read:,.0f}"))
    if ended:
        correct("after_contract_end", f"The contract ended on {agreement.end:%d/%m/%Y}. Its prices were {agreement.unit_rate} p per kWh and "
                f"{agreement.standing_charge} p per day", unit_rate_p=agreement.unit_rate, standing_charge_p=agreement.standing_charge)
    else:
        correct("unit_rate", f"Charged {bill.unit_rate_p} p per kWh, agreed {agreement.unit_rate} p", unit_rate_p=agreement.unit_rate)
        correct("standing_charge", f"Charged {bill.standing_charge_p} p per day, agreed {agreement.standing_charge} p",
                standing_charge_p=agreement.standing_charge)
    small = tax.is_small(agreement.fuel, current.usage_kwh, days)
    levy = tax.levy_rate(bill.period_start, bill.period_end, small)
    vat = tax.vat_percent(agreement.fuel, bill.period_start, bill.period_end, small)
    use = "small use" if small else "normal use"
    if levy is None or vat is None:
        findings.append(Finding("tax_change", "A tax rate changed during this period, or is not known"))
    if levy is not None:
        correct("ccl_rate", f"Climate Change Levy of £{bill.ccl_rate_gbp} per kWh was charged, £{levy} is right for {use}", ccl_rate_gbp=levy)
    if vat is not None:
        correct("vat_rate", f"VAT of {bill.vat_percent}% was charged, {vat}% is right for {use}", vat_percent=vat)
    if agreement.micro_business and bill.period_end < _year_before(bill.issued):
        findings.append(Finding("back_billing", "The energy was used more than 12 months before the bill. A supplier may not normally charge a "
                                                "micro business for it"))
    return Result(bill, agreement_id, current.total_gbp, findings)


def _contract(bill: Bill, agreements: list[Agreement]) -> tuple[int | None, Agreement | None, bool]:
    """The contract for the period, or else the last one that ended before it."""
    if now := next((a for a in agreements if a.start <= bill.period_start <= a.end), None):
        return now.contract_id, now, False
    old = max((a for a in agreements if a.end < bill.period_start), key=lambda a: a.end, default=None)
    return (old.contract_id, old, True) if old else (None, None, False)


def _year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(year=day.year - 1, day=28)
