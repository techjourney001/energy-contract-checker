"""Every call is counted, and the daily limit stops the next one."""
import pytest
from conftest import ANA
from sqlalchemy import select, update

from energy_checker import config
from energy_checker.llm import ModelError, Usage
from energy_checker.offline import OfflineModel
from energy_checker.service import LimitReached
from energy_checker.store import contracts, usage


class Paid(OfflineModel):
    """Answers like the offline model, but each call costs $0.006."""

    def __init__(self):
        super().__init__()
        self.model, self.calls = "gpt-6.1-terra", 0

    def generate(self, system, user, schema):
        self.calls += 1
        return super().generate(system, user, schema)[0], Usage(self.model, 1000, 1000)


@pytest.fixture
def ready(make):
    """A contract that waits to be sent."""
    def build(model):
        from conftest import add_contract
        service = make(model)
        number = add_contract(service, "C01", confirm=False)
        with service.store.write() as db:
            db.execute(update(contracts).values(status="to_send", answer=None))
        return service, number
    return build


def test_each_call_is_recorded_with_its_cost(ready):
    service, number = ready(Paid())
    service.read(ANA, number)              # the text has no terms, so the model is asked twice
    assert len(service.store.rows(select(usage))) == service.model.calls == 2
    assert service.contract(number)["cost_usd"] == pytest.approx(0.012) == pytest.approx(service.numbers()["spent_today_usd"])


def test_the_daily_limit_stops_the_next_call(ready, monkeypatch):
    service, number = ready(Paid())
    monkeypatch.setattr(config, "DAILY_LIMIT_USD", 0.02)
    with pytest.raises(LimitReached, match="daily limit"):
        service.read(ANA, number)
    assert service.model.calls == 0 and service.contract(number)["status"] == "to_send"


def test_a_failed_call_is_also_paid_and_can_be_repeated(ready):
    class Fails(Paid):
        def generate(self, *_):
            raise ModelError("the answer was cut off", Usage(self.model, 1000, 1000))
    service, number = ready(Fails())
    with pytest.raises(ModelError):
        service.read(ANA, number)
    assert service.contract(number)["status"] == "to_send" and service.numbers()["spent_today_usd"] == 0.006
