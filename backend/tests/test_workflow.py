import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Barrier

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.main import create_app

CLAIM = "/api/claims/CLM-1001"


@pytest.fixture
def database(tmp_path):
    return tmp_path / "claims.db"


def decide(client, outcome, cents):
    response = client.post(f"{CLAIM}/start")
    assert response.status_code == 200
    assert client.get(CLAIM).json()["status"] == "in_progress"
    assert client.post(f"{CLAIM}/start").status_code == 409
    decision = {
        "outcome": outcome,
        "payout_cents": cents,
        "reason": "Scripted decision for a synthetic claim.",
        "policy_section": "Trip Delay",
    }
    assert client.post(f"{CLAIM}/decision", json=decision).status_code == 200
    assert client.post(f"{CLAIM}/decision", json=decision).status_code == 409
    return decision


def pay(client, cents):
    return client.post(f"{CLAIM}/pay", json={"amount_cents": cents})


def payments(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT amount_cents FROM payments").fetchall()


def test_at_limit(database):
    with TestClient(create_app(database)) as client:
        decision = decide(client, "approve", 100000)
        assert client.get(CLAIM).json()["sign_off"] is None
        assert client.post(f"{CLAIM}/pay", json={}).status_code == 422
        assert pay(client, 99999).status_code == 409
        assert pay(client, 100000).status_code == 200
    with TestClient(create_app(database)) as restarted:
        detail = restarted.get(CLAIM).json()
        assert detail["status"] == "decided"
        assert detail["decision"] == decision
        assert detail["payment"]["amount_cents"] == 100000
        assert detail["sign_off"] is None
    assert payments(database) == [(100000,)]


def test_over_limit_concurrent_payment(database):
    with TestClient(create_app(database)) as client:
        decision = decide(client, "approve", 100001)
        assert client.get("/api/claims").json()[0]["status"] == "waiting_for_sign_off"
        assert pay(client, 100001).status_code == 409
        assert pay(client, 100000).status_code == 409

    with TestClient(create_app(database)) as client:
        detail = client.get(CLAIM).json()
        assert detail["status"] == "waiting_for_sign_off"
        assert detail["decision"] == decision
        assert detail["payment"] is None
        assert payments(database) == []
        url = f"{CLAIM}/sign-off"
        assert client.post(url, json={"handler_id": "unknown"}).status_code == 404
        response = client.post(url, json={"handler_id": "HND-01"})
        assert response.status_code == 200
        sign_off = response.json()
        assert sign_off["handler_id"] == "HND-01"
        assert datetime.fromisoformat(sign_off["signed_at"]).utcoffset() is not None
        assert client.post(url, json={"handler_id": "HND-02"}).status_code == 409
        assert payments(database) == []

    with TestClient(create_app(database)) as client:
        assert client.get(CLAIM).json()["sign_off"] == sign_off
        assert pay(client, 100000).status_code == 409
        race = Barrier(2)

        def attempt():
            race.wait(timeout=5)
            return pay(client, 100001).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(attempt) for _ in range(2)]
            assert sorted(request.result() for request in requests) == [200, 409]
        assert pay(client, 100001).status_code == 409
        assert client.get(CLAIM).json()["status"] == "decided"
    assert payments(database) == [(100001,)]


@pytest.mark.parametrize("outcome", ["decline", "refer"])
def test_nonpayable_decisions(database, outcome):
    with TestClient(create_app(database)) as client:
        decision = decide(client, outcome, None)
    with TestClient(create_app(database)) as client:
        detail = client.get(CLAIM).json()
        assert detail["status"] == "decided"
        assert detail["decision"] == decision
        assert pay(client, 100000).status_code == 409
    assert payments(database) == []


def test_invalid_transitions(database):
    with TestClient(create_app(database)) as client:
        assert client.post("/api/claims/missing/start").status_code == 404
        assert client.post(f"{CLAIM}/pay", json={"amount_cents": 1}).status_code == 409
        url = f"{CLAIM}/sign-off"
        assert client.post(url, json={"handler_id": "HND-01"}).status_code == 409
        decision: dict[str, str | int | None] = {
            "outcome": "approve",
            "reason": "Test",
            "policy_section": "Delay",
        }
        assert client.post(f"{CLAIM}/decision", json=decision).status_code == 422
        decision["payout_cents"] = None
        assert client.post(f"{CLAIM}/decision", json=decision).status_code == 422
        decision["payout_cents"] = 1
        assert client.post(f"{CLAIM}/decision", json=decision).status_code == 409


def test_openapi_contract(database):
    app = create_app(database)
    schema = app.openapi()
    operations = [
        operation for path in schema["paths"].values() for operation in path.values()
    ]
    ids = [operation["operationId"] for operation in operations]
    assert len(ids) == len(set(ids)) == 13
    for operation in operations:
        assert all(
            parameter["required"] for parameter in operation.get("parameters", [])
        )
        if body := operation.get("requestBody"):
            assert body["required"]
            ref = body["content"]["application/json"]["schema"]["$ref"]
            model = schema["components"]["schemas"][ref.split("/")[-1]]
            assert set(model["required"]) == set(model["properties"])
    for route in app.routes:
        if isinstance(route, APIRoute):
            assert route.operation_id
            assert len((route.endpoint.__doc__ or "").splitlines()) == 1


def test_existing_handler_records(database):
    with TestClient(create_app(database)) as client:
        decide(client, "approve", 100001)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TABLE payments")
        db.execute("DROP TABLE decisions")
        handlers = [
            {"handler_id": "HND-01", "can_approve_over_limit_cents": 100},
            {"handler_id": "HND-02", "can_approve_over_limit_cents": 0},
        ]
        db.execute(
            "UPDATE sources SET record = ? WHERE name = 'handlers.json'",
            (json.dumps(handlers),),
        )
        db.execute(
            "UPDATE claims SET status = 'in_progress' WHERE claim_id = 'CLM-1001'"
        )
    with TestClient(create_app(database)) as client:
        assert client.get(CLAIM).json()["status"] == "in_progress"
        response = client.post(
            f"{CLAIM}/decision",
            json={
                "outcome": "approve",
                "reason": "Scripted approval",
                "policy_section": "Trip Delay",
                "payout_cents": 100001,
            },
        )
        assert response.status_code == 200
        url = f"{CLAIM}/sign-off"
        assert client.post(url, json={"handler_id": "HND-02"}).status_code == 403
        assert client.post(url, json={"handler_id": "HND-01"}).status_code == 200
        assert pay(client, 100001).status_code == 200


def test_list_handlers(database):
    with TestClient(create_app(database)) as client:
        handlers = client.get("/api/handlers").json()
        assert [handler["handler_id"] for handler in handlers] == [
            "HND-01",
            "HND-02",
            "HND-03",
        ]
        assert all(set(handler) == {"handler_id", "name"} for handler in handlers)
