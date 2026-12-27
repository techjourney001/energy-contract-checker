"""Free rules instead of a language model, for the demo and the tests. They know the wording of the sample contracts only."""
from __future__ import annotations

import re

from pydantic import BaseModel

from energy_checker import meters
from energy_checker.extraction import dates
from energy_checker.llm import Usage

DATE = r"(\d{1,2}(?:/\d{2}/| [A-Z][a-z]+ )\d{4})"
PRICE = r"£?\d+\.\d+"


class OfflineModel:
    def __init__(self, model: str = "offline-rules"):
        self.model = model

    def generate(self, system: str, user: str, schema: type[BaseModel]) -> tuple[BaseModel, Usage]:
        pages = re.findall(r'<page number="\d+">\n(.*?)\n</page>', user, re.S)
        fuel = _find(pages, r"(?:fuel|provides|supply|your) (electricity|gas)\b")
        answer = {"supplier": _find(pages, r"\A\s*([^\n]+)"), "contract_number": _find(pages, r"\b([A-Z]{3}-\d{4}-\d{4})\b"),
                  "fuel": fuel and fuel["value"].lower(), "meters": _meters(pages),
                  "start_date": _date(_find(pages, rf"(?:start date|from) {DATE}")),
                  "end_date": _date(_find(pages, rf"(?:end date|until|\(the start date\) to)\s{DATE}")),
                  "notice_days": _find(pages, r"\b(\d+) days(?:'| before)"), "micro_business": _micro(pages)}
        if answer["notice_days"]:
            answer["notice_days"]["value"] = float(answer["notice_days"]["value"])
        return schema.model_validate(answer), Usage(self.model)


def _find(pages: list[str], pattern: str) -> dict | None:
    for number, page in enumerate(pages, start=1):
        if m := re.search(pattern, page, re.I):
            return {"value": m[1], "page": number, "quote": m[0].strip()}
    return None


def _date(found: dict | None) -> dict | None:
    return found and found | {"value": min(dates(found["value"]), default="")}


def _micro(pages: list[str]) -> dict | None:
    found = _find(pages, r"(micro business (?:yes|no)\b|(?:is|are) (?:not )?a micro business)")
    return found and found | {"value": not re.search(r"\b(no|not)\b", found["quote"], re.I)}


def _meters(pages: list[str]) -> list[dict]:
    result = []
    for number, page in enumerate(pages, start=1):
        for start, end in sorted(meters.positions(page)):
            prices = re.match(rf"[^£\d]*({PRICE})[^£\d]*({PRICE})", page[end:])
            if prices:
                quote = {"page": number, "quote": page[start:end + prices.end()]}
                rate, standing = (round(float(p[1:]) * 100, 4) if p.startswith("£") else float(p) for p in prices.groups())
                result.append({"meter_number": {"value": meters.digits(page[start:end]), **quote}, "unit_rate": {"value": rate, **quote},
                               "standing_charge": {"value": standing, **quote}})
    return result
