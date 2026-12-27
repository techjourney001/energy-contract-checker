"""Meter numbers. They look like phone numbers, so the redaction must know them too."""
from __future__ import annotations

import re

WEIGHTS = (3, 5, 7, 13, 17, 19, 23, 29, 31, 37, 41, 43)
# Electricity: 13 digits. Gas: 10 digits, together or in groups. A British phone number starts with 0 or 44, a gas meter does not
ELECTRICITY = re.compile(r"(?<![\d+])\d(?: ?\d){12}(?!\d)")
GAS = re.compile(r"(?<![\d+)])(?<!44 )(?<!44-)(?:[1-9]\d{9}(?!\d)"
                 r"|(?<!\d )(?=(?:\d ?){9}\d(?!\d)(?! \d+(?![.\d])))[1-9]\d{1,3}(?: \d{2,4}){2,4})")


def digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def is_mpan(number: str) -> bool:
    """An electricity meter number: 13 digits, where the last one checks the others."""
    return len(number) == 13 and number.isdigit() and \
        sum(int(d) * w for d, w in zip(number, WEIGHTS, strict=False)) % 11 % 10 == int(number[12])


def positions(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in ELECTRICITY.finditer(text) if is_mpan(digits(m[0]))] + [m.span() for m in GAS.finditer(text)]


def problem(number: str, fuel: str) -> str | None:
    if fuel == "electricity" and not is_mpan(number):
        return f"{number} is not a valid electricity meter number: 13 digits with a check digit"
    if fuel == "gas" and not re.fullmatch(r"\d{6,10}", number):
        return f"{number} is not a valid gas meter number: 6 to 10 digits"
    return None
