"""Measures three things: hidden personal data, terms read from the contracts, and mistakes found on the bills.

    python evals/run.py                                  # free, with the offline rules
    python evals/run.py --provider openai                # shows the estimated cost and stops
    python evals/run.py --provider openai --yes          # makes the paid calls

The contracts of each round were written after the last change of the rules. They have other names, wording and layouts.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from energy_checker import extraction, redaction
from energy_checker.bills import Agreement, check_all, read_csv
from energy_checker.config import DATA, MODELS, PRICES, ROOT
from energy_checker.llm import ModelError, get_model
from energy_checker.reading import read_pdf

RESULTS = ROOT / "evals" / "results"
TRUTH = json.loads((ROOT / "evals" / "truth.json").read_text(encoding="utf-8"))
LIMIT_USD = 1.90          # no new call after this, for one run
spent: list[float] = []
SETS = tuple(k for k in TRUTH if k != "bills")


with (DATA / "suppliers.csv").open(encoding="utf-8", newline="") as records:
    SUPPLIERS = tuple(row["supplier"] for row in csv.DictReader(records))


def read_text(case: dict) -> list[str]:
    return [p.text for p in read_pdf((ROOT / case["file"]).read_bytes())]


def plain(text: str) -> str:
    return re.sub(r"\W", "", text).lower()


# ---------- 1. Personal data ----------

def visible(item: dict, text: str) -> bool:
    """Whether a reader could still see the value, or a telling part of it: one name, the street or the postcode.
    A particle such as van tells nothing, and April in 1 April 2025 is not a name."""
    if plain(item["text"]) in plain(text):
        return True
    if item["type"] == "PERSON":
        return any(re.search(rf"(?<!\w)(?<!\d ){re.escape(part)}(?!\w| \d)", text) for part in item["text"].split() if not part.islower())
    if item["type"] == "ADDRESS":
        *street, _town, postcode = re.split(r", |\n", item["text"])
        return any(plain(part) in plain(text) for part in (*street, postcode))
    return False


def needed_values(terms: dict) -> list[str | float]:
    """What the model must still be able to read."""
    return [terms["contract_number"], terms["supplier"], terms["start_date"], terms["end_date"],
            *(v for m in terms["meters"] for v in (m["meter_number"], float(m["unit_rate"]), float(m["standing_charge"])))]


def readable(value: str | float, text: str) -> bool:
    if isinstance(value, float):
        return bool({value, round(value / 100, 6)} & {float(n) for n in re.findall(r"\d+\.\d+", text)})
    return value in extraction.dates(text) or plain(value) in plain(text)


def marks(pages: list[str]) -> list[str]:
    return [word for page in pages for word in redaction.marks(page)]


def marked(item: dict, pages: list[str]) -> bool:
    """Whether the person who releases the text gets a mark on the value, or on a part of it."""
    parts = [plain(p) for p in ([item["text"]] if item["type"] == "BANK" else re.split(r"[ ,]+", item["text"]))]
    return any(p in plain(word) for word in marks(pages) for p in parts if len(p) > 1)


def presidio_alone(pages: list[str]) -> list[str]:
    """The same tool with its own rules only, to see what the added patterns are worth."""
    hidden = []
    for page in pages:
        for r in sorted(redaction.name_finder().analyze(page, language="en"), key=lambda r: -r.start):
            page = page[:r.start] + "[X]" + page[r.end:]
        hidden.append(page)
    return hidden


def measure_privacy(texts: dict[str, list[str]], hidden: dict[str, list[str]]) -> dict:
    result = {}
    for kind in SETS:
        cases = TRUTH[kind]
        for name, outputs in (("this project", hidden), ("Presidio alone", {c["id"]: presidio_alone(texts[c["id"]]) for c in cases})):
            missed = [{"contract": c["id"], **item} for c in cases for item in c["personal"] if visible(item, "\n".join(outputs[c["id"]]))]
            needed = [(c["id"], v) for c in cases for v in needed_values(c["terms"])]
            lost = [f"{i}: {v}" for i, v in needed if readable(v, " ".join(texts[i])) and not readable(v, " ".join(outputs[i]))]
            result[f"{kind}, {name}"] = {"values": sum(len(c["personal"]) for c in cases), "still_visible": len(missed),
                                         "by_type": dict(Counter(m["type"] for m in missed)), "missed": missed,
                                         "missed_but_marked": sum(marked(m, outputs[m["contract"]]) for m in missed),
                                         "marks_per_contract": round(statistics.mean(len(marks(outputs[c["id"]])) for c in cases), 1),
                                         "contract_values": len(needed), "hidden_by_mistake": lost}
    return result


# ---------- 2. Terms ----------

def flat(terms: dict) -> dict[str, object]:
    """One entry for each value, so that every value counts once."""
    listed = {k: v for k, v in terms.items() if k != "meters"}
    for m in terms["meters"]:
        listed |= {f"{m['meter_number']} unit_rate": float(m["unit_rate"]), f"{m['meter_number']} standing_charge": float(m["standing_charge"])}
    return listed


def values(answer: dict) -> dict:
    """The model's answer in the form of the right answers."""
    simple = {k: v["value"] if isinstance(v, dict) else v for k, v in answer.items() if k != "meters"}
    return simple | {"meters": [{k: v["value"] for k, v in m.items()} for m in answer["meters"]]}


def read_contract(case: dict, pages: list[str], model) -> dict:
    start, cost, calls = time.perf_counter(), 0.0, 0

    def ask(system, user, schema):
        nonlocal cost, calls
        if sum(spent) > LIMIT_USD:
            raise ModelError("the limit for one evaluation was reached")
        calls += 1
        try:
            answer, used = model.generate(system, user, schema)
        except ModelError as error:
            spent.append(error.usage.cost_usd if error.usage else 0)
            raise
        spent.append(used.cost_usd)
        cost += used.cost_usd
        return answer

    try:
        terms, problems = extraction.read_terms(ask, pages)
    except ModelError as error:
        return {"id": case["id"], "error": str(error), "right": 0, "of": len(flat(case["terms"])), "wrong": {}, "cost_usd": cost, "seconds": 0}
    got, want = flat(values(terms.model_dump())), flat(case["terms"])
    wrong = {k: {"read": got.get(k), "right": v} for k, v in want.items() if got.get(k) != v}
    wrong |= {k: {"read": v, "right": None} for k, v in got.items() if k not in want}
    return {"id": case["id"], "right": sum(got.get(k) == v for k, v in want.items()), "of": len(want), "wrong": wrong, "problems": problems,
            "wrong_without_a_warning": [k for k in wrong if got.get(k) is not None and not problems], "calls": calls, "cost_usd": round(cost, 6),
            "seconds": round(time.perf_counter() - start, 1), "terms": values(terms.model_dump())}


def false_warnings(row: dict) -> list[str]:
    """Too many of them, and people stop reading warnings."""
    numbers = [m["meter_number"] for m in row.get("terms", {}).get("meters", [])]
    names = [re.sub(r"meters\.(\d+)\.", lambda m: numbers[int(m[1])] + " ", name) for name in row.get("problems", {})]
    return [name for name in names if name not in row["wrong"]]


# ---------- 3. Bills ----------

def measure_bills(contracts: list[dict]) -> dict:
    """Uses the terms exactly as they were read. In the application a person confirms them first."""
    agreements: dict[str, list[Agreement]] = {}
    for number, t in enumerate(contracts):
        if not all((t["start_date"], t["end_date"], t["fuel"])):
            continue
        for m in t["meters"]:
            agreements.setdefault(m["meter_number"], []).append(Agreement(
                number, t["supplier"], t["fuel"], date.fromisoformat(t["start_date"]), date.fromisoformat(t["end_date"]),
                bool(t["micro_business"]), D(str(m["unit_rate"])), D(str(m["standing_charge"]))))
    with (DATA / "meters.csv").open(encoding="utf-8", newline="") as file:
        removed = {r["meter_number"]: date.fromisoformat(r["removed_on"]) for r in csv.DictReader(file) if r["removed_on"]}
    results = check_all(read_csv((DATA / "bills.csv").read_bytes()), agreements, removed)
    truth, found, amounts, missed, alarms = TRUTH["bills"], 0, 0, [], []
    claim = D(0)
    for r in results:
        want, codes = truth.get(r.bill.bill_number), [f.code for f in r.findings]
        claim += sum((f.amount for f in r.findings if f.treatment == "claim"), D(0))
        if want and want["code"] in codes:
            found += 1
            amounts += want["amount"] is None or next(f.amount for f in r.findings if f.code == want["code"]) == D(want["amount"])
        elif want:
            missed.append(f"{r.bill.bill_number}: {want['code']}")
        alarms += [f"{r.bill.bill_number}: {c}" for c in codes if not want or c != want["code"]]
    right = sum((D(t["amount"]) for t in truth.values() if t["amount"] and D(t["amount"]) > 0 and t["code"] != "after_contract_end"), D(0))
    return {"bills": len(results), "with_a_mistake": len(truth), "found": found, "right_amount": amounts, "missed": missed, "false_alarms": alarms,
            "claim_gbp": str(claim), "right_claim_gbp": str(right)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=list(MODELS), default="offline")
    parser.add_argument("--yes", action="store_true", help="make the paid calls")
    parser.add_argument("--check", action="store_true", help="fail if the free results are worse than the recorded ones")
    options = parser.parse_args()
    model = MODELS[options.provider]
    cases = [c for kind in SETS for c in TRUTH[kind]]
    if options.provider != "offline":
        price_in, price_out = PRICES[model]
        most = 2 * len(cases) * (2500 * price_in + 2500 * price_out) / 1e6       # every contract read twice
        print(f"{model}: {len(cases)} contracts, at most about ${most:.2f}")
        if not options.yes:
            print("Add --yes to make the paid calls.")
            return
    with ThreadPoolExecutor(3) as pool:
        texts = {c["id"]: pages for c, pages in zip(cases, pool.map(read_text, cases), strict=True)}
    hidden = {i: redaction.redact(pages, SUPPLIERS)[0] for i, pages in texts.items()}
    if options.provider == "offline":
        privacy = measure_privacy(texts, hidden)
        recorded = json.loads((RESULTS / "privacy.json").read_text(encoding="utf-8")) if options.check else {}
        for name, r in recorded.items():
            if "Presidio" not in name and any(len(privacy[name][k]) > len(r[k]) for k in ("missed", "hidden_by_mistake")):
                raise SystemExit(f"Worse than the recorded result: {name}: {privacy[name]}")
        save("privacy", privacy)
        for name, r in privacy.items():
            print(f"{name:<26} {r['still_visible']:>3} of {r['values']} still visible {r['by_type']}, {r['missed_but_marked']} of them marked, "
                  f"{r['marks_per_contract']} marks per contract, {len(r['hidden_by_mistake'])} hidden by mistake")
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(lambda c: read_contract(c, hidden[c["id"]], get_model(options.provider)), cases))
    if options.provider == "offline":
        for r in rows:
            r["seconds"] = 0
    result = {"model": model, "cost_usd": round(sum(spent), 4), "median_seconds": statistics.median(r["seconds"] for r in rows)}
    for kind in SETS:
        part = [r for r, c in zip(rows, cases, strict=True) if c in TRUTH[kind]]
        result[kind] = {"right": sum(r["right"] for r in part), "of": sum(r["of"] for r in part),
                        "right_but_with_a_warning": sum(len(false_warnings(r)) for r in part),
                        "wrong_without_a_warning": sum(len(r.get("wrong_without_a_warning", [])) for r in part)}
    result["bills"] = measure_bills([r["terms"] for r, c in zip(rows, cases, strict=True) if c in TRUTH["samples"] and "terms" in r])
    if options.check and (result["samples"]["right"] < result["samples"]["of"] or result["bills"]["missed"] or result["bills"]["false_alarms"]):
        raise SystemExit(f"Worse than the recorded result: {result}")
    print(json.dumps(result, indent=1, ensure_ascii=False))
    for r in rows:
        if r["wrong"] or r.get("error"):
            print(r["id"], r.get("error") or r["wrong"])
    save(options.provider, result | {"contracts": rows})


def save(name: str, content: dict) -> None:
    (RESULTS / f"{name}.json").write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    Path(RESULTS).mkdir(exist_ok=True)
    main()
