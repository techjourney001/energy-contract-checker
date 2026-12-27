"""REST API, and the web page if it was built. The documentation is at /docs."""
from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from energy_checker import config
from energy_checker.bills import BadFile
from energy_checker.llm import ModelError
from energy_checker.reading import UnreadableFile
from energy_checker.service import ConfirmedTerms, NotAllowed, NotFound, Person, Service
from energy_checker.store import Store, audit, claims, outbox

ROLES = ("analyst", "approver")


def read_keys(text: str) -> dict[str, Person]:
    """name:role:key, separated by commas."""
    people = {}
    for entry in filter(None, (e.strip() for e in text.split(","))):
        parts = [p.strip() for p in entry.split(":", 2)]
        if len(parts) != 3 or parts[1] not in ROLES or not all(parts):
            raise ValueError("API_KEYS must have the form name:role:key, with the role analyst or approver")
        people[parts[2]] = Person(parts[0], parts[1])
    if len({p.name for p in people.values()}) != len(people):
        raise ValueError("API_KEYS has the same name twice: names decide who may approve")
    return people


@asynccontextmanager
async def start(app: FastAPI):
    if not hasattr(app.state, "service"):
        app.state.service = Service(Store(config.DATABASE_URL, config.DATA))
    app.state.people = read_keys(config.API_KEYS)
    yield


app = FastAPI(title="Energy contract checker", version="1.0.0", lifespan=start)


def service(request: Request) -> Service:
    return request.app.state.service


def person(request: Request, authorization: Annotated[str, Header()] = "", x_demo_person: Annotated[str, Header()] = "") -> Person:
    given = authorization.removeprefix("Bearer ").encode()
    for key, found in request.app.state.people.items():
        if secrets.compare_digest(key.encode(), given):
            return found
    if config.DEMO_SIGN_IN and not authorization and x_demo_person in config.DEMO_PEOPLE:
        return Person(x_demo_person, config.DEMO_PEOPLE[x_demo_person])
    raise HTTPException(401, "A valid key is needed")


Work = Annotated[Service, Depends(service)]
Who = Annotated[Person, Depends(person)]


def answer_with(status: int):
    return lambda _, error: JSONResponse({"detail": str(error)}, status)


for error_type, status in ((NotAllowed, 409), (NotFound, 404), (UnreadableFile, 422), (BadFile, 422), (ModelError, 502)):
    app.add_exception_handler(error_type, answer_with(status))


class Words(BaseModel):
    words: str = Field(min_length=2, max_length=200)


class Note(BaseModel):
    note: str | None = Field(None, max_length=1000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/sign-in")
def sign_in_options() -> dict:
    return {"demo_people": config.DEMO_PEOPLE if config.DEMO_SIGN_IN else {}}


@app.get("/api/me")
def me(who: Who, work: Work) -> dict:
    return {"name": who.name, "role": who.role, **work.numbers()}


def content(file: UploadFile) -> bytes:
    data = file.file.read(config.MAX_FILE_BYTES + 1)
    if len(data) > config.MAX_FILE_BYTES:
        raise UnreadableFile(f"The file is larger than {config.MAX_FILE_BYTES // 1_000_000} MB")
    return data


@app.get("/api/samples")
def samples(_: Who) -> dict:
    """The simulated files, for the demo."""
    return {"contracts": sorted(p.name for p in (config.DATA / "contracts").glob("*.pdf")), "bills": (config.DATA / "bills.csv").exists()}


@app.post("/api/samples/contracts/{name}", status_code=201)
def use_sample(name: str, who: Who, work: Work) -> dict:
    found = next((p for p in (config.DATA / "contracts").glob("*.pdf") if p.name == name), None)
    if not found:
        raise NotFound("There is no such sample")
    return work.contract(work.upload(who, name, found.read_bytes()))


@app.post("/api/samples/bills", status_code=201)
def use_sample_bills(who: Who, work: Work) -> dict:
    return work.import_bills(who, Path(config.DATA / "bills.csv").read_bytes())


@app.post("/api/contracts", status_code=201)
def upload(file: UploadFile, who: Who, work: Work) -> dict:
    return work.contract(work.upload(who, file.filename or "", content(file)))


@app.get("/api/contracts")
def list_contracts(_: Who, work: Work) -> list[dict]:
    return work.contract_list()


@app.get("/api/contracts/{contract_id}")
def one_contract(contract_id: int, _: Who, work: Work) -> dict:
    return work.contract(contract_id)


@app.delete("/api/contracts/{contract_id}", status_code=204)
def delete_contract(contract_id: int, who: Who, work: Work) -> None:
    work.delete(who, contract_id)


@app.post("/api/contracts/{contract_id}/hide")
def hide(contract_id: int, words: Words, who: Who, work: Work) -> dict:
    work.hide(who, contract_id, words.words)
    return work.contract(contract_id)


@app.post("/api/contracts/{contract_id}/read")
def read(contract_id: int, who: Who, work: Work) -> dict:
    work.read(who, contract_id)
    return work.contract(contract_id)


@app.post("/api/contracts/{contract_id}/confirm")
def confirm(contract_id: int, terms: ConfirmedTerms, who: Who, work: Work) -> dict:
    work.confirm(who, contract_id, terms)
    return work.contract(contract_id)


@app.post("/api/contracts/{contract_id}/claim", status_code=201)
def propose_claim(contract_id: int, who: Who, work: Work) -> dict:
    return {"claim_id": work.propose_claim(who, contract_id)}


@app.post("/api/bills", status_code=201)
def import_bills(file: UploadFile, who: Who, work: Work) -> dict:
    return work.import_bills(who, content(file))


@app.get("/api/bills")
def list_bills(_: Who, work: Work) -> list[dict]:
    """Every bill with its findings, calculated now."""
    return work.results()


@app.get("/api/claims")
def list_claims(_: Who, work: Work) -> list[dict]:
    return work.store.rows(select(claims).order_by(claims.c.id.desc()))


@app.post("/api/claims/{claim_id}/{decision}")
def decide(claim_id: int, decision: Literal["approve", "reject"], note: Note, who: Who, work: Work) -> dict:
    work.decide(who, claim_id, decision == "approve", note.note)
    return {"claim_id": claim_id, "status": "approved" if decision == "approve" else "rejected"}


@app.get("/api/outbox")
def list_outbox(_: Who, work: Work) -> list[dict]:
    """Approved emails for a mail connector. The claim id is the key that stops a second delivery."""
    return work.store.rows(select(outbox).order_by(outbox.c.claim_id.desc()))


@app.get("/api/audit")
def audit_log(_: Who, work: Work) -> dict:
    return {"intact": work.store.audit_is_intact(), "lines": work.store.rows(select(audit).order_by(audit.c.id.desc()).limit(200))}


if config.WEB.is_dir():
    app.mount("/assets", StaticFiles(directory=config.WEB / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(config.WEB / "index.html", headers={
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"})
