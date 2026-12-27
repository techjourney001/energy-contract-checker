import { useState } from "react";
import type { Call, Claim, Me } from "./api";
import { Tag } from "./Tag";
import { useAction } from "./useAction";
import { useLoad } from "./useLoad";
import { pounds, time, type Tone } from "./words";

const LABELS: Record<Claim["status"], [string, Tone]> = { waiting: ["Waiting for approval", "wait"], approved: ["Approved", "done"], rejected: ["Rejected", "quiet"] };

export function ClaimsPage({ call, me }: { call: Call; me: Me }) {
  const { data, problem, reload } = useLoad<Claim[]>(call, "/claims");
  return (
    <>
      <h1>Claims</h1>
      <p className="hint">One person prepares a claim, another one approves it. Approved emails wait in the outbox for a mail connector; this demo sends nothing.</p>
      {problem && <p role="alert">{problem}</p>}
      {data?.length === 0 && <p className="empty">No claim yet. Prepare one on the page of a confirmed contract.</p>}
      {data?.map((c) => <ClaimCard key={c.id} claim={c} call={call} me={me} onDone={reload} />)}
    </>
  );
}

function ClaimCard({ claim, call, me, onDone }: { claim: Claim; call: Call; me: Me; onDone: () => Promise<void> }) {
  const [note, setNote] = useState("");
  const action = useAction();
  const decide = (decision: string) => action.run("Saving", () => call(`/claims/${claim.id}/${decision}`, { note: note || null }).then(onDone));
  const reason = me.role !== "approver" ? "Only an approver can decide." : claim.requested_by === me.name ? "You prepared this claim, so another approver must decide." : "";
  return (
    <article className="claim" aria-label={`Claim ${claim.id}`}>
      <div className="title">
        <h2>Claim {claim.id}: {pounds(claim.total_pence / 100)} from {claim.supplier}</h2>
        <Tag of={LABELS[claim.status]} />
      </div>
      <p>{claim.items.length} {claim.items.length === 1 ? "bill" : "bills"} under <a href={`#/contract/${claim.contract_id}`}>contract {claim.contract_id}</a>. Prepared by {claim.requested_by}, {time(claim.at)}.</p>
      <details open={claim.status === "waiting"}>
        <summary>Email to {claim.email.to}</summary>
        <blockquote className="email"><strong>{claim.email.subject}</strong>{"\n\n"}{claim.email.body}</blockquote>
      </details>
      {claim.status !== "waiting" ? (
        <p>{LABELS[claim.status][0]} by {claim.decided_by}, {claim.decided_at && time(claim.decided_at)}.{claim.note && ` Note: ${claim.note}`}</p>
      ) : reason ? (
        <p className="hint">{reason}</p>
      ) : (
        <>
          <label>Note (optional)<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <div className="buttons">
            <button disabled={!!action.busy} onClick={() => decide("approve")}>Approve</button>
            <button className="second" disabled={!!action.busy} onClick={() => decide("reject")}>Reject</button>
          </div>
        </>
      )}
      {action.problem && <p role="alert">{action.problem}</p>}
    </article>
  );
}
