"""SQLite storage for the pilot queue."""

import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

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
        if key.endswith(("_limit", "_max")) or key in {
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


def claim_detail(path: Path, claim_id: str) -> dict | None:
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT record, status FROM claims WHERE claim_id = ?", (claim_id,)
        ).fetchone()
    if row is None:
        return None
    return {**json.loads(row[0]), "status": row[1]}
