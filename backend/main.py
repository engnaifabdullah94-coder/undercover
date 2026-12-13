"""The UnderCover backend."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from backend import store
from backend.models import Claim, QueueEntry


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
        record = store.claim_detail(path, claim_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        return record

    @app.get(
        "/api/policy-wording",
        operation_id="get_policy_wording",
        response_class=PlainTextResponse,
    )
    def get_policy_wording() -> str:
        """Read the policy wording."""
        return store.source(path, "policy_wording.md")

    return app


app = create_app(Path(os.getenv("UNDERCOVER_DB", "undercover.db")))
