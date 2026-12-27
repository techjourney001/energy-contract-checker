"""What people can do: upload, confirm, import, claim, approve. Every write happens here, in one transaction."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, delete, insert, select, update

from energy_checker import config, extraction, meters, reading, redaction
from energy_checker.bills import Agreement, BadFile, Bill, Result, check_all, read_csv
from energy_checker.llm import ModelError, Usage, get_model
from energy_checker.store import Store, add_audit, bills, claimed, claims, contracts, now, outbox, suppliers, usage
from energy_checker.store import meters as meter_records


class NotAllowed(Exception):
    """The person may not do this. The message says why."""


class NotFound(Exception):
    pass


class LimitReached(ModelError):
    """The next call could pass the daily limit."""


@dataclass(frozen=True)
class Person:
    name: str
    role: str       # analyst or approver


class ConfirmedMeter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    meter_number: str = Field(pattern=r"^\d{6,13}$")
    unit_rate: Decimal = Field(gt=0, lt=1000, max_digits=8)
    standing_charge: Decimal = Field(ge=0, lt=100_000, max_digits=9)


class ConfirmedTerms(BaseModel):
    """What a person has compared with the contract. Bills are checked against these values only."""
    model_config = ConfigDict(extra="forbid")
    contract_number: str = Field(min_length=1, max_length=60)
    supplier: str = Field(min_length=1, max_length=120)
    fuel: Literal["electricity", "gas"]
    start_date: date
    end_date: date
    micro_business: bool
    notice_days: int | None = Field(None, ge=0, le=730)
    meters: list[ConfirmedMeter] = Field(min_length=1, max_length=200)


class Service:
    def __init__(self, store: Store, model=None):
        self.store, self.model = store, model or get_model(config.PROVIDER)

    # ---------- Contracts ----------

    def upload(self, person: Person, file_name: str, content: bytes) -> int:
        """Reads the text and hides personal data. Nothing is sent to a model yet, and the file is not kept."""
        fingerprint = hashlib.sha256(content).hexdigest()
        if self.store.rows(select(contracts.c.id).where(contracts.c.sha256 == fingerprint)):
            raise NotAllowed("This file was already uploaded")
        pages = reading.read_pdf(content)
        known = tuple(row["supplier"] for row in self.store.rows(select(suppliers.c.supplier)))
        text, hidden = redaction.redact([p.text for p in pages], known)
        with self.store.write() as db:
            if db.scalar(select(contracts.c.id).where(contracts.c.sha256 == fingerprint)):
                raise NotAllowed("This file was already uploaded")
            contract_id = db.scalar(insert(contracts).values(
                at=now(), file_name=_plain(file_name), sha256=fingerprint, uploaded_by=person.name, pages=text, hidden=hidden,
                scanned=sum(p.scanned for p in pages), status="to_send").returning(contracts.c.id))
            add_audit(db, person.name, "contract uploaded", contract_id, hidden=sum(hidden.values()), pages=len(pages))
        return contract_id

    def hide(self, person: Person, contract_id: int, words: str) -> None:
        """A person hides something that the redaction has missed, before the text is sent."""
        with self.store.write() as db:
            contract = self._contract(db, contract_id, "to_send")
            hidden = dict(contract["hidden"])
            hidden["HIDDEN"] = hidden.get("HIDDEN", 0) + 1
            pages, count = redaction.hide(contract["pages"], words, hidden["HIDDEN"])
            if not count:
                raise NotAllowed("These words are not in the text")
            db.execute(update(contracts).where(contracts.c.id == contract_id).values(pages=pages, hidden=hidden))
            add_audit(db, person.name, "words hidden", contract_id, places=count)

    def read(self, person: Person, contract_id: int) -> None:
        """Sends the redacted text to the model. A person has seen exactly this text."""
        with self.store.engine.connect() as db:
            contract = self._contract(db, contract_id, "to_send")
        cost = 0.0

        def ask(system: str, user: str, schema: type[BaseModel]) -> BaseModel:
            nonlocal cost
            most = Usage(self.model.model, (len(system) + len(user) + 3000) // 2, config.MAX_OUTPUT_TOKENS).cost_usd
            if most and self.store.spent_today() + most > config.DAILY_LIMIT_USD:
                raise LimitReached(f"The daily limit of ${config.DAILY_LIMIT_USD:.2f} for the language model would be exceeded")
            try:
                answer, used = self.model.generate(system, user, schema)
            except ModelError as error:
                if error.usage:
                    self._spend(error.usage)
                raise
            self._spend(used)
            cost += used.cost_usd
            return answer

        terms, problems = extraction.read_terms(ask, contract["pages"])
        with self.store.write() as db:
            current = self._contract(db, contract_id, "to_send")
            if current["pages"] != contract["pages"]:
                raise NotAllowed("The text was changed in the meantime. Please try again")
            db.execute(update(contracts).where(contracts.c.id == contract_id).values(
                status="to_confirm", answer=terms.model_dump(), problems=problems, model=self.model.model, cost_usd=cost))
            add_audit(db, person.name, "terms read", contract_id, model=self.model.model, problems=len(problems))

    def _spend(self, used: Usage) -> None:
        with self.store.write() as db:
            db.execute(insert(usage).values(at=now(), model=used.model, purpose="contract", input_tokens=used.input_tokens,
                                            output_tokens=used.output_tokens, cost_usd=used.cost_usd))

    def confirm(self, person: Person, contract_id: int, terms: ConfirmedTerms) -> None:
        if terms.start_date >= terms.end_date:
            raise NotAllowed("The end date must be after the start date")
        for meter in terms.meters:
            if wrong := meters.problem(meter.meter_number, terms.fuel):
                raise NotAllowed(wrong)
        if len({m.meter_number for m in terms.meters}) < len(terms.meters):
            raise NotAllowed("The same meter is listed twice")
        with self.store.write() as db:
            contract = self._contract(db, contract_id, "to_confirm")
            for number, listed in self._agreements(db).items():
                for other in listed:
                    if number in {m.meter_number for m in terms.meters} and other.start <= terms.end_date and terms.start_date <= other.end:
                        raise NotAllowed(f"Contract {other.contract_id} already covers meter {number} in this period")
            db.execute(update(contracts).where(contracts.c.id == contract_id).values(
                status="confirmed", terms=terms.model_dump(mode="json"), confirmed_by=person.name, confirmed_at=now()))
            add_audit(db, person.name, "terms confirmed", contract_id, changed=_changed(contract["answer"], terms))

    def delete(self, person: Person, contract_id: int) -> None:
        """Only before the confirmation: later, claims may depend on it."""
        with self.store.write() as db:
            contract = self._contract(db, contract_id)
            if contract["status"] == "confirmed":
                raise NotAllowed("A confirmed contract cannot be deleted")
            db.execute(delete(contracts).where(contracts.c.id == contract_id))
            add_audit(db, person.name, "contract deleted", contract_id)

    @staticmethod
    def _contract(db: Connection, contract_id: int, status: str | None = None) -> dict:
        found = db.execute(select(contracts).where(contracts.c.id == contract_id)).mappings().first()
        if not found:
            raise NotFound(f"There is no contract {contract_id}")
        if status and found["status"] != status:
            raise NotAllowed("This step was already done")
        return dict(found)

    # ---------- Bills ----------

    def import_bills(self, person: Person, content: bytes) -> dict[str, int]:
        """A bill that is already here is skipped. The same number with other values stops the import."""
        if len(content) > config.MAX_FILE_BYTES:
            raise BadFile("The file is too large")
        rows = read_csv(content)
        with self.store.write() as db:
            known = {(b["supplier"], b["bill_number"]): b["row"] for b in db.execute(select(bills)).mappings()}
            new = []
            for bill in rows:
                row = {k: None if v is None else str(v) for k, v in asdict(bill).items()}
                key = (bill.supplier, bill.bill_number)
                if key not in known:
                    new.append({"supplier": bill.supplier, "bill_number": bill.bill_number, "row": row, "imported_by": person.name, "at": now()})
                elif known[key] != row:
                    raise BadFile(f"Bill {bill.bill_number} is already here with other values")
            if new:
                db.execute(insert(bills), new)
            add_audit(db, person.name, "bills imported", None, added=len(new), skipped=len(rows) - len(new))
        return {"added": len(new), "skipped": len(rows) - len(new)}

    @staticmethod
    def _agreements(db: Connection) -> dict[str, list[Agreement]]:
        found: dict[str, list[Agreement]] = {}
        for c in db.execute(select(contracts.c.id, contracts.c.terms).where(contracts.c.status == "confirmed")).mappings():
            t = ConfirmedTerms.model_validate(c["terms"])
            for m in t.meters:
                found.setdefault(m.meter_number, []).append(Agreement(
                    c["id"], t.supplier, t.fuel, t.start_date, t.end_date, t.micro_business, m.unit_rate, m.standing_charge))
        return found

    def _check(self, db: Connection) -> dict[int, Result]:
        """Always calculated from the current contracts and bills, so a result is never out of date."""
        ids, listed = {}, []
        for b in db.execute(select(bills)).mappings():
            bill = _bill(b["row"])
            ids[(bill.supplier, bill.bill_number)] = b["id"]
            listed.append(bill)
        removed = {m["meter_number"]: date.fromisoformat(m["removed_on"])
                   for m in db.execute(select(meter_records).where(meter_records.c.removed_on.is_not(None))).mappings()}
        return {ids[(r.bill.supplier, r.bill.bill_number)]: r for r in check_all(listed, self._agreements(db), removed)}

    def results(self) -> list[dict]:
        with self.store.engine.connect() as db:
            in_claim = {c["bill_id"]: c["claim_id"] for c in db.execute(select(claimed)).mappings()}
            sites = {m["meter_number"]: m["site"] for m in db.execute(select(meter_records)).mappings()}
            return [{"id": i, "bill": asdict(r.bill), "site": sites.get(r.bill.meter_number), "contract_id": r.contract_id, "expected": r.expected,
                     "findings": [asdict(f) | {"treatment": f.treatment} for f in r.findings], "claim_id": in_claim.get(i)}
                    for i, r in self._check(db).items()]

    # ---------- Claims ----------

    def propose_claim(self, person: Person, contract_id: int) -> int:
        """One claim for all bills of a contract that ask too much and are not in a claim yet."""
        with self.store.write() as db:
            contract = self._contract(db, contract_id, "confirmed")
            done = set(db.scalars(select(claimed.c.bill_id)))
            items = [item for i, r in self._check(db).items() if r.contract_id == contract_id and i not in done and (item := _item(i, r))]
            if not items:
                raise NotAllowed("There is nothing to claim for this contract")
            supplier = contract["terms"]["supplier"]
            to = db.scalar(select(suppliers.c.billing_email).where(suppliers.c.supplier == supplier))
            if not to:
                raise NotAllowed(f"There is no billing address for {supplier} in the records")
            total = sum(item["pence"] for item in items)
            claim_id = db.scalar(insert(claims).values(
                at=now(), contract_id=contract_id, supplier=supplier, total_pence=total, items=items, status="waiting", requested_by=person.name,
                email={"to": to, **_email(contract["terms"]["contract_number"], items, total)}).returning(claims.c.id))
            db.execute(insert(claimed), [{"bill_id": item["bill_id"], "claim_id": claim_id} for item in items])
            add_audit(db, person.name, "claim proposed", claim_id, bills=len(items), total_pence=total)
        return claim_id

    def decide(self, person: Person, claim_id: int, approve: bool, note: str | None = None) -> None:
        """Approve or reject. The decision, the email in the outbox and the audit line are saved together, or not at all."""
        with self.store.write() as db:
            claim = db.execute(select(claims).where(claims.c.id == claim_id)).mappings().first()
            if claim is None:
                raise NotFound(f"There is no claim {claim_id}")
            if person.role != "approver":
                raise NotAllowed("Your role cannot decide. Ask an approver")
            if claim["requested_by"] == person.name:
                raise NotAllowed("Another person must decide: you prepared this claim")
            if claim["status"] != "waiting":
                raise NotAllowed(f"This was already {claim['status']} by {claim['decided_by']}")
            if approve:
                results = self._check(db)
                if [_item(item["bill_id"], results[item["bill_id"]]) for item in claim["items"]] != claim["items"]:
                    raise NotAllowed("The contract or the bills changed after this was prepared. Reject it and prepare a new claim")
                db.execute(insert(outbox).values(claim_id=claim_id, email=claim["email"], at=now()))
            else:
                db.execute(delete(claimed).where(claimed.c.claim_id == claim_id))
            status = "approved" if approve else "rejected"
            db.execute(update(claims).where(claims.c.id == claim_id).values(status=status, decided_by=person.name, decided_at=now(), note=note))
            add_audit(db, person.name, f"claim {status}", claim_id, total_pence=claim["total_pence"])

    # ---------- Overview ----------

    def contract_list(self) -> list[dict]:
        columns = [c for c in contracts.c if c.name not in ("pages", "answer", "sha256")]
        return [c | {"renewal": _renewal(c["terms"])} for c in self.store.rows(select(*columns).order_by(contracts.c.id.desc()))]

    def contract(self, contract_id: int) -> dict:
        with self.store.engine.connect() as db:
            found = self._contract(db, contract_id)
        marks = [redaction.marks(page) for page in found["pages"]] if found["status"] == "to_send" else []
        return found | {"renewal": _renewal(found["terms"]), "marks": marks}

    def numbers(self) -> dict:
        return {"spent_today_usd": round(self.store.spent_today(), 4), "daily_limit_usd": config.DAILY_LIMIT_USD, "model": self.model.model,
                "sends_data": self.model.model != config.MODELS["offline"]}


def _plain(name: str) -> str:
    return re.sub(r"[^\w .()-]", "", name.replace("\\", "/").split("/")[-1])[:120] or "contract.pdf"


def _bill(row: dict) -> Bill:
    kinds = {"str": str, "date": date.fromisoformat, "int": int}
    return Bill(**{k: None if v is None else kinds.get(Bill.__annotations__[k], Decimal)(v) for k, v in row.items()})


def _item(bill_id: int, result: Result) -> dict | None:
    found = [f for f in result.findings if f.treatment == "claim"]
    if not found:
        return None
    b = result.bill
    return {"bill_id": bill_id, "bill_number": b.bill_number, "period": f"{b.period_start:%d/%m/%Y} to {b.period_end:%d/%m/%Y}",
            "meter_number": b.meter_number, "pence": int(sum(f.amount for f in found) * 100), "reasons": [f.detail for f in found]}


def _email(contract_number: str, items: list[dict], total: int) -> dict:
    """A template: no model writes figures that a supplier will check."""
    lines = "\n".join(f"- Bill {i['bill_number']}, meter {i['meter_number']}, {i['period']}: £{i['pence'] / 100:,.2f}\n  {'. '.join(i['reasons'])}."
                      for i in items)
    return {"subject": f"Billing errors on contract {contract_number}",
            "body": f"Hello,\n\nWe compared your bills with contract {contract_number} and found charges that do not agree with it:\n\n{lines}\n\n"
                    f"The total is £{total / 100:,.2f}, including VAT. Please correct the bills and refund this amount, or tell us why you "
                    "see it differently.\n\nKind regards,\nEnergy team"}


def _changed(answer: dict, terms: ConfirmedTerms) -> list[str]:
    """Which fields the person has corrected. This shows how good the model is in daily use."""
    given = terms.model_dump()
    changed = [k for k in ("contract_number", "supplier", "start_date", "end_date", "micro_business", "notice_days")
               if str((answer[k] or {}).get("value")).removesuffix(".0") != str(given[k])]
    changed += [] if answer["fuel"] == terms.fuel else ["fuel"]
    read = [(m["meter_number"]["value"], *(Decimal(str(m[k]["value"])) for k in ("unit_rate", "standing_charge"))) for m in answer["meters"]]
    return changed + ([] if read == [(m.meter_number, m.unit_rate, m.standing_charge) for m in terms.meters] else ["meters"])


def _renewal(terms: dict | None) -> dict | None:
    """The last day to give notice, so that a contract does not run into higher prices."""
    if not terms or terms["notice_days"] is None:
        return None
    end = date.fromisoformat(terms["end_date"])
    return {"end": end, "notice_by": end - timedelta(days=terms["notice_days"])}
