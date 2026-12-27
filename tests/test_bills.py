"""The bill rules against answers that were calculated without them, and cases that the simulated bills do not have."""
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest
from conftest import BILLS, TRUTH

from energy_checker import tax
from energy_checker.bills import Agreement, BadFile, Bill, check, read_csv, recalculate

DEAL = Agreement(1, "S", "electricity", date(2025, 4, 1), date(2027, 3, 31), False, D("25"), D("50"))


def bill(**changes) -> Bill:
    made = Bill("B1", "S", "1", date(2026, 6, 5), date(2026, 5, 1), date(2026, 5, 31), D(1000), D(11000), None, D(10000), D("25"), 31, D("50"),
                D(0), D(0), D("0.00801"), D(0), D(20), D(0), D(0))
    return recalculate(replace(made, **changes))


def codes(b: Bill, before=(), deals=(DEAL,), removed=None) -> list[str]:
    return [f.code for f in check(b, list(before), list(deals), removed).findings]


def test_a_right_bill():
    result = check(bill(), [], [DEAL], None)
    assert not result.findings and result.expected == bill().total_gbp == D("3114.72")


def test_several_mistakes_add_up_to_the_exact_difference():
    wrong = bill(unit_rate_p=D("27.5"), days=33, standing_charge_p=D("61"), usage_kwh=D(12000), ccl_rate_gbp=D("0.00900"))
    wrong = replace(wrong, total_gbp=wrong.total_gbp + 10)
    result = check(wrong, [], [DEAL], None)
    assert [f.code for f in result.findings] == ["arithmetic", "days", "usage", "unit_rate", "standing_charge", "ccl_rate"]
    assert sum(f.amount for f in result.findings) == wrong.total_gbp - bill().total_gbp and result.expected == bill().total_gbp


def test_a_bill_that_asks_too_little_is_not_a_claim():
    finding, = check(bill(unit_rate_p=D(20)), [], [DEAL], None).findings
    assert finding.amount < 0 and finding.treatment == "too_little"


def test_a_difference_of_two_pence_is_rounding():
    assert not codes(replace(bill(), total_gbp=bill().total_gbp + D("0.02"))) and codes(replace(bill(), total_gbp=bill().total_gbp + D("0.03")))


def test_wrong_usage_also_changes_the_tax():
    small = bill(closing_read=D(1900), usage_kwh=D(10000))         # 900 kWh in 31 days is small use
    result = check(small, [], [DEAL], None)
    assert [f.code for f in result.findings] == ["usage", "ccl_rate", "vat_rate"]
    assert result.expected == bill(closing_read=D(1900), usage_kwh=D(900), ccl_rate_gbp=D(0), vat_percent=D(5)).total_gbp


def test_the_price_after_the_end_is_advice_and_a_new_contract_ends_it():
    late = bill(issued=date(2027, 6, 5), period_start=date(2027, 5, 1), period_end=date(2027, 5, 31), unit_rate_p=D(60), ccl_rate_gbp=D("0.00827"))
    finding, = check(late, [], [DEAL], None).findings
    assert finding.code == "after_contract_end" and finding.treatment == "advice"
    new = replace(DEAL, contract_id=2, start=date(2027, 4, 1), end=date(2028, 3, 31), unit_rate=D(60))
    assert check(late, [], [DEAL, new], None).contract_id == 2 and not codes(late, deals=[DEAL, new])


def test_earlier_bills():
    first = bill()
    again = replace(first, bill_number="B2")
    assert codes(again, [first]) == ["duplicate"]
    assert codes(replace(again, period_start=date(2026, 5, 20), period_end=date(2026, 6, 20)), [first]) == ["overlap"]
    june = {"bill_number": "B3", "issued": date(2026, 7, 5), "period_start": date(2026, 6, 1), "period_end": date(2026, 6, 30), "days": 30}
    assert codes(bill(**june, opening_read=D(11000), closing_read=D(21000)), [first]) == []
    assert codes(bill(**june, opening_read=D(9000), closing_read=D(19000)), [first]) == ["readings"]
    assert codes(bill(**june, opening_read=D(12000), closing_read=D(22000)), [first]) == ["missing_reading"]


def test_other_situations():
    assert codes(bill(), removed=date(2026, 4, 30)) == ["removed_meter"] and codes(bill(), removed=date(2026, 5, 10)) == []
    assert codes(bill(), deals=[]) == ["no_contract"]
    old = bill(issued=date(2027, 6, 1))
    assert codes(old, deals=[replace(DEAL, micro_business=True)]) == ["back_billing"] and codes(old) == []


@pytest.mark.parametrize("fuel, start, end, small, levy, vat", [
    ("electricity", date(2026, 3, 1), date(2026, 3, 31), False, "0.00775", 20),
    ("electricity", date(2026, 4, 1), date(2026, 4, 30), False, "0.00801", 20),
    ("electricity", date(2026, 3, 15), date(2026, 4, 14), False, None, 20),
    ("electricity", date(2026, 9, 1), date(2026, 9, 30), True, "0", 5),
    ("electricity", date(2026, 10, 1), date(2026, 10, 31), True, "0", 0),
    ("electricity", date(2026, 9, 15), date(2026, 10, 14), True, "0", None),
    ("gas", date(2026, 10, 1), date(2026, 10, 31), True, "0", 5),
    ("gas", date(2028, 4, 1), date(2028, 4, 30), False, None, 20),
])
def test_tax_rates(fuel, start, end, small, levy, vat):
    assert tax.levy_rate(start, end, small) == (levy and D(levy)) and tax.vat_percent(fuel, start, end, small) == vat


def test_a_period_across_a_tax_change_is_for_a_person():
    assert "tax_change" in codes(bill(period_start=date(2026, 3, 16), period_end=date(2026, 4, 15)))


@pytest.mark.parametrize("change, message", [
    ((b"unit_rate_p", b"price"), "missing: unit_rate_p"), ((b"2140.39", b"n/a"), "Line 2: total_gbp"), ((b"2140.39", b"NaN"), "Line 2"),
    ((b"2026-03-31", b"2025-03-31"), "ends before"), ((b"B260014", b"B260007"), "Line|twice"), ((b"B260007", b"\xff"), "UTF-8"),
])
def test_a_bad_file_is_refused_with_a_reason(change, message):
    with pytest.raises(BadFile, match=message):
        read_csv(BILLS.replace(*change).replace(b"Tidewick Gas & Power Ltd", b"Ostrevale Energy Ltd"))


def test_all_simulated_bills(service):
    from conftest import ANA, add_contract
    for c in TRUTH["samples"]:
        add_contract(service, c["id"])
    assert service.import_bills(ANA, BILLS) == {"added": 161, "skipped": 0}
    found = {r["bill"]["bill_number"]: [(f["code"], None if f["amount"] is None else str(f["amount"])) for f in r["findings"]]
             for r in service.results() if r["findings"]}
    assert found == {number: [(t["code"], t["amount"])] for number, t in TRUTH["bills"].items()}
