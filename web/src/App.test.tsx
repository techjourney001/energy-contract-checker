import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Answer, CheckedBill, Claim, Contract } from "./api";
import { App } from "./App";
import { BillRow } from "./BillsPage";
import { Paper } from "./ContractPage";
import { endText } from "./words";

const quoted = <T,>(value: T) => ({ value, page: 1, quote: `quote ${value}` });
const answer: Answer = {
  contract_number: quoted("QUO-1"), supplier: quoted("Quorvane Energy Ltd"), fuel: "electricity", start_date: quoted("2025-04-01"), end_date: null,
  micro_business: quoted(false), notice_days: quoted(30), meters: [{ meter_number: quoted("9964953933243"), unit_rate: quoted(28.51), standing_charge: quoted(90.31) }],
};
const contract = (more: Partial<Contract>): Contract => ({
  id: 7, at: "2026-12-27T10:00:00+00:00", file_name: "C01.pdf", uploaded_by: "Ana", status: "to_send", hidden: { PERSON: 1, EMAIL: 2 }, scanned: 0,
  problems: null, terms: null, confirmed_by: null, renewal: null, pages: ["Dear [PERSON_1],\nask Tinkerbell"], marks: [["Tinkerbell"]], answer: null, ...more,
});
const claim: Claim = {
  id: 3, at: "2026-12-27T10:00:00+00:00", contract_id: 7, supplier: "Quorvane Energy Ltd", total_pence: 125050, items: [{ bill_number: "B1" }],
  email: { to: "billing@quorvane.example", subject: "Billing errors", body: "Hello" }, status: "waiting", requested_by: "Ana", decided_by: null, decided_at: null, note: null,
};

let answers: Record<string, unknown>;
let requests: { path: string; init: RequestInit }[];

function signIn(name: string, role: string, hash: string, more: Record<string, unknown>) {
  sessionStorage.setItem("sign-in", JSON.stringify({ demo: name }));
  window.location.hash = hash;
  answers = { "/api/me": { name, role, spent_today_usd: 0, daily_limit_usd: 1, model: "offline-rules", sends_data: false }, "/api/sign-in": { demo_people: { Ana: "analyst" } }, ...more };
}

beforeEach(() => {
  requests = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    requests.push({ path, init });
    return path in answers ? new Response(JSON.stringify(answers[path])) : new Response(JSON.stringify({ detail: "A valid key is needed" }), { status: 401 });
  });
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

test("codes and words that could be personal are marked in the text", () => {
  const { container } = render(<Paper pages={["Dear [PERSON_1], ask Ann (x) or Annabel"]} marks={[["Ann (x)", "Ann"]]} />);
  expect([...container.querySelectorAll("mark")].map((m) => [m.textContent, m.className])).toEqual([["[PERSON_1]", "code"], ["Ann (x)", "look"]]);
  expect(container.querySelector("pre")!.textContent).toBe("Dear [PERSON_1], ask Ann (x) or Annabel");
});

test.each([
  ["2026-12-01", "Give notice by 1 Jan 2027"],
  ["2027-01-15", "Ends on 31 Jan 2027, too late for notice"],
  ["2027-02-01", "Ended on 31 Jan 2027"],
])("the end of a contract seen on %s", (today, text) => {
  expect(endText({ end: "2027-01-31", notice_by: "2027-01-01" }, today)).toBe(text);
});

test("nothing is sent until the person presses the button", async () => {
  signIn("Ana", "analyst", "#/contract/7", { "/api/contracts/7": contract({}), "/api/contracts/7/read": {}, "/api/contracts/7/hide": {} });
  render(<App />);
  await screen.findByText(/1 name, 2 email addresses/);
  await userEvent.type(screen.getByLabelText("Hide more words"), "Tinkerbell");
  await userEvent.click(screen.getByRole("button", { name: "Hide" }));
  await waitFor(() => expect(requests.find((r) => r.path.endsWith("/hide"))?.init.body).toBe('{"words":"Tinkerbell"}'));
  expect(requests.some((r) => r.path.endsWith("/read"))).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: /Nothing personal is left/ }));
  await waitFor(() => expect(requests.find((r) => r.path.endsWith("/read"))?.init).toMatchObject({ method: "POST", headers: { "X-Demo-Person": "Ana" } }));
});

test("a missing value must be filled in before the terms are confirmed", async () => {
  signIn("Ana", "analyst", "#/contract/7", {
    "/api/contracts/7": contract({ status: "to_confirm", answer, problems: { end_date: "Not found in the contract" }, marks: [] }), "/api/contracts/7/confirm": {},
  });
  render(<App />);
  await screen.findByText("Not found in the contract");
  await userEvent.click(screen.getByRole("button", { name: "These terms are right" }));
  expect(requests.some((r) => r.path.endsWith("/confirm"))).toBe(false);
  await userEvent.type(screen.getByLabelText(/^End/), "2027-03-31");
  await userEvent.click(screen.getByRole("button", { name: "These terms are right" }));
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/confirm"))).toBe(true));
  expect(JSON.parse(String(requests.find((r) => r.path.endsWith("/confirm"))!.init.body))).toEqual({
    contract_number: "QUO-1", supplier: "Quorvane Energy Ltd", fuel: "electricity", start_date: "2025-04-01", end_date: "2027-03-31", micro_business: false, notice_days: 30,
    meters: [{ meter_number: "9964953933243", unit_rate: "28.51", standing_charge: "90.31" }],
  });
});

test("a bill shows how the right amount was calculated", () => {
  const line: CheckedBill = {
    id: 1, bill: { bill_number: "B1", supplier: "S", meter_number: "99", period_start: "2026-05-01", period_end: "2026-05-31", total_gbp: "120.00" }, site: "Shop 1",
    contract_id: 7, expected: "100.00", claim_id: null,
    findings: [{ code: "unit_rate", detail: "Charged 30 p", amount: "15.00", treatment: "claim" }, { code: "vat_rate", detail: "VAT", amount: "5.00", treatment: "claim" }],
  };
  render(<table><tbody><BillRow line={line} /></tbody></table>);
  for (const text of ["-£15.00", "-£5.00", "£100.00"]) expect(screen.getByText(text)).toBeTruthy();
  expect(screen.getAllByText("Claim it back")).toHaveLength(1);
});

test("an approver approves, and the decision is sent as that person", async () => {
  signIn("Ben", "approver", "#/claims", { "/api/claims": [claim], "/api/claims/3/approve": {} });
  render(<App />);
  await screen.findByText(/£1,250.50/);
  await userEvent.click(screen.getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(requests.find((r) => r.path === "/api/claims/3/approve")?.init).toMatchObject({ method: "POST", headers: { "X-Demo-Person": "Ben" } }));
});

test.each([
  ["Ana", "analyst", "Only an approver can decide."],
  ["Ana", "approver", "You prepared this claim, so another approver must decide."],
])("%s as %s cannot decide", async (name, role, text) => {
  signIn(name, role, "#/claims", { "/api/claims": [claim] });
  render(<App />);
  expect(await screen.findByText(text)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("a wrong key leads back to the sign-in page with the reason", async () => {
  signIn("Eve", "approver", "", {});
  delete answers["/api/me"];
  render(<App />);
  expect(await screen.findByText("A valid key is needed")).toBeTruthy();
  expect(sessionStorage.getItem("sign-in")).toBeNull();
});
