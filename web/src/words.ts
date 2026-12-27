import type { ContractLine, Finding } from "./api";

export type Tone = "wait" | "stop" | "done" | "quiet";

export const words = (text: string) => {
  const plain = text.replaceAll("_", " ");
  return plain.charAt(0).toUpperCase() + plain.slice(1);
};

export const pounds = (value: number) => new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(value);

export const time = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** What to do about the end of a contract, seen from today. */
export function endText(renewal: { end: string; notice_by: string } | null, today = new Date().toISOString().slice(0, 10)) {
  if (!renewal) return "";
  if (renewal.end < today) return `Ended on ${day(renewal.end)}`;
  return renewal.notice_by < today ? `Ends on ${day(renewal.end)}, too late for notice` : `Give notice by ${day(renewal.notice_by)}`;
}

export const STATUS: Record<ContractLine["status"], [string, Tone]> = {
  to_send: ["Check and send", "wait"],
  to_confirm: ["Confirm the terms", "wait"],
  confirmed: ["Confirmed", "done"],
};

export const TREATMENT: Record<Finding["treatment"], [string, Tone]> = {
  claim: ["Claim it back", "stop"],
  advice: ["Costs money", "wait"],
  check: ["Check by hand", "wait"],
  too_little: ["Charged too little", "quiet"],
};

const FINDINGS: Record<string, string> = {
  arithmetic: "Wrong total",
  days: "Wrong number of days",
  readings: "Overlapping reading",
  usage: "Usage does not fit the readings",
  unit_rate: "Wrong unit rate",
  standing_charge: "Wrong standing charge",
  ccl_rate: "Wrong Climate Change Levy",
  vat_rate: "Wrong VAT rate",
  duplicate: "Billed twice",
  removed_meter: "Meter was removed",
  after_contract_end: "Contract has ended",
  overlap: "Periods overlap",
  back_billing: "Billed more than a year late",
  no_contract: "No contract",
  missing_reading: "Gap between readings",
  tax_change: "Tax changed in this period",
};
export const findingName = (code: string) => FINDINGS[code] ?? words(code);

const HIDDEN: Record<string, [string, string]> = {
  PERSON: ["name", "names"], EMAIL: ["email address", "email addresses"], PHONE: ["phone number", "phone numbers"],
  ADDRESS: ["address", "addresses"], BANK: ["bank detail", "bank details"], BIRTH_DATE: ["date of birth", "dates of birth"],
  OTHER: ["other unknown text", "other unknown texts"], HIDDEN: ["text that you chose", "texts that you chose"],
};
export const hiddenText = (hidden: Record<string, number>) =>
  Object.entries(hidden)
    .map(([kind, count]) => `${count} ${HIDDEN[kind]?.[count === 1 ? 0 : 1] ?? words(kind)}`)
    .join(", ");
