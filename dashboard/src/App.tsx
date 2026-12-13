import { useState } from "react";
import { json, money, request, statusLabel } from "./api";
import type { QueueEntry } from "./api";
import { ClaimDetail } from "./ClaimDetail";
import { useResource } from "./useResource";
import "./styles.css";

const loadQueue = (signal: AbortSignal) =>
  json<QueueEntry[]>("/api/claims", signal);
const loadInstructions = async (signal: AbortSignal) =>
  (await request("/api/instructions", { signal })).text();

function Instructions() {
  const { data, error } = useResource(loadInstructions);
  return (
    <section className="panel instructions">
      <h1>Agent instructions</h1>
      {error && <p role="alert">Could not load agent instructions.</p>}
      {data === undefined && !error && (
        <p role="status">Loading instructions...</p>
      )}
      {data !== undefined && <pre>{data}</pre>}
    </section>
  );
}

export function App() {
  const [selected, setSelected] = useState(() =>
    new URLSearchParams(location.search).get("claim"),
  );
  const [instructions, setInstructions] = useState(false);
  const queue = useResource(loadQueue, 2000);

  function select(id: string) {
    const url = new URL(location.href);
    url.searchParams.set("claim", id);
    history.replaceState(null, "", url);
    setSelected(id);
  }

  return (
    <>
      <header className="masthead">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            U
          </span>
          <span>
            UnderCover <small>Travel Insurance</small>
          </span>
        </div>
        <nav aria-label="Workspace">
          <button
            aria-pressed={!instructions}
            onClick={() => {
              setInstructions(false);
            }}
          >
            Claims
          </button>
          <button
            aria-pressed={instructions}
            onClick={() => {
              setInstructions(true);
            }}
          >
            Agent instructions
          </button>
        </nav>
      </header>
      <main>
        {instructions ? (
          <Instructions />
        ) : (
          <>
            <div className="page-heading">
              <h1>Claims workspace</h1>
            </div>
            <div className="workspace">
              <section className="panel queue" aria-labelledby="queue-heading">
                <div className="queue-heading">
                  <h2 id="queue-heading">Claims queue</h2>
                  {queue.data && <span>{queue.data.length}</span>}
                </div>
                {queue.error && (
                  <p role="alert">Could not refresh the claims queue.</p>
                )}
                {!queue.data && !queue.error && (
                  <p role="status">Loading claims...</p>
                )}
                {queue.data?.length === 0 && <p>No claims in the queue.</p>}
                <ul>
                  {queue.data?.map((claim) => (
                    <li key={claim.claim_id}>
                      <button
                        className="claim-row"
                        aria-pressed={selected === claim.claim_id}
                        onClick={() => {
                          select(claim.claim_id);
                        }}
                      >
                        <span className="row-top">
                          <span className="mono">{claim.claim_id}</span>
                          <span className={"badge " + claim.status}>
                            {statusLabel[claim.status]}
                          </span>
                        </span>
                        <strong>{claim.summary}</strong>
                        <span className="row-bottom">
                          <time dateTime={claim.submitted_on}>
                            {claim.submitted_on}
                          </time>
                          <span className="mono">
                            {money(claim.amount_claimed_cents)}
                          </span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
              {selected ? (
                <ClaimDetail key={selected} id={selected} />
              ) : (
                <section className="panel empty">
                  <h2>Claim details</h2>
                  <p>Select a claim to review its evidence and activity.</p>
                </section>
              )}
            </div>
          </>
        )}
      </main>
    </>
  );
}
