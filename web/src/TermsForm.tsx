import { type FormEvent, type ReactNode, useState } from "react";
import type { Answer, Quoted } from "./api";
import { useAction } from "./useAction";

type Values = Record<"contract_number" | "supplier" | "fuel" | "start_date" | "end_date" | "micro_business" | "notice_days", string>;
type MeterValues = Record<"meter_number" | "unit_rate" | "standing_charge", string>;

const text = (quoted: Quoted<string | number | boolean> | null) => (quoted ? String(quoted.value) : "");

export function TermsForm({ answer, problems, onConfirm }: { answer: Answer; problems: Record<string, string>; onConfirm: (terms: object) => Promise<unknown> }) {
  const [values, setValues] = useState<Values>({
    contract_number: text(answer.contract_number), supplier: text(answer.supplier), fuel: answer.fuel ?? "", start_date: text(answer.start_date),
    end_date: text(answer.end_date), micro_business: text(answer.micro_business), notice_days: text(answer.notice_days),
  });
  const [meters, setMeters] = useState<MeterValues[]>(answer.meters.map((m) => ({ meter_number: text(m.meter_number), unit_rate: text(m.unit_rate), standing_charge: text(m.standing_charge) })));
  const action = useAction();
  const set = (name: keyof Values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
  const setMeter = (n: number, name: keyof MeterValues, value: string) => setMeters(meters.map((m, i) => (i === n ? { ...m, [name]: value } : m)));
  const confirm = (e: FormEvent) => {
    e.preventDefault();
    void action.run("Saving", () => onConfirm({ ...values, micro_business: values.micro_business === "true", notice_days: values.notice_days ? Number(values.notice_days) : null, meters }));
  };
  const field = (name: keyof Values, title: string, control: ReactNode) => {
    const found = name === "fuel" ? null : answer[name];
    return (
      <label>
        {title}
        {control}
        {problems[name] && <small className="wrong">{problems[name]}</small>}
        {found && <small>Page {found.page}: “{found.quote}”</small>}
      </label>
    );
  };
  return (
    <form className="terms" onSubmit={confirm}>
      {Object.keys(problems).length > 0 && <p role="alert">Some values could not be proved with the text. They are marked below.</p>}
      <div className="pair">
        {field("supplier", "Supplier", <input required value={values.supplier} onChange={set("supplier")} />)}
        {field("contract_number", "Contract number", <input required value={values.contract_number} onChange={set("contract_number")} />)}
        {field("fuel", "Fuel", <select required value={values.fuel} onChange={set("fuel")}><option value="">Choose</option><option value="electricity">Electricity</option><option value="gas">Gas</option></select>)}
        {field("micro_business", "Micro business", <select required value={values.micro_business} onChange={set("micro_business")}><option value="">Choose</option><option value="true">Yes</option><option value="false">No</option></select>)}
        {field("start_date", "Start", <input required type="date" value={values.start_date} onChange={set("start_date")} />)}
        {field("end_date", "End", <input required type="date" value={values.end_date} onChange={set("end_date")} />)}
        {field("notice_days", "Notice in days", <input type="number" min="0" max="730" value={values.notice_days} onChange={set("notice_days")} />)}
      </div>
      {problems.meters && <p role="alert">{problems.meters}</p>}
      {meters.map((m, n) => {
        const wrong = Object.entries(problems).filter(([name]) => name.startsWith(`meters.${n}.`));
        const found = answer.meters[n];
        return (
          <fieldset className="meter" key={n} aria-label={`Meter ${n + 1}`}>
            <label>Meter number<input required value={m.meter_number} onChange={(e) => setMeter(n, "meter_number", e.target.value.replace(/\s/g, ""))} /></label>
            <label>Pence per kWh<input required inputMode="decimal" value={m.unit_rate} onChange={(e) => setMeter(n, "unit_rate", e.target.value)} /></label>
            <label>Pence per day<input required inputMode="decimal" value={m.standing_charge} onChange={(e) => setMeter(n, "standing_charge", e.target.value)} /></label>
            {wrong.map(([name, message]) => <small className="wrong" key={name}>{message}</small>)}
            {found && <small>{[...new Set([found.meter_number, found.unit_rate, found.standing_charge].map((q) => `Page ${q.page}: “${q.quote}”`))].join(" ")}</small>}
          </fieldset>
        );
      })}
      <button type="button" className="link" onClick={() => setMeters([...meters, { meter_number: "", unit_rate: "", standing_charge: "" }])}>Add a meter</button>
      {action.problem && <p role="alert">{action.problem}</p>}
      <button disabled={!!action.busy || meters.length === 0}>These terms are right</button>
    </form>
  );
}
