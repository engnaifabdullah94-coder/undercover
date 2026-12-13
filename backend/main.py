"""The UnderCover backend."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from backend import store
from backend.instructions import INSTRUCTIONS
from backend.models import (
    Activity,
    Claim,
    Decision,
    Payment,
    PaymentRequest,
    QueueEntry,
    SignOff,
    SignOffRequest,
)


def create_app(path: Path) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.seed(path)
        yield

    app = FastAPI(title="UnderCover", lifespan=lifespan)

    @app.get("/api/health", operation_id="health")
    def health() -> dict[str, str]:
        """Check that the backend is running."""
        return {"status": "ok"}

    @app.get("/api/claims", operation_id="list_claims", response_model=list[QueueEntry])
    def list_claims() -> list[dict]:
        """List claims in queue order."""
        return store.queue(path)

    @app.get("/api/claims/{claim_id}", operation_id="get_claim", response_model=Claim)
    def get_claim(claim_id: str) -> dict:
        """Read the claim, policy, coverage and customer history."""
        return store.claim_detail(path, claim_id)

    register_workflow(app, path)

    @app.get(
        "/api/policy-wording",
        operation_id="get_policy_wording",
        response_class=PlainTextResponse,
    )
    def get_policy_wording() -> str:
        """Read the policy wording."""
        return store.source(path, "policy_wording.md")

    return app


def register_workflow(app: FastAPI, path: Path) -> None:
    @app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
    def start_claim(claim_id: str) -> dict[str, str]:
        """Start work on a waiting claim."""
        return store.start_claim(path, claim_id)

    @app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
    def record_decision(claim_id: str, decision: Decision) -> Decision:
        """Record the outcome and reasons for a claim."""
        return store.record_decision(path, claim_id, decision)

    @app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
    def sign_off_claim(claim_id: str, request: SignOffRequest) -> SignOff:
        """Record a handler's approval of an over-limit payout."""
        return store.sign_off_claim(path, claim_id, request.handler_id)

    @app.post("/api/claims/{claim_id}/pay", operation_id="pay_claim")
    def pay_claim(claim_id: str, request: PaymentRequest) -> Payment:
        """Record one simulated payment for the approved payout."""
        return store.pay_claim(path, claim_id, request.amount_cents)

    @app.get("/api/handlers", operation_id="list_handlers")
    def list_handlers() -> list[dict[str, str]]:
        """List handlers authorized to sign off over-limit payouts."""
        return [
            {"handler_id": person["handler_id"], "name": person["name"]}
            for person in store.source(path, "handlers.json")
            if store.can_sign_off(person)
        ]

    @app.get(
        "/api/instructions",
        operation_id="get_instructions",
        response_class=PlainTextResponse,
    )
    def instructions() -> str:
        """Read the claim agent instructions."""
        return INSTRUCTIONS

    @app.get("/api/claims/{claim_id}/activity", operation_id="list_activity")
    def list_activity(claim_id: str) -> list[dict]:
        """List recorded steps for a claim in order."""
        return store.list_activity(path, claim_id)

    @app.get(
        "/api/claims/{claim_id}/activity/{thread_id}",
        operation_id="list_thread_activity",
    )
    def list_thread_activity(claim_id: str, thread_id: str) -> list[dict]:
        """List recorded steps for a single claim thread in order."""
        return store.list_activity(path, claim_id, thread_id)

    @app.post("/api/claims/{claim_id}/activity", operation_id="append_activity")
    def append_activity(claim_id: str, event: Activity) -> dict:
        """Record a visible step for a claim and thread."""
        return store.append_activity(path, claim_id, event)


app = create_app(Path(os.getenv("UNDERCOVER_DB", "undercover.db")))
