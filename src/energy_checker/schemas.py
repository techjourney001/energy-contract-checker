"""What a language model must return: each term with the page and the words that it comes from."""
from __future__ import annotations

import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def no_invisible_characters(cls, value: Any) -> Any:
        return "".join(c for c in value if unicodedata.category(c) != "Cf") if isinstance(value, str) else value


class Quoted(Strict):
    page: int = Field(description="Page number, starting at 1")
    quote: str = Field(description="The words on that page that contain the value, copied exactly. One line is enough")


class TextTerm(Quoted):
    value: str


class DateTerm(Quoted):
    value: str = Field(description="YYYY-MM-DD")


class NumberTerm(Quoted):
    value: float


class YesNoTerm(Quoted):
    value: bool


class MeterTerms(Strict):
    meter_number: TextTerm = Field(description="Digits only")
    unit_rate: NumberTerm = Field(description="Pence per kWh")
    standing_charge: NumberTerm = Field(description="Pence per day")


class Terms(Strict):
    contract_number: TextTerm | None
    supplier: TextTerm | None
    fuel: Literal["electricity", "gas"] | None
    start_date: DateTerm | None
    end_date: DateTerm | None
    micro_business: YesNoTerm | None = Field(description="Whether the customer is a micro business")
    notice_days: NumberTerm | None = Field(description="Days of notice before the end date")
    meters: list[MeterTerms]
