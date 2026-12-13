"""Public claim records. All monetary fields use integer cents."""

from datetime import date

from pydantic import BaseModel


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
