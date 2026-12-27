import type { Audit, Call } from "./api";
import { useLoad } from "./useLoad";
import { time, words } from "./words";

export function AuditPage({ call }: { call: Call }) {
  const { data, problem } = useLoad<Audit>(call, "/audit");
  return (
    <>
      <h1>Audit log</h1>
      {problem && <p role="alert">{problem}</p>}
      {data && (
        <>
          <p className={data.intact ? "intact" : undefined} role={data.intact ? undefined : "alert"}>
            {data.intact ? "The chain is intact: no line was changed or removed." : "The chain is broken: a line was changed or removed."}
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Line</th>
                  <th>Time</th>
                  <th>Person</th>
                  <th>Event</th>
                  <th>Number</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {data.lines.map((line) => (
                  <tr key={line.id}>
                    <td>{line.id}</td>
                    <td>{time(line.at)}</td>
                    <td>{line.person}</td>
                    <td>{words(line.event)}</td>
                    <td>{line.subject_id}</td>
                    <td>
                      {Object.entries(JSON.parse(line.detail) as Record<string, string | number | string[]>)
                        .filter(([, value]) => !Array.isArray(value) || value.length > 0)
                        .map(([name, value]) => `${words(name)}: ${String(value).replaceAll("_", " ")}`)
                        .join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
