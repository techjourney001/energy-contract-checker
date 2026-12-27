import pytest
from conftest import BILLS, add_contract, pdf
from fastapi.testclient import TestClient

from energy_checker import config
from energy_checker.api import app, read_keys

ANA, BEN = {"Authorization": "Bearer key-a"}, {"Authorization": "Bearer key-b"}


@pytest.fixture
def client(service, monkeypatch):
    monkeypatch.setattr(config, "API_KEYS", "Ana:analyst:key-a, Ben:approver:key-b")
    monkeypatch.setattr(config, "DEMO_SIGN_IN", False)
    app.state.service = service
    with TestClient(app) as made:
        yield made
    del app.state.service


def test_every_address_needs_a_key(client):
    paths = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api/") for m in r.methods if r.path != "/api/sign-in"]
    assert len(paths) > 15
    for method, path in paths:
        path = path.replace("{contract_id}", "1").replace("{claim_id}", "1").replace("{decision}", "approve").replace("{name}", "C01.pdf")
        assert client.request(method, path, headers={"X-Demo-Person": "Ben"}).status_code == 401, path
        assert client.request(method, path, headers={"Authorization": "Bearer wrong"}).status_code == 401, path


def test_the_whole_way(client, service):
    number = client.post("/api/contracts", headers=ANA, files={"file": ("C02.pdf", pdf("C02"))}).json()["id"]
    read = client.post(f"/api/contracts/{number}/read", headers=ANA).json()
    assert read["status"] == "to_confirm" and not read["problems"]
    terms = {k: v if k == "fuel" else v["value"] for k, v in read["answer"].items() if k != "meters"}
    terms["notice_days"] = int(terms["notice_days"])
    terms["meters"] = [{k: v["value"] for k, v in m.items()} for m in read["answer"]["meters"]]
    assert client.post(f"/api/contracts/{number}/confirm", headers=ANA, json=terms | {"extra": 1}).status_code == 422
    assert client.post(f"/api/contracts/{number}/confirm", headers=ANA, json=terms).json()["renewal"]["notice_by"] == "2028-05-31"
    assert client.post("/api/bills", headers=ANA, files={"file": ("bills.csv", BILLS)}).json()["added"] == 161
    claim = client.post(f"/api/contracts/{number}/claim", headers=ANA).json()["claim_id"]
    assert client.post(f"/api/claims/{claim}/approve", headers=ANA, json={}).status_code == 409
    assert client.post(f"/api/claims/{claim}/approve", headers=BEN, json={"note": "ok"}).json()["status"] == "approved"
    assert len(client.get("/api/outbox", headers=BEN).json()) == 1 and client.get("/api/audit", headers=BEN).json()["intact"]


def test_bad_input_gets_a_clear_answer(client, service, monkeypatch):
    assert client.post("/api/contracts", headers=ANA, files={"file": ("a.pdf", b"text")}).status_code == 422
    assert client.post("/api/bills", headers=ANA, files={"file": ("a.csv", b"a,b\n1,2\n")}).status_code == 422
    assert client.get("/api/contracts/99", headers=ANA).status_code == 404
    assert client.post("/api/samples/contracts/..%2Fbills.csv", headers=ANA).status_code == 404
    assert client.post(f"/api/contracts/{add_contract(service, 'C01')}/read", headers=ANA).status_code == 409
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 10)
    assert client.post("/api/contracts", headers=ANA, files={"file": ("a.pdf", b"x" * 11)}).status_code == 422


def test_demo_sign_in_is_only_for_the_demo(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_SIGN_IN", True)
    assert client.get("/api/me", headers={"X-Demo-Person": "Ben"}).json()["role"] == "approver"
    assert client.get("/api/me", headers={"X-Demo-Person": "Eve"}).status_code == 401


@pytest.mark.parametrize("keys", ["Ana:analyst", "Ana:admin:k", "Ana:analyst:k1,Ana:approver:k2"])
def test_bad_keys_stop_the_start(keys):
    with pytest.raises(ValueError, match="API_KEYS"):
        read_keys(keys)
