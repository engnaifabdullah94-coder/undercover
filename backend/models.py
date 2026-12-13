"""Public claim records. All monetary fields use integer cents."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class QueueEntry(BaseModel):
    claim_id: str
    status: str
    summary: str
    claim_type: str
    submitted_on: date
    amount_claimed_cents: int


class Item(BaseModel):
    description: str
    category: str
    amount_cents: int


class Document(BaseModel):
    name: str
    type: str
    content: str


PositiveCents = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
NonEmpty = Annotated[str, Field(min_length=1)]


class Decision(BaseModel):
    outcome: Literal["approve", "decline", "refer"]
    reason: NonEmpty
    policy_section: NonEmpty
    payout_cents: PositiveCents | None

    @model_validator(mode="after")
    def validate_payout(self):
        if (self.outcome == "approve") != (self.payout_cents is not None):
            raise ValueError("Only an approval requires a positive payout.")
        return self


class SignOffRequest(BaseModel):
    handler_id: NonEmpty


class SignOff(SignOffRequest):
    signed_at: datetime


class PaymentRequest(BaseModel):
    amount_cents: PositiveCents


class Payment(PaymentRequest):
    paid_at: datetime


class Claim(QueueEntry):
    policy_id: str
    customer_id: str
    incident_date: date
    incident_location: str
    story: str
    items: list[Item]
    documents: list[Document]
    policy: dict
    plan: dict
    add_ons: list[dict]
    customer: dict
    decision: Decision | None
    sign_off: SignOff | None
    payment: Payment | None


class Activity(BaseModel):
    thread_id: NonEmpty
    step: NonEmpty
