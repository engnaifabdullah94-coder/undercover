import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Claim, QueueEntry } from "./api";

const claim: Claim = {
  claim_id: "CLM-1001",
  status: "waiting_for_sign_off",
  summary: "Delayed flight home",
  claim_type: "trip_delay",
  submitted_on: "2026-06-24",
  amount_claimed_cents: 125000,
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  story: "The carrier canceled the flight.",
  items: [
    {
      description: "Airport hotel",
      category: "accommodation",
      amount_cents: 25000,
    },
  ],
  documents: [
    {
      name: "Hotel receipt",
      type: "receipt",
      content: "Hotel stay cost $250.",
    },
  ],
  policy: { policy_id: "POL-2001", trip: { destination: "Rome" } },
  plan: { name: "Premium", trip_delay_max_cents: 150000 },
  add_ons: [{ name: "Travel add-on" }],
  customer: {
    name: "Test Customer",
    previous_claims: [{ summary: "Lost baggage" }],
  },
  decision: {
    outcome: "approve",
    payout_cents: 100001,
    reason: "Receipts establish the cost.",
    policy_section: "3. Trip Delay",
  },
  sign_off: null,
  payment: null,
};

const rows: QueueEntry[] = [
  claim,
  {
    ...claim,
    claim_id: "CLM-1002",
    summary: "Stalled claim",
    status: "in_progress",
  },
  { ...claim, claim_id: "CLM-1003", status: "waiting" },
  { ...claim, claim_id: "CLM-1004", status: "decided" },
];

type Route = (
  path: string,
  options?: RequestInit,
) => Response | Promise<Response> | undefined;
const reply = (data: unknown) => Response.json(data);
const failure = () => new Response(null, { status: 409 });
const step = (id: number, text: string) => ({
  id,
  thread_id: "test-run",
  step: text,
});

function mockApi(override: Route = () => undefined) {
  const fetcher = vi.fn((path: string, options?: RequestInit) => {
    const response = override(path, options);
    if (response) return response;
    if (path === "/api/claims") return reply(rows);
    if (path === "/api/instructions")
      return new Response("Review the claim evidence.");
    if (path === "/api/handlers")
      return reply([{ handler_id: "HND-01", name: "Dana Whitfield" }]);
    if (path.endsWith("/activity")) return reply([]);
    if (path === "/api/claims/CLM-1001") return reply(claim);
    return failure();
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

async function openClaim(id = "CLM-1001") {
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(id) }));
}

async function signOff() {
  fireEvent.change(await screen.findByRole("combobox", { name: "Handler" }), {
    target: { value: "HND-01" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign off and pay" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  history.replaceState(null, "", "/");
});

it("shows loading while the queue request is pending", () => {
  mockApi(() => new Promise<Response>(() => undefined));
  render(<App />);
  expect(screen.getByRole("status").textContent).toBe("Loading claims...");
});

it("shows an empty queue", async () => {
  mockApi(() => reply([]));
  render(<App />);
  expect(await screen.findByText("No claims in the queue.")).toBeDefined();
});

it("shows errors from the queue and instructions API", async () => {
  mockApi(() => failure());
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Could not refresh the claims queue.",
  );
  fireEvent.click(screen.getByRole("button", { name: "Agent instructions" }));
  expect(
    await screen.findByText("Could not load agent instructions."),
  ).toBeDefined();
});

it("shows claim statuses, evidence, decision, policy and customer history", async () => {
  mockApi();
  render(<App />);
  await openClaim();
  const queue = within(screen.getByRole("region", { name: "Claims queue" }));
  for (const status of [
    "Waiting",
    "In progress",
    "Waiting for sign-off",
    "Decided",
  ]) {
    expect(queue.getByText(status, { exact: true })).toBeDefined();
  }
  const detail = within(
    await screen.findByRole("article", { name: "Claim details" }),
  );
  expect(detail.getByText("Rome, Italy", { exact: false })).toBeDefined();
  expect(detail.getByText("$1,250.00")).toBeDefined();
  expect(detail.getByText("$1,000.01")).toBeDefined();
  expect(detail.getByText("Receipts establish the cost.")).toBeDefined();
  expect(detail.getByText("Policy section 3. Trip Delay")).toBeDefined();
  expect(detail.getByText("The carrier canceled the flight.")).toBeDefined();
  expect(detail.getByText("Airport hotel")).toBeDefined();
  fireEvent.click(detail.getByText("Hotel receipt"));
  expect(detail.getByText("Hotel stay cost $250.")).toBeDefined();
  for (const [section, content] of [
    ["Policy", "POL-2001"],
    ["Plan and limits", "Premium"],
    ["Add-ons", "Travel add-on"],
    ["Customer and claim history", "Lost baggage"],
  ]) {
    fireEvent.click(detail.getByText(section, { exact: true }));
    expect(detail.getByText(content)).toBeDefined();
  }
});

it("shows the API instructions without editing controls", async () => {
  mockApi();
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Agent instructions" }));
  expect(await screen.findByText("Review the claim evidence.")).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(document.querySelector("[contenteditable]")).toBeNull();
});

it("polls ordered activity, deduplicates steps and preserves stalled status", async () => {
  let polls = 0;
  mockApi((path) => {
    if (path === "/api/claims/CLM-1002")
      return reply({ ...claim, ...rows[1], decision: null });
    if (path.endsWith("1002/activity")) {
      polls++;
      return reply(
        polls === 1
          ? [step(1, "Started claim")]
          : [
              step(2, "Read claim evidence"),
              step(1, "Started claim"),
              step(1, "Started claim"),
            ],
      );
    }
    return undefined;
  });
  render(<App />);
  await openClaim("CLM-1002");
  expect(await screen.findByText("Started claim")).toBeDefined();
  expect(
    await screen.findByText("Read claim evidence", {}, { timeout: 4000 }),
  ).toBeDefined();
  expect(screen.getAllByText("Started claim")).toHaveLength(1);
  const detail = within(screen.getByRole("article", { name: "Claim details" }));
  expect(detail.getByText("In progress")).toBeDefined();
  const activity = within(detail.getByRole("list", { name: "Agent steps" }));
  expect(
    activity
      .getAllByRole("listitem")
      .map((item) => item.firstChild?.textContent),
  ).toEqual(["Started claim", "Read claim evidence"]);
});

it("discards pending activity for the previous selection", async () => {
  const deferred: { resolve?: (response: Response) => void } = {};
  const previous = new Promise<Response>((resolve) => {
    deferred.resolve = resolve;
  });
  let oldSignal: AbortSignal | null | undefined;
  mockApi((path, options) => {
    if (path.endsWith("1001/activity")) {
      oldSignal = options?.signal;
      return previous;
    }
    if (path === "/api/claims/CLM-1002")
      return reply({ ...claim, ...rows[1], decision: null });
    if (path.endsWith("1002/activity"))
      return reply([step(2, "Current claim activity")]);
    return undefined;
  });
  render(<App />);
  await openClaim();
  expect(screen.getByText("Loading claim details...")).toBeDefined();
  await openClaim("CLM-1002");
  expect(await screen.findByText("Current claim activity")).toBeDefined();
  expect(oldSignal?.aborted).toBe(true);
  await act(async () => {
    deferred.resolve?.(reply([step(1, "Old claim activity")]));
    await previous;
  });
  expect(screen.queryByText("Old claim activity")).toBeNull();
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
});

it("sends no payment when sign-off is refused", async () => {
  const fetcher = mockApi((path) =>
    path.endsWith("/sign-off") ? failure() : undefined,
  );
  render(<App />);
  await openClaim();
  await signOff();
  expect(
    await screen.findByText("Sign-off failed. No payment was requested."),
  ).toBeDefined();
  expect(
    fetcher.mock.calls.filter(([path]) => path.endsWith("/pay")),
  ).toHaveLength(0);
});

it("uses persisted sign-off to retry the exact approved payment after reload", async () => {
  const actions: [string, BodyInit | null | undefined][] = [];
  let saved = false;
  let paid = false;
  let attempts = 0;
  const mock = (path: string, options?: RequestInit) => {
    if (path.endsWith("/sign-off")) {
      actions.push(["sign-off", options?.body]);
      saved = true;
      return reply({});
    }
    if (path.endsWith("/pay")) {
      actions.push(["pay", options?.body]);
      if (++attempts === 1) return failure();
      paid = true;
      return reply({});
    }
    if (path === "/api/claims/CLM-1001")
      return reply({
        ...claim,
        status: paid ? "decided" : claim.status,
        sign_off: saved
          ? { handler_id: "HND-01", signed_at: "2026-07-01T10:00:00Z" }
          : null,
        payment: paid
          ? { amount_cents: 100001, paid_at: "2026-07-01T10:01:00Z" }
          : null,
      });
    return undefined;
  };
  mockApi(mock);
  const first = render(<App />);
  await openClaim();
  await signOff();
  expect(
    await screen.findByText(/Payment could not be confirmed/),
  ).toBeDefined();
  first.unmount();
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry payment" }));
  expect(await screen.findByText(/Simulated payment recorded/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Retry payment" })).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  await waitFor(() => {
    expect(actions).toEqual([
      ["sign-off", JSON.stringify({ handler_id: "HND-01" })],
      ["pay", JSON.stringify({ amount_cents: 100001 })],
      ["pay", JSON.stringify({ amount_cents: 100001 })],
    ]);
  });
});

it("keeps sign-off hidden for a decided approval and shows claim detail errors", async () => {
  mockApi((path) => {
    if (path === "/api/claims/CLM-1004") {
      return reply({
        ...claim,
        ...rows[3],
        payment: { amount_cents: 100001, paid_at: "2026-07-01T10:01:00Z" },
      });
    }
    if (path === "/api/claims/CLM-1003") return failure();
    return undefined;
  });
  render(<App />);
  await openClaim("CLM-1004");
  expect(await screen.findByText(/Simulated payment recorded/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry payment" })).toBeNull();
  await openClaim("CLM-1003");
  expect(
    await screen.findByText("Could not load claim details or activity."),
  ).toBeDefined();
});
