"""SQLite storage for the pilot queue."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException

from backend.models import Activity, Decision, Payment, SignOff

DATA = Path(__file__).resolve().parents[1] / "data"
SEED_FILES = (
    "claims.json",
    "policies.json",
    "customers.json",
    "plans.json",
    "handlers.json",
    "company.json",
    "policy_wording.md",
)


def money_in_cents(record: dict) -> dict:
    result = {}
    for key, value in record.items():
        if key == "can_approve_over_limit":
            result[key] = value
        elif key.endswith(("_limit", "_max")) or key in {
            "amount",
            "amount_paid",
            "amount_claimed",
            "trip_cost",
            "deductible",
        }:
            result[f"{key}_cents"] = int(value * 100)
        else:
            result[key] = value
    return result


def read_source(name: str):
    text = (DATA / name).read_text(encoding="utf-8")
    if name.endswith(".md"):
        return text
    return json.loads(text, parse_float=Decimal, object_hook=money_in_cents)


def claim_records(data: dict):
    policies = {p["policy_id"]: p for p in data["policies.json"]}
    customers = {c["customer_id"]: c for c in data["customers.json"]}
    catalog = data["plans.json"]
    plans = {p["plan"]: p for p in catalog["plans"]}
    extras = {a["add_on"]: a for a in catalog["add_ons"]}
    for position, claim in enumerate(data["claims.json"]):
        policy = policies[claim["policy_id"]]
        detail = {
            **claim,
            "policy": policy,
            "customer": customers[claim["customer_id"]],
            "plan": {
                **plans[policy["plan"]],
                "deductible_applies_to": catalog["deductible_applies_to"],
            },
            "add_ons": [extras[key] for key in policy["add_ons"]],
        }
        yield claim["claim_id"], position, json.dumps(detail)


def seed(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY,
                position INTEGER UNIQUE NOT NULL,
                record TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting'
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS decisions (
                claim_id TEXT PRIMARY KEY REFERENCES claims(claim_id),
                record TEXT NOT NULL,
                sign_off TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                claim_id TEXT PRIMARY KEY REFERENCES decisions(claim_id),
                amount_cents INTEGER NOT NULL,
                paid_at TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY,
                claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                thread_id TEXT NOT NULL,
                step TEXT NOT NULL
            )
        """)
        if db.execute("SELECT 1 FROM claims LIMIT 1").fetchone():
            return
        db.execute("CREATE TABLE sources (name TEXT PRIMARY KEY, record TEXT NOT NULL)")
        data = {name: read_source(name) for name in SEED_FILES}
        db.executemany(
            "INSERT INTO claims (claim_id, position, record) VALUES (?, ?, ?)",
            claim_records(data),
        )
        db.executemany(
            "INSERT INTO sources VALUES (?, ?)",
            [
                (name, json.dumps(data[name]))
                for name in ("company.json", "handlers.json", "policy_wording.md")
            ],
        )


def source(path: Path, name: str):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT record FROM sources WHERE name = ?", (name,)
        ).fetchone()
        return json.loads(row[0])


def queue(path: Path) -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT claim_id, status,
                   record ->> '$.summary' AS summary,
                   record ->> '$.claim_type' AS claim_type,
                   record ->> '$.submitted_on' AS submitted_on,
                   record ->> '$.amount_claimed_cents' AS amount_claimed_cents
            FROM claims ORDER BY position
        """)
        return [dict(row) for row in rows]


def claim_detail(path: Path, claim_id: str) -> dict:
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            """
            SELECT c.record, c.status, d.record, d.sign_off, p.amount_cents, p.paid_at
            FROM claims AS c
            LEFT JOIN decisions AS d USING (claim_id)
            LEFT JOIN payments AS p USING (claim_id)
            WHERE c.claim_id = ?
            """,
            (claim_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Claim not found")
    record, status, decision, sign_off, amount, paid_at = row
    return {
        **json.loads(record),
        "status": status,
        "decision": json.loads(decision) if decision else None,
        "sign_off": json.loads(sign_off) if sign_off else None,
        "payment": {"amount_cents": amount, "paid_at": paid_at} if paid_at else None,
    }


@contextmanager
def claim_transaction(path: Path, claim_id: str):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status FROM claims WHERE claim_id = ?", (claim_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Claim not found")
        yield db, row[0]


def update_status(db: sqlite3.Connection, claim_id: str, status: str) -> None:
    db.execute("UPDATE claims SET status = ? WHERE claim_id = ?", (status, claim_id))


def approval_limit(db: sqlite3.Connection) -> int:
    row = db.execute(
        "SELECT record FROM sources WHERE name = 'company.json'"
    ).fetchone()
    return json.loads(row[0])["payout_approval_limit_cents"]


def start_claim(path: Path, claim_id: str) -> dict[str, str]:
    with claim_transaction(path, claim_id) as (db, status):
        if status != "waiting":
            raise HTTPException(409, "Only waiting claims can be started")
        update_status(db, claim_id, "in_progress")
    return {"status": "in_progress"}


def record_decision(path: Path, claim_id: str, decision: Decision) -> Decision:
    with claim_transaction(path, claim_id) as (db, status):
        if status != "in_progress":
            raise HTTPException(409, "Only claims in progress can receive a decision")
        next_status = "decided"
        if decision.payout_cents is not None and decision.payout_cents > approval_limit(
            db
        ):
            next_status = "waiting_for_sign_off"
        db.execute(
            "INSERT INTO decisions (claim_id, record) VALUES (?, ?)",
            (claim_id, decision.model_dump_json()),
        )
        update_status(db, claim_id, next_status)
    return decision


def can_sign_off(handler: dict) -> bool:
    # Phase 1 stored the sign-off flag as cents.
    return handler.get(
        "can_approve_over_limit", bool(handler.get("can_approve_over_limit_cents"))
    )


def sign_off_claim(path: Path, claim_id: str, handler_id: str) -> SignOff:
    with claim_transaction(path, claim_id) as (db, status):
        row = db.execute(
            "SELECT record FROM sources WHERE name = 'handlers.json'"
        ).fetchone()
        handler = next(
            (h for h in json.loads(row[0]) if h["handler_id"] == handler_id), None
        )
        if handler is None:
            raise HTTPException(404, "Handler not found")
        if not can_sign_off(handler):
            raise HTTPException(403, "Handler cannot sign off over-limit payouts")
        if status != "waiting_for_sign_off":
            raise HTTPException(409, "Claim is not waiting for sign-off")
        sign_off = SignOff(handler_id=handler_id, signed_at=datetime.now(UTC))
        updated = db.execute(
            "UPDATE decisions SET sign_off = ? WHERE claim_id = ? AND sign_off IS NULL",
            (sign_off.model_dump_json(), claim_id),
        )
        if not updated.rowcount:
            raise HTTPException(409, "Claim already has sign-off")
    return sign_off


def pay_claim(path: Path, claim_id: str, amount_cents: int) -> Payment:
    with claim_transaction(path, claim_id) as (db, _):
        row = db.execute(
            "SELECT record, sign_off FROM decisions WHERE claim_id = ?", (claim_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Claim has no decision")
        decision = Decision.model_validate_json(row[0])
        if decision.outcome != "approve" or decision.payout_cents != amount_cents:
            raise HTTPException(409, "Payment must match the approved payout")
        if amount_cents > approval_limit(db) and row[1] is None:
            raise HTTPException(409, "Handler sign-off is required")
        payment = Payment(amount_cents=amount_cents, paid_at=datetime.now(UTC))
        inserted = db.execute(
            "INSERT INTO payments VALUES (?, ?, ?) ON CONFLICT(claim_id) DO NOTHING",
            (claim_id, amount_cents, payment.paid_at.isoformat()),
        )
        if not inserted.rowcount:
            raise HTTPException(409, "Claim has already been paid")
        update_status(db, claim_id, "decided")
    return payment


def append_activity(path: Path, claim_id: str, event: Activity) -> dict:
    with claim_transaction(path, claim_id) as (db, _):
        inserted = db.execute(
            "INSERT INTO activity (claim_id, thread_id, step) VALUES (?, ?, ?)",
            (claim_id, event.thread_id, event.step),
        )
        return {"id": inserted.lastrowid, **event.model_dump()}


def list_activity(
    path: Path, claim_id: str, thread_id: str | None = None
) -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
        if (
            db.execute(
                "SELECT 1 FROM claims WHERE claim_id = ?", (claim_id,)
            ).fetchone()
            is None
        ):
            raise HTTPException(404, "Claim not found")
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """
            SELECT id, thread_id, step FROM activity
            WHERE claim_id = ? AND (? IS NULL OR thread_id = ?) ORDER BY id
            """,
            (claim_id, thread_id, thread_id),
        )
        return [dict(row) for row in rows]
