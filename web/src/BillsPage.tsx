import { useState } from "react";
import type { Call, CheckedBill, Finding } from "./api";
import { Tag } from "./Tag";
import { useAction } from "./useAction";
import { useLoad } from "./useLoad";
import { day, findingName, pounds, TREATMENT } from "./words";

const sum = (bills: CheckedBill[], treatment: Finding["treatment"]) =>
  bills.flatMap((b) => b.findings).filter((f) => f.treatment === treatment).reduce((total, f) => total + Number(f.amount), 0);

export function BillsPage({ call, contract }: { call: Call; contract: number | null }) {
  const { data, problem, reload } = useLoad<CheckedBill[]>(call, "/bills");
  const [filter, setFilter] = useState("findings");
  const [done, setDone] = useState("");
  const action = useAction();
  const add = (path: string, body: object) => action.run("Importing", () => call<{ added: number; skipped: number }>(path, body).then((r) => {
    setDone(`${r.added} bills added${r.skipped ? `, ${r.skipped} were already here` : ""}.`);
    return reload();
  }));
  const upload = (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return add("/bills", form);
  };
  const mine = (data ?? []).filter((b) => !contract || b.contract_id === contract);
  const covered = mine.filter((b) => b.contract_id !== null);
  const shown = mine.filter((b) => filter === "all" || (filter === "no_contract" ? b.contract_id === null : b.findings.some((f) => f.code !== "no_contract" && (filter === "findings" || f.treatment === filter))));
  return (
    <>
      <h1>{contract ? `Bills under contract ${contract}` : "Bills"}</h1>
      <p className="hint">Each bill is calculated again from its readings, the confirmed contract and the tax rules. No AI is used here.</p>
      {contract && <p><a href="#/bills">Show all bills</a></p>}
      <div className="upload">
        <label>Import bills (CSV)<input type="file" accept=".csv,text/csv" disabled={!!action.busy} onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
        {data?.length === 0 && <button className="second" disabled={!!action.busy} onClick={() => add("/samples/bills", {})}>Use the simulated bills</button>}
      </div>
      {done && <p role="status">{done}</p>}
      {(problem || action.problem) && <p role="alert">{problem || action.problem}</p>}
      {data?.length === 0 && <p className="empty">No bills yet.</p>}
      {mine.length > 0 && (
        <>
          <dl className="totals">
            <div><dd>{covered.length} of {mine.length}</dd><dt>bills have a confirmed contract</dt></div>
            <div><dd>{pounds(sum(mine, "claim"))}</dd><dt>charged by mistake</dt></div>
            <div><dd>{pounds(sum(mine, "advice"))}</dd><dt>paid because a contract had ended</dt></div>
          </dl>
          <div className="filters">
            <label>Show
              <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="findings">Bills with a finding</option>
                <option value="claim">To claim back</option>
                <option value="check">To check by hand</option>
                <option value="no_contract">Without a contract</option>
                <option value="all">All bills</option>
              </select>
            </label>
            <span className="count">{shown.length} bills</span>
          </div>
          {shown.length === 0 && <p className="empty">No bill in this list.</p>}
          {shown.length > 0 && (
            <div className="scroll">
              <table>
                <thead><tr><th>Bill</th><th>Meter</th><th>Period</th><th className="number">Charged</th><th>What we found</th><th>Next step</th></tr></thead>
                <tbody>{shown.map((b) => <BillRow key={b.id} line={b} />)}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

export function BillRow({ line: { bill, site, expected, findings, claim_id } }: { line: CheckedBill }) {
  const amounts = findings.filter((f) => f.amount !== null);
  return (
    <tr>
      <td>{bill.bill_number}</td>
      <td>{bill.meter_number}<br /><span className="hint">{site}</span></td>
      <td>{day(bill.period_start)} to {day(bill.period_end)}</td>
      <td className="number">{pounds(Number(bill.total_gbp))}</td>
      <td>
        {findings.length === 0 && "The bill is right"}
        {findings.map((f) => <div key={f.code}><strong>{findingName(f.code)}</strong><br /><span className="hint">{f.detail}</span></div>)}
        {amounts.length > 0 && expected !== null && (
          <details>
            <summary>How the amount was calculated</summary>
            <table className="sum">
              <tbody>
                <tr><td>Charged</td><td className="number">{pounds(Number(bill.total_gbp))}</td></tr>
                {amounts.map((f) => <tr key={f.code}><td>{findingName(f.code)}</td><td className="number">{pounds(-Number(f.amount))}</td></tr>)}
                <tr><th>Right amount</th><th className="number">{pounds(Number(expected))}</th></tr>
              </tbody>
            </table>
          </details>
        )}
      </td>
      <td>
        {claim_id ? <a href="#/claims">In claim {claim_id}</a> : [...new Set(findings.map((f) => f.treatment))].map((t) => <Tag key={t} of={TREATMENT[t]} />)}
      </td>
    </tr>
  );
}
