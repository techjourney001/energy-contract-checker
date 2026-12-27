"""The database: contracts, bills, claims, costs and the audit log. SQLite or PostgreSQL."""
from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    Connection,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    insert,
    inspect,
    select,
    text,
)

meta = MetaData()
# ---------- Records of the company (simulated) ----------
meters = Table("meters", meta, Column("meter_number", String, primary_key=True), Column("site", String, nullable=False),
               Column("removed_on", String))
suppliers = Table("suppliers", meta, Column("supplier", String, primary_key=True), Column("billing_email", String, nullable=False))
# ---------- What the application adds ----------
# The file itself is not kept, only its text after the redaction and a fingerprint that recognises the same file
contracts = Table("contracts", meta, Column("id", Integer, primary_key=True), Column("at", String, nullable=False),
                  Column("file_name", String, nullable=False), Column("sha256", String, nullable=False, unique=True),
                  Column("uploaded_by", String, nullable=False), Column("pages", JSON, nullable=False), Column("hidden", JSON, nullable=False),
                  Column("scanned", Integer, nullable=False), Column("status", String, nullable=False),   # to_send, to_confirm, confirmed
                  Column("answer", JSON), Column("problems", JSON), Column("model", String), Column("cost_usd", Float),
                  Column("terms", JSON), Column("confirmed_by", String), Column("confirmed_at", String))
bills = Table("bills", meta, Column("id", Integer, primary_key=True), Column("supplier", String, nullable=False),
              Column("bill_number", String, nullable=False), Column("row", JSON, nullable=False), Column("imported_by", String, nullable=False),
              Column("at", String, nullable=False), UniqueConstraint("supplier", "bill_number"))
claims = Table("claims", meta, Column("id", Integer, primary_key=True), Column("at", String, nullable=False),
               Column("contract_id", ForeignKey("contracts.id"), nullable=False), Column("supplier", String, nullable=False),
               Column("total_pence", Integer, nullable=False), Column("items", JSON, nullable=False), Column("email", JSON, nullable=False),
               Column("status", String, nullable=False), Column("requested_by", String, nullable=False),         # waiting, approved, rejected
               Column("decided_by", String), Column("decided_at", String), Column("note", Text))
# A row is written when a claim is proposed, and removed if it is rejected. So a bill cannot be claimed twice.
claimed = Table("claimed_bills", meta, Column("bill_id", ForeignKey("bills.id"), primary_key=True),
                Column("claim_id", ForeignKey("claims.id"), nullable=False))
# Written in the same transaction as the approval. A connector sends each email once, with the claim id as its key.
outbox = Table("outbox", meta, Column("claim_id", ForeignKey("claims.id"), primary_key=True), Column("email", JSON, nullable=False),
               Column("at", String, nullable=False))
usage = Table("usage", meta, Column("id", Integer, primary_key=True), Column("at", String, nullable=False),
              Column("model", String, nullable=False), Column("purpose", String, nullable=False),
              Column("input_tokens", Integer, nullable=False), Column("output_tokens", Integer, nullable=False),
              Column("cost_usd", Float, nullable=False))
audit = Table("audit", meta, Column("id", Integer, primary_key=True), Column("at", String, nullable=False),
              Column("person", String, nullable=False), Column("event", String, nullable=False), Column("subject_id", Integer),
              Column("detail", Text, nullable=False), Column("previous_hash", String, nullable=False),
              Column("hash", String, nullable=False))

READ_ONLY_AUDIT = {
    "sqlite": [f"CREATE TRIGGER audit_no_{action} BEFORE {action} ON audit "
               "BEGIN SELECT RAISE(ABORT, 'the audit log cannot be changed'); END" for action in ("update", "delete")],
    "postgresql": ["CREATE FUNCTION audit_read_only() RETURNS trigger LANGUAGE plpgsql AS "
                   "$$ BEGIN RAISE EXCEPTION 'the audit log cannot be changed'; END $$",
                   "CREATE TRIGGER audit_read_only BEFORE UPDATE OR DELETE ON audit "
                   "FOR EACH ROW EXECUTE FUNCTION audit_read_only()"]}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, url: str, data: Path):
        self.engine = create_engine(url)
        if self.engine.dialect.name == "sqlite":
            if self.engine.url.database:
                Path(self.engine.url.database).parent.mkdir(parents=True, exist_ok=True)
            event.listen(self.engine, "connect", _sqlite_connect)
            event.listen(self.engine, "begin", _sqlite_begin)
        with self.write() as db:
            if not inspect(db).has_table("audit"):
                meta.create_all(db)
                for statement in READ_ONLY_AUDIT[self.engine.dialect.name]:
                    db.execute(text(statement))
                for table in (meters, suppliers):
                    with (data / f"{table.name}.csv").open(encoding="utf-8", newline="") as file:
                        db.execute(insert(table), [{k: v or None for k, v in row.items()} for row in csv.DictReader(file)])

    @contextmanager
    def write(self) -> Iterator[Connection]:
        """One writer at a time. Two people who approve in the same second therefore cannot both succeed."""
        with self.engine.connect().execution_options(one_writer=True) as db, db.begin():
            if db.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(7202)"))
            yield db

    def rows(self, query) -> list[dict]:
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(query).mappings()]

    def spent_today(self) -> float:
        with self.engine.connect() as db:
            return db.scalar(select(func.coalesce(func.sum(usage.c.cost_usd), 0.0)).where(usage.c.at.startswith(now()[:10])))

    def audit_is_intact(self) -> bool:
        previous = ""
        for r in self.rows(select(audit).order_by(audit.c.id)):
            if r["previous_hash"] != previous or r["hash"] != _hash(r):
                return False
            previous = r["hash"]
        return True


def add_audit(db: Connection, person: str, what: str, subject_id: int | None = None, **detail) -> None:
    """Add a line, inside a write transaction. It holds no text of a contract."""
    last = db.scalar(select(audit.c.hash).order_by(audit.c.id.desc()).limit(1))
    line = {"at": now(), "person": person, "event": what, "subject_id": subject_id,
            "detail": json.dumps(detail, ensure_ascii=False, sort_keys=True), "previous_hash": last or ""}
    db.execute(insert(audit).values(**line, hash=_hash(line)))


def _hash(line: dict) -> str:
    parts = [line[k] for k in ("at", "person", "event", "subject_id", "detail", "previous_hash")]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _sqlite_connect(connection, _) -> None:
    connection.isolation_level = None       # SQLAlchemy sends BEGIN itself, see below
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")


def _sqlite_begin(db: Connection) -> None:
    db.exec_driver_sql("BEGIN IMMEDIATE" if db.get_execution_options().get("one_writer") else "BEGIN")
