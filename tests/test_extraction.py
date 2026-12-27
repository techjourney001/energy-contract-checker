"""Every value that a model gives is compared with the words on the page."""
import copy

import pytest

from energy_checker.extraction import check, read_terms
from energy_checker.offline import OfflineModel
from energy_checker.schemas import Terms

PAGE = """Quorvane Energy Ltd
Agreement number QUO-2025-4137
Fuel Electricity
Supply start date 01/04/2025
Supply end date 31/03/2027
Micro business No
Notice to end the agreement 30 days before the end date
9964953933243 28.51 p/kWh 90.31 p/day
After the end date: 62.50 p/kWh"""


@pytest.fixture
def right() -> dict:
    user = f'<page number="1">\n{PAGE}\n</page>'
    return OfflineModel().generate("", user, Terms)[0].model_dump()


def problems(answer: dict) -> dict:
    return check(Terms.model_validate(answer), [PAGE])


def test_a_right_answer_has_no_problem(right):
    assert problems(right) == {}


@pytest.mark.parametrize("field, change, expected", [
    ("end_date", {"value": "2028-03-31"}, "do not contain this value"),
    ("end_date", {"quote": "Supply end date 31/03/2028"}, "not on this page"),
    ("start_date", {"page": 7}, "not on this page"),
    ("contract_number", {"quote": ""}, "not on this page"),
    ("notice_days", {"value": 60}, "do not contain this value"),
    ("supplier", None, "Not found"),
])
def test_a_wrong_value_is_a_problem(right, field, change, expected):
    right[field] = change and right[field] | change
    assert expected in problems(right)[field]


def test_a_wrong_meter_price_or_number(right):
    wrong = copy.deepcopy(right)
    wrong["meters"][0]["unit_rate"]["value"] = 0.2851       # pounds instead of pence
    wrong["meters"][0]["meter_number"]["value"] = "9964953933244"
    found = problems(wrong)
    assert {"meters.0.unit_rate", "meters.0.meter_number"} <= set(found)


@pytest.mark.parametrize("quote, value, right", [
    ("[ ] Yes [X] No", False, True), ("[X] Yes [ ] No", True, True), ("[X] Yes [ ] No", False, False), ("Micro enterprise N", False, True),
    ("Micro enterprise Y", True, True), ("is_micro_business false", False, True), ("is_micro_business false", True, False),
])
def test_yes_or_no_in_forms(quote, value, right):
    from energy_checker.extraction import _has_yes_or_no
    from energy_checker.schemas import YesNoTerm
    assert _has_yes_or_no(YesNoTerm(page=1, quote=quote, value=value)) == right


@pytest.mark.parametrize("quote, value, right", [
    ("9964953933243 0.2851 0.9031", 28.51, True), ("£0.2851", 28.51, True), ("£ 0.30", 30, True), ("28.51p", 28.51, True), ("28.51p", 2851, False),
    ("0.2851", 2.851, False),
])
def test_prices_in_pence_and_in_pounds(quote, value, right):
    from energy_checker.extraction import _has_price
    from energy_checker.schemas import NumberTerm
    assert _has_price(NumberTerm(page=1, quote=quote, value=value)) == right


def test_the_end_must_follow_the_start(right):
    right["start_date"], right["end_date"] = right["end_date"], right["start_date"]
    assert "after the start" in problems(right)["end_date"]


def test_the_full_stop_of_a_sentence_is_not_part_of_the_supplier(right):
    page = PAGE.replace("Energy Ltd", "Energy Ltd.")
    right["supplier"] |= {"value": "Quorvane Energy Ltd.", "quote": "Quorvane Energy Ltd."}
    terms, left = read_terms(lambda *_: Terms.model_validate(copy.deepcopy(right)), [page])
    assert terms.supplier.value == "Quorvane Energy Ltd" and not left


def test_the_model_gets_one_chance_to_correct_itself(right):
    wrong, asked = copy.deepcopy(right), []
    wrong["notice_days"] = None

    def ask(answers):
        def answer(system, user, schema):
            asked.append(user)
            return Terms.model_validate(answers.pop(0))
        return answer
    terms, left = read_terms(ask([wrong, right]), [PAGE])
    assert not left and terms.notice_days.value == 30 and "notice_days" in asked[1]
    _, left = read_terms(ask([wrong, wrong]), [PAGE])
    assert list(left) == ["notice_days"] and len(asked) == 4
