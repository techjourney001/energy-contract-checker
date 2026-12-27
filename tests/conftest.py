import json
import os

import pytest
from sqlalchemy import create_engine, insert, text

from energy_checker.config import DATA, ROOT
from energy_checker.offline import OfflineModel
from energy_checker.service import ConfirmedTerms, Person, Service
from energy_checker.store import Store, contracts, now

TRUTH = json.loads((ROOT / "evals" / "truth.json").read_text(encoding="utf-8"))
ANA, BEN, CARA = Person("Ana", "analyst"), Person("Ben", "approver"), Person("Cara", "approver")
BILLS = (DATA / "bills.csv").read_bytes()


def case(contract_id: str) -> dict:
    return next(c for kind, cases in TRUTH.items() if kind != "bills" for c in cases if c["id"] == contract_id)


def pdf(contract_id: str) -> bytes:
    return (ROOT / case(contract_id)["file"]).read_bytes()


def answer_for(terms: dict) -> dict:
    """The right terms in the form in which a model gives them."""
    def quoted(value):
        return {"value": value, "page": 1, "quote": str(value)}
    simple = {k: quoted(float(v) if k == "notice_days" else v) for k, v in terms.items() if k not in ("fuel", "meters")}
    return simple | {"fuel": terms["fuel"], "meters": [
        {"meter_number": quoted(m["meter_number"])} | {k: quoted(float(m[k])) for k in ("unit_rate", "standing_charge")}
        for m in terms["meters"]]}


def add_contract(service: Service, contract_id: str, confirm: bool = True, **changes) -> int:
    """A contract that was read before, without the slow steps."""
    terms = case(contract_id)["terms"] | changes
    with service.store.write() as db:
        number = db.scalar(insert(contracts).values(
            at=now(), file_name=f"{contract_id}.pdf", sha256=contract_id, uploaded_by="Ana", pages=["text"], hidden={}, scanned=0,
            status="to_confirm", answer=answer_for(terms), problems={}, model="offline-rules", cost_usd=0).returning(contracts.c.id))
    if confirm:
        service.confirm(ANA, number, ConfirmedTerms(**terms))
    return number


@pytest.fixture
def make(tmp_path):
    """A service with a new database. Set TEST_DATABASE_URL to run the same tests on PostgreSQL."""
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        with create_engine(url).begin() as db:
            db.execute(text("DROP SCHEMA public CASCADE"))
            db.execute(text("CREATE SCHEMA public"))
    made = []

    def build(model=None) -> Service:
        made.append(Service(Store(url or f"sqlite:///{(tmp_path / 'test.db').as_posix()}", DATA), model or OfflineModel()))
        return made[-1]
    yield build
    for service in made:
        service.store.engine.dispose()


@pytest.fixture
def service(make):
    return make()
