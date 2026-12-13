import json
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from backend import store
from backend.main import create_app


def test_queue_restart(tmp_path):
    path = tmp_path / "claims.db"
    claims = json.loads((store.DATA / "claims.json").read_text(encoding="utf-8"))
    expected = [claim["claim_id"] for claim in claims]
    store.seed(path)
    with TestClient(create_app(path)) as client:
        response = client.get("/api/claims")
        assert response.status_code == 200
        rows = response.json()
        ids = [row["claim_id"] for row in rows]
        assert ids == expected
        assert len(ids) == len(set(ids)) == 25
        for claim_id in ids:
            detail = client.get(f"/api/claims/{claim_id}")
            assert detail.json()["claim_id"] == claim_id
        assert all(row["status"] == "waiting" for row in rows)
        assert rows[0]["amount_claimed_cents"] == 42000

    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "UPDATE claims SET status = 'in_progress' WHERE claim_id = 'CLM-1001'"
        )

    with TestClient(create_app(path)) as restarted:
        assert restarted.get("/api/claims").json()[0]["status"] == "in_progress"
        assert restarted.get("/api/claims/CLM-1001").json()["status"] == "in_progress"


def test_claim(tmp_path):
    with TestClient(create_app(tmp_path / "claims.db")) as client:
        response = client.get("/api/claims/CLM-1001")
        assert response.status_code == 200
        claim = response.json()
        original = json.loads((store.DATA / "claims.json").read_text(encoding="utf-8"))[
            0
        ]
        assert claim["incident_location"] == "Rome, Italy"
        for field in (
            "claim_id",
            "story",
            "incident_date",
            "submitted_on",
            "documents",
        ):
            assert claim[field] == original[field]
        assert [i["amount_cents"] for i in claim["items"]] == [24500, 9500, 8000]
        assert claim["policy"]["policy_id"] == "POL-2001"
        assert claim["policy"]["trip"]["trip_cost_cents"] == 310000
        assert claim["plan"]["plan"] == "premium"
        assert claim["plan"]["trip_delay_waiting_hours"] == 6
        assert claim["plan"]["trip_delay_max_cents"] == 80000
        assert claim["add_ons"] == claim["policy"]["add_ons"] == []
        assert claim["customer"]["customer_id"] == "CUS-3001"
        history = claim["customer"]["previous_claims"]
        assert history[0]["claim_id"] == "CLM-0412"
        assert history[0]["amount_paid_cents"] == 14000
        extra = client.get("/api/claims/CLM-1009").json()["add_ons"][0]
        assert extra["electronics_per_item_limit_cents"] == 120000
        assert client.get("/api/claims/unknown").status_code == 404


def test_sources(tmp_path):
    path = tmp_path / "claims.db"
    assert set(store.SEED_FILES) == {
        "claims.json",
        "customers.json",
        "policies.json",
        "plans.json",
        "company.json",
        "handlers.json",
        "policy_wording.md",
    }
    with TestClient(create_app(path)) as client:
        response = client.get("/api/policy-wording")
        assert response.status_code == 200
        assert response.text == (store.DATA / "policy_wording.md").read_text(
            encoding="utf-8"
        )
    assert store.source(path, "company.json")["payout_approval_limit_cents"] == 100000
    assert len(store.source(path, "handlers.json")) == 3
