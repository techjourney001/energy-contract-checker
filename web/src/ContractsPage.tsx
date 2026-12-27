import { useState } from "react";
import type { Call, Contract, ContractLine } from "./api";
import { Tag } from "./Tag";
import { useAction } from "./useAction";
import { useLoad } from "./useLoad";
import { day, STATUS } from "./words";

export function ContractsPage({ call }: { call: Call }) {
  const { data, problem } = useLoad<ContractLine[]>(call, "/contracts");
  const samples = useLoad<{ contracts: string[] }>(call, "/samples");
  const [sample, setSample] = useState("");
  const action = useAction();
  const open = (request: Promise<Contract>) => request.then((c) => { window.location.hash = `#/contract/${c.id}`; });
  const upload = (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return action.run("Reading the file", () => open(call<Contract>("/contracts", form)));
  };
  const names = samples.data?.contracts ?? [];
  return (
    <>
      <h1>Contracts</h1>
      <p className="hint">The file is read on this computer and is not kept. Personal data is hidden before you decide to send the text to the AI.</p>
      <div className="upload">
        <label>
          Upload a contract (PDF)
          <input type="file" accept="application/pdf" disabled={!!action.busy} onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </label>
        {names.length > 0 && (
          <>
            <label>
              Or use a simulated contract
              <select value={sample} onChange={(e) => setSample(e.target.value)}>
                <option value="">Choose one</option>
                {names.map((n) => <option key={n}>{n}</option>)}
              </select>
            </label>
            <button disabled={!sample || !!action.busy} onClick={() => action.run("Reading the file", () => open(call<Contract>(`/samples/contracts/${sample}`, {})))}>
              Read it
            </button>
          </>
        )}
      </div>
      {action.busy && <p role="status">{action.busy}. A scan takes a few seconds for each page.</p>}
      {(problem || action.problem) && <p role="alert">{problem || action.problem}</p>}
      {data?.length === 0 && <p className="empty">No contract yet. Upload one to start.</p>}
      {data && data.length > 0 && (
        <ul className="rows">
          {data.map((c) => (
            <li key={c.id}>
              <a href={`#/contract/${c.id}`}>
                <span className="kind">{c.terms ? c.terms.fuel : "New"}</span>
                <span className="what">
                  <strong>{c.terms ? `${c.terms.contract_number}, ${c.terms.supplier}` : c.file_name}</strong>
                  <span>{c.terms ? `${c.terms.meters.length} ${c.terms.meters.length === 1 ? "meter" : "meters"}, confirmed by ${c.confirmed_by}` : `Uploaded by ${c.uploaded_by}`}</span>
                </span>
                <span className="when">{c.renewal && `Give notice by ${day(c.renewal.notice_by)}`}</span>
                <Tag of={STATUS[c.status]} />
              </a>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
