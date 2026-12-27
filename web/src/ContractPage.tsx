import { useState } from "react";
import type { Call, CheckedBill, Contract, Me } from "./api";
import { Tag } from "./Tag";
import { TermsForm } from "./TermsForm";
import { useAction } from "./useAction";
import { useLoad } from "./useLoad";
import { day, hiddenText, pounds, STATUS } from "./words";

const STEPS = { to_send: "Check what is sent", to_confirm: "Confirm the terms", confirmed: "Check the bills" };

/** The text after the redaction. Codes are grey; words that could still be personal are yellow. */
export function Paper({ pages, marks }: { pages: string[]; marks: string[][] }) {
  return pages.map((page, n) => {
    const look = [...new Set(marks[n] ?? [])].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const parts = page.split(new RegExp(`(\\[[A-Z_]+_\\d+\\]${look.length ? `|(?<!\\w)(?:${look.join("|")})(?!\\w)` : ""})`));
    return (
      <div key={n}>
        <h2>Page {n + 1}</h2>
        <pre>{parts.map((part, i) => (i % 2 ? <mark key={i} className={part.startsWith("[") ? "code" : "look"}>{part}</mark> : part))}</pre>
      </div>
    );
  });
}

export function ContractPage({ call, me, id, onSpent }: { call: Call; me: Me; id: number; onSpent: () => void }) {
  const { data: contract, problem, reload } = useLoad<Contract>(call, `/contracts/${id}`);
  const action = useAction();
  if (!contract) return problem ? <p role="alert">{problem}</p> : <p>Loading…</p>;
  const remove = () => action.run("Deleting", () => call(`/contracts/${id}`, undefined, "DELETE").then(() => { window.location.hash = "#/contracts"; }));
  const send = () => action.run("Reading the terms", () => call(`/contracts/${id}/read`, {}).then(reload).finally(onSpent));
  return (
    <>
      <div className="title">
        <h1>{contract.terms ? `Contract ${contract.terms.contract_number}` : contract.file_name}</h1>
        <Tag of={STATUS[contract.status]} />
      </div>
      <ol className="steps">
        {Object.entries(STEPS).map(([status, title]) => <li key={status} aria-current={status === contract.status ? "step" : undefined}>{title}</li>)}
      </ol>
      {action.problem && <p role="alert">{action.problem}</p>}
      <div className="columns">
        <section className="paper" tabIndex={0} aria-label="Text of the contract without personal data">
          <Paper pages={contract.pages} marks={contract.marks} />
        </section>
        <div>
          {contract.status === "to_send" && (
            <section className="decision">
              <h2>Is any personal data still visible?</h2>
              <p>Hidden on this computer: {hiddenText(contract.hidden) || "nothing"}.{contract.scanned > 0 && ` ${contract.scanned} scanned pages were read with OCR.`}</p>
              <p>No program finds everything. Read the text on the left before it is sent; look twice at the yellow words.</p>
              <HideWords call={call} id={id} onDone={reload} />
              <p className="hint">{me.sends_data ? `The text goes to ${me.model}.` : "Demo without AI: fixed rules read the sample contracts, and nothing is sent."}</p>
              <div className="buttons">
                <button disabled={!!action.busy} onClick={send}>{action.busy || "Nothing personal is left, read the terms"}</button>
                <button className="second" disabled={!!action.busy} onClick={remove}>Delete</button>
              </div>
            </section>
          )}
          {contract.status === "to_confirm" && contract.answer && (
            <section className="decision">
              <h2>Compare each value with the contract</h2>
              <TermsForm answer={contract.answer} problems={contract.problems ?? {}} onConfirm={(terms) => call(`/contracts/${id}/confirm`, terms).then(reload)} />
              <div className="buttons"><button className="second" disabled={!!action.busy} onClick={remove}>Delete the contract</button></div>
            </section>
          )}
          {contract.terms && <Confirmed call={call} contract={contract} />}
        </div>
      </div>
    </>
  );
}

function HideWords({ call, id, onDone }: { call: Call; id: number; onDone: () => Promise<void> }) {
  const [text, setText] = useState("");
  const action = useAction();
  return (
    <form className="inline" onSubmit={(e) => {
      e.preventDefault();
      void action.run("Hiding", () => call(`/contracts/${id}/hide`, { words: text.trim() }).then(onDone).then(() => setText("")));
    }}>
      <label>Hide more words<input value={text} onChange={(e) => setText(e.target.value)} placeholder="Copy them from the text" /></label>
      <button className="second" disabled={text.trim().length < 2 || !!action.busy}>Hide</button>
      {action.problem && <p role="alert">{action.problem}</p>}
    </form>
  );
}

function Confirmed({ call, contract }: { call: Call; contract: Contract }) {
  const terms = contract.terms!;
  const { data: bills } = useLoad<CheckedBill[]>(call, "/bills");
  const action = useAction();
  const mine = bills?.filter((b) => b.contract_id === contract.id) ?? [];
  const open = mine.filter((b) => !b.claim_id).flatMap((b) => b.findings).filter((f) => f.treatment === "claim");
  const total = open.reduce((sum, f) => sum + Number(f.amount), 0);
  return (
    <>
      <section className="decision">
        <h2>Bills under this contract</h2>
        <p><a href={`#/bills/${contract.id}`}>{mine.length} bills checked</a>{total > 0 ? `, ${pounds(total)} can be claimed back.` : ". Nothing to claim now."}</p>
        {total > 0 && <button disabled={!!action.busy} onClick={() => action.run("Preparing", () => call(`/contracts/${contract.id}/claim`, {}).then(() => { window.location.hash = "#/claims"; }))}>Prepare a claim</button>}
        {action.problem && <p role="alert">{action.problem}</p>}
      </section>
      <section>
        <h2>Confirmed terms</h2>
        <p>{terms.supplier}, {terms.fuel}, {day(terms.start_date)} to {day(terms.end_date)}. {terms.micro_business ? "Micro business." : "Not a micro business."} Confirmed by {contract.confirmed_by}.</p>
        {contract.renewal && <p><strong>Give notice by {day(contract.renewal.notice_by)}</strong>, {terms.notice_days} days before the end.</p>}
        <div className="scroll">
          <table>
            <thead><tr><th>Meter</th><th className="number">Pence per kWh</th><th className="number">Pence per day</th></tr></thead>
            <tbody>{terms.meters.map((m) => <tr key={m.meter_number}><td>{m.meter_number}</td><td className="number">{m.unit_rate}</td><td className="number">{m.standing_charge}</td></tr>)}</tbody>
          </table>
        </div>
      </section>
    </>
  );
}
