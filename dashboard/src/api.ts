export type Status =
  "waiting" | "in_progress" | "waiting_for_sign_off" | "decided";

export interface QueueEntry {
  claim_id: string;
  status: Status;
  summary: string;
  claim_type: string;
  submitted_on: string;
  amount_claimed_cents: number;
}

export type Value = string | number | boolean | null | Value[] | RecordData;
export interface RecordData {
  [key: string]: Value;
}

export interface Claim extends QueueEntry {
  incident_location: string;
  incident_date: string;
  story: string;
  items: { description: string; category: string; amount_cents: number }[];
  documents: { name: string; type: string; content: string }[];
  policy: RecordData;
  plan: RecordData;
  add_ons: RecordData[];
  customer: RecordData;
  decision: {
    outcome: "approve" | "decline" | "refer";
    reason: string;
    policy_section: string;
    payout_cents: number | null;
  } | null;
  sign_off: { handler_id: string; signed_at: string } | null;
  payment: { amount_cents: number; paid_at: string } | null;
}

export interface Step {
  id: number;
  thread_id: string;
  step: string;
}

export interface Handler {
  handler_id: string;
  name: string;
}

export const statusLabel: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_sign_off: "Waiting for sign-off",
  decided: "Decided",
};

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
export function money(cents: number) {
  return dollars.format(cents / 100);
}

export async function request(path: string, options: RequestInit = {}) {
  const response = await fetch(path, options);
  if (!response.ok)
    throw new Error("Request failed (" + String(response.status) + ")");
  return response;
}

export async function json<T>(path: string, signal: AbortSignal): Promise<T> {
  return (await (await request(path, { signal })).json()) as T;
}

export async function post(
  path: string,
  body: Record<string, string | number>,
) {
  await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function claimPath(id: string) {
  return "/api/claims/" + encodeURIComponent(id);
}
