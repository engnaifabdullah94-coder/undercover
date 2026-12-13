import json
import runpy
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import pytest
from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.tools import BaseTool

from agent import main
from backend.main import create_app

CLAIM = "/api/claims/CLM-1001"
REASON = (
    "The evidence was reviewed against the policy. The recorded outcome follows it."
)


class StubModel(GenericFakeChatModel):
    """Use scripted chat replies with the claim decision tool."""

    def bind_tools(self, tools, **kwargs):
        assert all(isinstance(tool, BaseTool) for tool in tools)
        assert [tool.name for tool in tools] == ["record_decision"]
        return self


@pytest.fixture
def api(monkeypatch, tmp_path):
    path = tmp_path / "claims.db"
    app = create_app(path)
    requests = []

    class RecordingClient(TestClient):
        def request(self, method, url, **kwargs):
            requests.append((method, str(url)))
            return super().request(method, url, **kwargs)

    monkeypatch.setattr(main, "backend", lambda: RecordingClient(app))
    with TestClient(app) as client:
        yield client, requests, path


def decision_call(outcome, cents):
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "record_decision",
                "args": {
                    "outcome": outcome,
                    "payout_cents": cents,
                    "reason": REASON,
                    "policy_section": "3. Trip Delay",
                },
                "id": "decision",
            }
        ],
    )


@pytest.mark.parametrize(
    ("outcome", "cents", "status", "paid"),
    [
        ("approve", 42000, "decided", True),
        ("approve", 100001, "waiting_for_sign_off", False),
        ("decline", None, "decided", False),
        ("refer", None, "decided", False),
    ],
)
def test_claim_run(api, outcome, cents, status, paid):
    client, requests, _ = api
    llm = StubModel(
        messages=iter([decision_call(outcome, cents), AIMessage(content="Done.")])
    )
    prompts = []

    class CapturePrompt(BaseCallbackHandler):
        def on_chat_model_start(self, serialized, messages, **kwargs):
            prompts.extend(messages)

    llm.callbacks = [CapturePrompt()]
    assert main.run("CLM-1001", "thread-a", llm) == "Done."
    before_decision = requests[: requests.index(("POST", f"{CLAIM}/decision"))]
    assert [entry for entry in before_decision if entry[0] == "GET"] == [
        ("GET", "/api/instructions"),
        ("GET", CLAIM),
        ("GET", "/api/policy-wording"),
    ]
    system, user = prompts[0]
    assert isinstance(system, SystemMessage)
    assert system.content == client.get("/api/instructions").text
    context = json.loads(user.text)
    assert context["policy_wording"] == client.get("/api/policy-wording").text
    evidence = context["claim"]
    assert evidence["story"]
    assert evidence["documents"]
    assert evidence["policy"]["policy_id"] == "POL-2001"
    assert evidence["customer"]["previous_claims"]
    assert evidence["plan"]["plan"] == "premium"
    if paid:
        assert "## 3. Trip Delay" in context["policy_wording"]
        assert "It does not apply to the other benefits." in context["policy_wording"]
        plan = evidence["plan"]
        assert plan["trip_delay_waiting_hours"] == 6
        assert plan["trip_delay_max_cents"] == 80000
        assert plan["deductible_cents"] == 5000
        assert (
            min(sum(item["amount_cents"] for item in evidence["items"]), 80000) == cents
        )
    detail = client.get(CLAIM).json()
    assert detail["status"] == status
    assert detail["decision"] == {
        "outcome": outcome,
        "payout_cents": cents,
        "reason": REASON,
        "policy_section": "3. Trip Delay",
    }
    assert len(detail["decision"]["reason"].split(". ")) == 2
    assert (detail["payment"] is not None) == paid
    if status == "waiting_for_sign_off":
        assert ("POST", f"{CLAIM}/pay") not in requests
        assert (
            client.post(f"{CLAIM}/pay", json={"amount_cents": cents}).status_code == 409
        )
        assert client.get(CLAIM).json()["payment"] is None


def test_progress_during_run(api):
    client, _, _ = api
    paused, resume = Event(), Event()

    def replies():
        yield decision_call("approve", 42000)
        paused.set()
        assert resume.wait(timeout=10)
        yield AIMessage(content="Done.")

    activity = f"{CLAIM}/activity"
    other = "/api/claims/CLM-1002/activity"
    assert client.post(
        activity, json={"thread_id": "previous", "step": "Previous run"}
    ).is_success
    assert client.post(
        other, json={"thread_id": "live", "step": "Other claim"}
    ).is_success
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            main.run, "CLM-1001", "live", StubModel(messages=replies())
        )
        try:
            assert paused.wait(timeout=10)
            rows = client.get(f"{activity}/live").json()
            assert all(row["thread_id"] == "live" for row in rows)
            assert client.get(f"{other}/previous").json() == []
            assert client.get("/api/claims/missing/activity").status_code == 404
            assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)
            assert [row["step"] for row in rows if row["thread_id"] == "live"] == [
                "Started claim",
                "Read claim, evidence, policy, plan and customer history",
                "Read policy wording",
                "Recorded decision: approve",
            ]
            assert [
                row["step"] for row in client.get(f"{activity}/previous").json()
            ] == ["Previous run"]
            assert [row["step"] for row in client.get(other).json()] == ["Other claim"]
            assert client.get(CLAIM).json()["payment"] is None
        finally:
            resume.set()
        assert future.result(timeout=10) == "Done."
    assert client.get(activity).json()[-1]["step"] == "Finished claim"
    assert client.get(CLAIM).json()["payment"]["amount_cents"] == 42000


def test_cli(api, monkeypatch, capsys):
    client, _, path = api
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE claims SET status = 'decided' WHERE position > 4")
        db.execute("UPDATE claims SET status = 'in_progress' WHERE position = 1")
        db.execute(
            "UPDATE claims SET status = 'waiting_for_sign_off' WHERE position = 3"
        )
    monkeypatch.setattr(
        main,
        "model",
        lambda: StubModel(
            messages=iter([decision_call("refer", None), AIMessage(content="Done.")])
        ),
    )
    monkeypatch.setattr(sys, "argv", ["agent", "CLM-1001"])
    runpy.run_module("agent", run_name="__main__")
    assert capsys.readouterr().out.splitlines() == ["CLM-1001: Done."]
    assert client.get("/api/claims/CLM-1003").json()["status"] == "waiting"
    monkeypatch.setattr(sys, "argv", ["agent"])
    runpy.run_module("agent", run_name="__main__")
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1003: Done.",
        "CLM-1005: Done.",
    ]
    runpy.run_module("agent", run_name="__main__")
    assert capsys.readouterr().out == ""


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "openai/gpt-6-luna"
    assert default.reasoning_effort == "low"
    assert default.openai_api_base == "https://openrouter.ai/api/v1"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    override = main.model()
    assert override.model_name == "openrouter/free"
    assert override.reasoning_effort is None
