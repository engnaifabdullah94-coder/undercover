import { useCallback, useState } from "react";
import { claimPath, json, money, post, statusLabel } from "./api";
import type { Claim, Handler, RecordData, Step, Value } from "./api";
import { useResource } from "./useResource";

const loadHandlers = (signal: AbortSignal) =>
  json<Handler[]>("/api/handlers", signal);

function label(key: string) {
  const words = key.replace(/_cents$/, "").replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function Field({ value, name }: Readonly<{ value: Value; name: string }>) {
  if (value === null) return <>None</>;
  if (typeof value === "boolean") return <>{value ? "Yes" : "No"}</>;
  if (typeof value === "number" && name.endsWith("_cents"))
    return <>{money(value)}</>;
  if (typeof value !== "object") return <>{value}</>;
  if (!Array.isArray(value)) return <Fields record={value} />;
  if (!value.length) return <>None</>;
  return (
    <ul>
      {value.map((item, index) => (
        <li key={index}>
          <Field value={item} name={name} />
        </li>
      ))}
    </ul>
  );
}

function Fields({ record }: Readonly<{ record: RecordData }>) {
  return (
    <dl className="fields">
      {Object.entries(record).map(([key, value]) => (
        <div key={key}>
          <dt>{label(key)}</dt>
          <dd>
            <Field value={value} name={key} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Evidence({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <>
      <section className="panel">
        <h3>Claim evidence</h3>
        <p className="story">{claim.story}</p>
        <h4>Claimed items</h4>
        <ul className="items">
          {claim.items.map((item, index) => (
            <li key={index}>
              <span>
                {item.description}
                <small>{label(item.category)}</small>
              </span>
              <span className="mono">{money(item.amount_cents)}</span>
            </li>
          ))}
        </ul>
        <h4>Supporting documents</h4>
        {!claim.documents.length && <p>No supporting documents.</p>}
        {claim.documents.map((document, index) => (
          <details key={index}>
            <summary>{document.name}</summary>
            <p className="muted">{label(document.type)}</p>
            <p className="story">{document.content}</p>
          </details>
        ))}
      </section>
      <section className="panel">
        <h3>Policy and customer</h3>
        <details>
          <summary>Policy</summary>
          <Fields record={claim.policy} />
        </details>
        <details>
          <summary>Plan and limits</summary>
          <Fields record={claim.plan} />
        </details>
        <details>
          <summary>Add-ons</summary>
          {claim.add_ons.length ? (
            claim.add_ons.map((extra, index) => (
              <Fields record={extra} key={index} />
            ))
          ) : (
            <p>None</p>
          )}
        </details>
        <details>
          <summary>Customer and claim history</summary>
          <Fields record={claim.customer} />
        </details>
      </section>
    </>
  );
}

function HandlerSelect({
  busy,
  submit,
}: Readonly<{
  busy: boolean;
  submit: (handler: string) => void;
}>) {
  const { data, error } = useResource(loadHandlers);
  const [handler, setHandler] = useState("");
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (handler) submit(handler);
      }}
    >
      {error && <p role="alert">Could not load handlers.</p>}
      {!data && !error && <p role="status">Loading handlers...</p>}
      {data?.length === 0 && <p>No authorized handlers are available.</p>}
      {!!data?.length && (
        <>
          <label htmlFor="handler">Handler</label>
          <select
            id="handler"
            value={handler}
            onChange={(event) => {
              setHandler(event.target.value);
            }}
            disabled={busy}
          >
            <option value="">Select a handler</option>
            {data.map((person) => (
              <option key={person.handler_id} value={person.handler_id}>
                {person.name}
              </option>
            ))}
          </select>
          <button className="primary" disabled={!handler || busy}>
            Sign off and pay
          </button>
        </>
      )}
    </form>
  );
}

function Decision({
  claim,
  busy,
  submit,
}: Readonly<{
  claim: Claim;
  busy: boolean;
  submit: (amount: number, handler?: string) => void;
}>) {
  const { decision, sign_off: signed, payment } = claim;
  if (!decision) return <p>No decision recorded.</p>;
  const amount = decision.payout_cents;
  const pending =
    claim.status === "waiting_for_sign_off" &&
    decision.outcome === "approve" &&
    amount !== null &&
    !payment;
  return (
    <>
      <p className="outcome">
        {label(decision.outcome)}
        {amount !== null && <span className="mono">{money(amount)}</span>}
      </p>
      <p>{decision.reason}</p>
      <p className="muted">Policy section {decision.policy_section}</p>
      {signed && (
        <p>
          Sign-off recorded by <span className="mono">{signed.handler_id}</span>{" "}
          on {new Date(signed.signed_at).toLocaleString("en-US")}.
        </p>
      )}
      {payment && (
        <p>
          Simulated payment recorded for{" "}
          <span className="mono">{money(payment.amount_cents)}</span>.
        </p>
      )}
      {pending &&
        (signed ? (
          <button
            className="primary"
            disabled={busy}
            onClick={() => {
              submit(amount);
            }}
          >
            Retry payment
          </button>
        ) : (
          <HandlerSelect
            busy={busy}
            submit={(handler) => {
              submit(amount, handler);
            }}
          />
        ))}
    </>
  );
}

export function ClaimDetail({ id }: Readonly<{ id: string }>) {
  const path = claimPath(id);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [claim, steps] = await Promise.all([
        json<Claim>(path, signal),
        json<Step[]>(path + "/activity", signal),
      ]);
      const ordered = Array.from(
        new Map(steps.map((step) => [step.id, step])).values(),
      ).sort((first, second) => first.id - second.id);
      return { claim, steps: ordered };
    },
    [path],
  );
  const { data, error } = useResource(load, 2000, busy);

  async function submit(amount: number, handler?: string) {
    setBusy(true);
    setActionError("");
    let signing = handler !== undefined;
    try {
      if (handler !== undefined)
        await post(path + "/sign-off", { handler_id: handler });
      signing = false;
      await post(path + "/pay", { amount_cents: amount });
    } catch {
      setActionError(
        signing
          ? "Sign-off failed. No payment was requested."
          : "Payment could not be confirmed. Check the recorded status before retrying.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (!data)
    return (
      <section className="panel">
        <h2>Claim details</h2>
        {error ? (
          <p role="alert">Could not load claim details or activity.</p>
        ) : (
          <p role="status">Loading claim details...</p>
        )}
      </section>
    );

  const { claim, steps } = data;
  return (
    <article className="detail" aria-label="Claim details">
      <div className="panel claim-heading">
        <div className="row-top">
          <span className="mono">{claim.claim_id}</span>
          <span className={"badge " + claim.status}>
            {statusLabel[claim.status]}
          </span>
        </div>
        <h2>{claim.summary}</h2>
        <p>
          {claim.incident_location} <span aria-hidden="true"> / </span>{" "}
          {label(claim.claim_type)}
        </p>
        <dl className="facts">
          <div>
            <dt>Incident date</dt>
            <dd>{claim.incident_date}</dd>
          </div>
          <div>
            <dt>Submitted</dt>
            <dd>{claim.submitted_on}</dd>
          </div>
          <div>
            <dt>Amount claimed</dt>
            <dd>{money(claim.amount_claimed_cents)}</dd>
          </div>
        </dl>
      </div>
      {error && (
        <p role="alert">Could not refresh claim details or activity.</p>
      )}
      <div className="detail-columns">
        <div className="detail-stack">
          <Evidence claim={claim} />
        </div>
        <div className="detail-stack">
          <section className="panel">
            <h3>Decision</h3>
            <Decision
              claim={claim}
              busy={busy}
              submit={(amount, handler) => void submit(amount, handler)}
            />
            {busy && <p role="status">Saving...</p>}
            {actionError && <p role="alert">{actionError}</p>}
          </section>
          <section className="panel">
            <h3>Agent activity</h3>
            {steps.length ? (
              <ol className="activity" aria-label="Agent steps">
                {steps.map((step) => (
                  <li key={step.id}>
                    <span>{step.step}</span>
                    <small className="mono">Run {step.thread_id}</small>
                  </li>
                ))}
              </ol>
            ) : (
              <p>No activity recorded.</p>
            )}
          </section>
        </div>
      </div>
    </article>
  );
}
