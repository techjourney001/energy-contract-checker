// The shapes that the API returns, and one function to call it.

export interface Me {
  name: string;
  role: "analyst" | "approver";
  spent_today_usd: number;
  daily_limit_usd: number;
  model: string;
  sends_data: boolean;
}

export interface Quoted<T> {
  value: T;
  page: number;
  quote: string;
}

/** What the model read. The person changes it into Terms. */
export interface Answer {
  contract_number: Quoted<string> | null;
  supplier: Quoted<string> | null;
  fuel: Terms["fuel"] | null;
  start_date: Quoted<string> | null;
  end_date: Quoted<string> | null;
  micro_business: Quoted<boolean> | null;
  notice_days: Quoted<number> | null;
  meters: { meter_number: Quoted<string>; unit_rate: Quoted<number>; standing_charge: Quoted<number> }[];
}

export interface Terms {
  contract_number: string;
  supplier: string;
  fuel: "electricity" | "gas";
  start_date: string;
  end_date: string;
  micro_business: boolean;
  notice_days: number | null;
  meters: { meter_number: string; unit_rate: string; standing_charge: string }[];
}

export interface ContractLine {
  id: number;
  at: string;
  file_name: string;
  uploaded_by: string;
  status: "to_send" | "to_confirm" | "confirmed";
  hidden: Record<string, number>;
  scanned: number;
  problems: Record<string, string> | null;
  terms: Terms | null;
  confirmed_by: string | null;
  renewal: { end: string; notice_by: string } | null;
}

export interface Contract extends ContractLine {
  pages: string[];
  marks: string[][];
  answer: Answer | null;
}

export interface Finding {
  code: string;
  detail: string;
  amount: string | null;
  treatment: "claim" | "advice" | "check" | "too_little";
}

export interface CheckedBill {
  id: number;
  bill: { bill_number: string; supplier: string; meter_number: string; period_start: string; period_end: string; total_gbp: string };
  site: string | null;
  contract_id: number | null;
  expected: string | null;
  findings: Finding[];
  claim_id: number | null;
}

export interface Claim {
  id: number;
  at: string;
  contract_id: number;
  supplier: string;
  total_pence: number;
  items: { bill_number: string }[];
  email: { to: string; subject: string; body: string };
  status: "waiting" | "approved" | "rejected";
  requested_by: string;
  decided_by: string | null;
  decided_at: string | null;
  note: string | null;
}

export interface Audit {
  intact: boolean;
  lines: { id: number; at: string; person: string; event: string; subject_id: number | null; detail: string }[];
}

export type SignIn = { key: string } | { demo: string };
/** With a body it sends a POST request: a file as a form, anything else as JSON. */
export type Call = <T>(path: string, body?: object, method?: "DELETE") => Promise<T>;

export function client(who: SignIn): Call {
  const identity: Record<string, string> = "key" in who ? { Authorization: `Bearer ${who.key}` } : { "X-Demo-Person": who.demo };
  return async (path, body, method) => {
    const form = body instanceof FormData;
    const response = await fetch(`/api${path}`, {
      method: method ?? (body ? "POST" : "GET"),
      headers: { ...identity, ...(body && !form && { "Content-Type": "application/json" }) },
      body: form ? body : body && JSON.stringify(body),
    }).catch(() => {
      throw new Error("The server does not answer. Is it running?");
    });
    const content = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = content?.detail;
      const field = Array.isArray(detail) ? `Please check ${detail[0]?.loc?.slice(1).join(" ").replaceAll("_", " ")}: ${detail[0]?.msg}` : "";
      throw new Error(typeof detail === "string" ? detail : field || `The request failed (${response.status})`);
    }
    return content;
  };
}
