"""The UnderCover Agent."""

import json
import os
from typing import Literal

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

BACKEND_URL = "http://localhost:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=10)


def waiting_claims() -> list[str]:
    """Return waiting claim IDs in queue order."""
    with backend() as client:
        rows = client.get("/api/claims").raise_for_status().json()
    return [row["claim_id"] for row in rows if row["status"] == "waiting"]


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
    )


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim and return the agent's final reply."""
    llm = llm if llm is not None else model()
    path = f"/api/claims/{claim_id}"
    with backend() as client:
        client.post(f"{path}/start").raise_for_status()

        def progress(step: str) -> None:
            client.post(
                f"{path}/activity", json={"thread_id": thread_id, "step": step}
            ).raise_for_status()

        progress("Started claim")
        instructions = client.get("/api/instructions").raise_for_status().text
        claim = client.get(path).raise_for_status().json()
        progress("Read claim, evidence, policy, plan and customer history")
        wording = client.get("/api/policy-wording").raise_for_status().text
        progress("Read policy wording")

        @tool
        def record_decision(
            outcome: Literal["approve", "decline", "refer"],
            reason: str,
            policy_section: str,
            payout_cents: int | None,
        ) -> str:
            """Save the claim decision, explanation, policy section and payout."""
            response = client.post(
                f"{path}/decision",
                json={
                    "outcome": outcome,
                    "reason": reason,
                    "policy_section": policy_section,
                    "payout_cents": payout_cents,
                },
            )
            if response.status_code in (409, 422):
                return response.text
            response.raise_for_status()
            progress(f"Recorded decision: {outcome}")
            return f"Recorded {outcome}"

        agent = create_agent(llm, tools=[record_decision], system_prompt=instructions)
        result = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"claim": claim, "policy_wording": wording},
                            ensure_ascii=False,
                        ),
                    }
                ]
            },
            config={"configurable": {"thread_id": thread_id}},
        )
        finish_claim(client, path, progress)
        return result["messages"][-1].text


def finish_claim(client, path, progress) -> None:
    claim = client.get(path).raise_for_status().json()
    decision = claim["decision"]
    if decision is None:
        progress("Run ended without recording a decision")
        raise RuntimeError("The agent did not record a decision.")
    if claim["status"] == "waiting_for_sign_off":
        progress("Waiting for handler sign-off")
    elif decision["outcome"] == "approve":
        client.post(
            f"{path}/pay", json={"amount_cents": decision["payout_cents"]}
        ).raise_for_status()
        progress("Recorded simulated payment")
    progress("Finished claim")
