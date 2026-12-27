"""Hides personal data before a language model sees a contract.

Presidio finds names, email addresses and phone numbers. The patterns below add what a British business contract needs:
addresses, bank details and dates of birth. Each value becomes a code such as [PERSON_1]; the value itself is not kept.
"""
from __future__ import annotations

import re
from functools import lru_cache

from energy_checker import config, meters

POSTCODE = r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}"
STREET = (r"(?:street|road|lane|avenue|close|terrace|drive|way|place|court|crescent|gardens?|square|hill|walk|grove|park|row|mews|"
          r"parade|rise|view|yard|wharf|green|kingsway|broadway)")
NAME = r"[A-Z][\w'’-]+(?:[ ](?:[A-Z][\w'’-]+|[a-z]{2,3}(?= [A-Z]))){1,3}"
LABELS = (r"signed for the (?:customer|supplier)|(?:customer|site|billing) contact|account manager|represented by|representative|"
          r"accepted by|in the name of|ask for|yours sincerely,|dear|contact name|signatory")
PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+'-]+ ?@ ?[\w-]+(?:\.[\w-]+)+")),
    # A house number or name and a street, then up to the postcode, also over a line break
    ("ADDRESS", re.compile(rf"(?:(?:(?i:flat|unit|suite) \w+|The [A-Z]\w+(?: [A-Z]\w+)?),?\s)?"
                           rf"(?:\d+[A-Za-z]?,? )?(?:[A-Z][\w'-]+ ){{1,3}}?(?i:{STREET})\b(?:,?\s[^\n:]{{0,50}}?{POSTCODE}\b)?")),
    ("ADDRESS", re.compile(rf"(?:[A-Z][\w'-]+,? ){{0,4}}{POSTCODE}\b")),
    ("ADDRESS", re.compile(r"(?i:flat|unit|suite) \d+\w?\b(?=,|\n)")),
    ("ADDRESS", re.compile(rf"\b\d+[A-Za-z]?,? (?i:{STREET})\b")),
    ("BANK", re.compile(r"(?<![\d-])\d{2}[- ]\d{2}[- ]\d{2}(?![\d-])")),
    ("BANK", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("BANK", re.compile(r"(?i:account|acc|a/c|bank)[^\d\n]{0,25}(?:\[?\w*\]?[^\d\n]{0,5})?(?<!\d)(\d{8})(?!\d)")),
    ("BANK", re.compile(r"\d{2}-\d{2}-\d{2} ?[/,] ?(\d{8})(?!\d)")),
    ("BIRTH_DATE", re.compile(r"(?i:birth|born|DOB)[^\d\n]{0,30}(\d{1,2}[ /.-](?:\d{1,2}|[A-Z][a-z]+)[ /.-]\d{2,4})")),
    ("PHONE", re.compile(r"(?<![\d.])(?:(?:\+|00) ?44[ -]?(?:\(0\) ?)?|\(?0)\d(?:[ )-]*\d){8,9}(?!\d)")),
    ("PERSON", re.compile(rf"(?i:{LABELS})[ :]*\n?({NAME})")),
    ("PERSON", re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr)\.? (?!or\b)({NAME}|[A-Z][\w'’-]+)")),
]
# Words that a name finder takes for people, but that belong to the contract
NOT_A_NAME = re.compile(r"\d|\b(?:ltd|limited|plc|energy|power|gas|electricity|supplier|customer|contract|agreement|meter|direct debit|unit|rate|"
                        r"micro|business|schedule|price|climate|levy|vat|email|mobile|telephone|sort code|supply|site|notice|commodity|fuel)\b", re.I)


@lru_cache(maxsize=1)
def name_finder():
    """Presidio with one local spaCy model. It makes no request to the internet."""
    from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    engine = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": config.NAME_MODEL}]}).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.load_predefined_recognizers(nlp_engine=engine, languages=["en"])
    return AnalyzerEngine(nlp_engine=engine, registry=registry, supported_languages=["en"])


def redact(pages: list[str]) -> tuple[list[str], dict[str, int]]:
    """The pages with codes in place of personal data, and how many different values of each type were hidden."""
    codes: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    def code(kind: str, value: str) -> str:
        key = (kind, re.sub(r"\W", "", value).lower())
        if key not in codes:
            counts[kind] = counts.get(kind, 0) + 1
            codes[key] = f"[{kind}_{counts[kind]}]"
        return codes[key]

    found = [_find(page) for page in pages]
    names = {page[s:e] for page, spans in zip(pages, found, strict=True) for s, e, kind in spans if kind == "PERSON"}
    result = []
    for page, spans in zip(pages, found, strict=True):
        text, position = [], 0
        for start, end, kind in _merge(spans + _repeated(page, names)):
            text += [page[position:start], code(kind, page[start:end])]
            position = end
        result.append("".join(text) + page[position:])
    return result, counts


def hide(pages: list[str], words: str, number: int) -> tuple[list[str], int]:
    """Hides words that a person has marked. Returns how often they were found."""
    pattern = re.compile(r"\s+".join(map(re.escape, words.split())), re.I)
    changed = [pattern.subn(f"[HIDDEN_{number}]", page) for page in pages]
    return [text for text, _ in changed], sum(count for _, count in changed)


def _find(page: str) -> list[tuple[int, int, str]]:
    keep = meters.positions(page)
    spans = [(*_shorten(page, m.span(m.lastindex or 0)), kind) for kind, pattern in PATTERNS for m in pattern.finditer(page)
             if kind != "PERSON" or not NOT_A_NAME.search(m[m.lastindex or 0])]
    kinds = {"PERSON": "PERSON", "EMAIL_ADDRESS": "EMAIL", "PHONE_NUMBER": "PHONE"}
    for r in name_finder().analyze(page, language="en", entities=list(kinds)):
        # A name does not continue on the next line
        start, end = r.start, r.start + len(page[r.start:r.end].split("\n")[0])
        if r.entity_type != "PERSON" or not NOT_A_NAME.search(page[start:end]):
            spans.append((start, end, kinds[r.entity_type]))
    return [s for s in spans if s[0] < s[1] and not any(s[0] < e and b < s[1] for b, e in keep)]


def _shorten(page: str, span: tuple[int, int]) -> tuple[int, int]:
    start, end = span
    while start < end and page[start] in " ,\n":
        start += 1
    return start, end


def _repeated(page: str, names: set[str]) -> list[tuple[int, int, str]]:
    """A name that was found once is hidden everywhere, also the surname alone."""
    words = {n for n in names} | {n.split()[-1] for n in names if len(n.split()) > 1 and len(n.split()[-1]) > 2}
    return [(m.start(), m.end(), "PERSON") for w in words for m in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", page)]


def _merge(spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Joins spans that overlap. The longest one gives the type."""
    merged: list[list] = []
    for start, end, kind in sorted(spans):
        if merged and start < merged[-1][1]:
            last = merged[-1]
            if end - start > last[3]:
                last[2], last[3] = kind, end - start
            last[1] = max(last[1], end)
        else:
            merged.append([start, end, kind, end - start])
    return [(s, e, k) for s, e, k, _ in merged]
