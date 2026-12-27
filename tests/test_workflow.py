"""Uploading, confirming, claiming and approving."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import ANA, BEN, BILLS, CARA, add_contract, case, pdf
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DatabaseError

from energy_checker.bills import BadFile
from energy_checker.offline import OfflineModel
from energy_checker.service import ConfirmedTerms, NotAllowed, NotFound
from energy_checker.store import claimed, contracts, outbox


class Watched(OfflineModel):
    def __init__(self):
        super().__init__()
        self.prompts = []

    def generate(self, system, user, schema):
        self.prompts.append(user)
        return super().generate(system, user, schema)


def count(service, table) -> int:
    return service.store.rows(select(func.count().label("n")).select_from(table))[0]["n"]


def test_nothing_is_sent_before_a_person_presses_the_button(make):
    service = make(Watched())
    number = service.upload(ANA, "../C02.pdf", pdf("C02"))
    contract = service.contract(number)
    assert contract["status"] == "to_send" and contract["file_name"] == "C02.pdf" and not service.model.prompts
    service.hide(ANA, number, "Fennimoor Corner Shop 2 Ltd")
    service.read(ANA, number)
    sent = "\n".join(service.model.prompts)
    assert "Fennimoor" not in sent and "9964953933243" in sent
    assert not [i["text"] for i in case("C02")["personal"] if i["text"] in sent]
    stored = service.store.rows(select(contracts))
    assert not [i["text"] for i in case("C02")["personal"] if i["text"] in str(stored)]
    assert service.contract(number)["status"] == "to_confirm"
    with pytest.raises(NotAllowed):
        service.hide(ANA, number, "Tidewick")
    with pytest.raises(NotAllowed, match="already uploaded"):
        service.upload(BEN, "again.pdf", pdf("C02"))


def test_only_confirmed_terms_are_used(service):
    service.import_bills(ANA, BILLS)
    number = add_contract(service, "C01", confirm=False)
    assert {f["code"] for r in service.results() for f in r["findings"]} <= {"no_contract", "duplicate", "removed_meter"}
    terms = case("C01")["terms"]
    service.confirm(BEN, number, ConfirmedTerms(**terms | {"notice_days": 45}))
    assert any(r["contract_id"] == number and r["expected"] for r in service.results())
    line = service.store.rows(text("SELECT detail FROM audit WHERE event = 'terms confirmed'"))[0]
    assert line["detail"] == '{"changed": ["notice_days"]}'


@pytest.mark.parametrize("change, message", [
    ({"end_date": "2025-01-01"}, "after the start"),
    ({"meters": [{"meter_number": "9900851237711", "unit_rate": "20", "standing_charge": "40"}]}, "not a valid electricity"),
    ({"meters": [{"meter_number": "9900851237710", "unit_rate": "20", "standing_charge": "40"}] * 2}, "twice"),
])
def test_impossible_terms_cannot_be_confirmed(service, change, message):
    with pytest.raises(NotAllowed, match=message):
        add_contract(service, "C01", **change)


def test_two_contracts_cannot_cover_the_same_meter_and_period(service):
    first = add_contract(service, "C01")
    with pytest.raises(NotAllowed, match=f"Contract {first} already covers"):
        add_contract(service, "C02", meters=case("C01")["terms"]["meters"], start_date="2026-01-01", end_date="2028-01-01")


def test_bills_are_imported_once(service):
    assert service.import_bills(ANA, BILLS)["added"] == 161
    assert service.import_bills(ANA, BILLS) == {"added": 0, "skipped": 161}
    with pytest.raises(BadFile, match="other values"):
        service.import_bills(ANA, BILLS.replace(b"2140.39", b"2140.40"))


def claim_c02(service) -> int:
    service.import_bills(ANA, BILLS)
    return service.propose_claim(ANA, add_contract(service, "C02"))


def test_a_claim_needs_another_person_who_may_approve(service):
    number = claim_c02(service)
    claim = service.store.rows(text("SELECT * FROM claims"))[0]
    assert claim["status"] == "waiting" and count(service, outbox) == 0
    with pytest.raises(NotAllowed, match="role"):
        service.decide(ANA, number, True)
    service.decide(BEN, number, True, "ok")
    with pytest.raises(NotAllowed, match="already approved by Ben"):
        service.decide(CARA, number, False)
    email = service.store.rows(select(outbox))[0]["email"]
    assert email["to"] == "billing@tidewick.example" and f"£{claim['total_pence'] / 100:,.2f}" in email["body"]
    assert "—" not in email["body"] and service.store.audit_is_intact()


def test_nobody_approves_their_own_claim(service):
    service.import_bills(BEN, BILLS)
    number = service.propose_claim(BEN, add_contract(service, "C02"))
    with pytest.raises(NotAllowed, match="Another person"):
        service.decide(BEN, number, True)


def test_a_bill_is_in_one_claim_only_until_it_is_rejected(service):
    number = claim_c02(service)
    contract = service.contract_list()[0]["id"]
    with pytest.raises(NotAllowed, match="nothing to claim"):
        service.propose_claim(ANA, contract)
    service.decide(BEN, number, False, "wrong contract")
    assert count(service, claimed) == 0 and service.propose_claim(ANA, contract) != number


def test_a_claim_that_is_out_of_date_cannot_be_approved(service):
    number = claim_c02(service)
    with service.store.write() as db:           # for example a correction of the confirmed prices
        terms = db.scalar(select(contracts.c.terms))
        for meter in terms["meters"]:
            meter["unit_rate"] = str(float(meter["unit_rate"]) - 1)
        db.execute(update(contracts).values(terms=terms))
    with pytest.raises(NotAllowed, match="changed"):
        service.decide(BEN, number, True)
    assert count(service, outbox) == 0


def test_two_approvers_in_the_same_second(service):
    number = claim_c02(service)

    def approve(person):
        try:
            service.decide(person, number, True)
            return "done"
        except NotAllowed:
            return "refused"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve, (BEN, CARA))) == ["done", "refused"]
    assert count(service, outbox) == 1


def test_a_confirmed_contract_stays(service):
    waiting, confirmed = add_contract(service, "C01", confirm=False), add_contract(service, "C02")
    service.delete(ANA, waiting)
    with pytest.raises(NotFound):
        service.contract(waiting)
    with pytest.raises(NotAllowed):
        service.delete(ANA, confirmed)


def test_the_audit_log_cannot_be_changed(service):
    add_contract(service, "C01")
    for statement in ("UPDATE audit SET person = 'x'", "DELETE FROM audit"):
        with pytest.raises(DatabaseError), service.store.write() as db:
            db.execute(text(statement))
    assert service.store.audit_is_intact()
