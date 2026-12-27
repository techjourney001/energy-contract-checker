"""Hides personal data before a language model sees a contract.

Presidio finds names, email addresses and phone numbers. The patterns below add what a British business contract needs:
addresses, bank details and dates of birth. Each value becomes a code such as [PERSON_1]; the value itself is not kept.
"""
from __future__ import annotations

import re
from functools import lru_cache

from energy_checker import config, meters

POSTCODE = r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}"
PART = r"[A-Z\d][\w'’.-]*(?: [A-Z\d][\w'’.-]*){0,4}"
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
    # Whatever stands before a postcode: parts with capital letters or numbers, separated by commas
    ("ADDRESS", re.compile(rf"(?:{PART},\s){{0,5}}(?:{PART},?\s)?{POSTCODE}\b")),
    ("ADDRESS", re.compile(r"(?i:flat|unit|suite) \d+\w?\b(?=,|\n)")),
    ("ADDRESS", re.compile(rf"\b\d+[A-Za-z]?,? (?i:{STREET})\b")),
    ("BANK", re.compile(r"(?<![\d-])\d{2}[- ]\d{2}[- ]\d{2}(?![\d-])")),
    ("BANK", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("BANK", re.compile(r"(?<![\w.£/-])\d{8}(?![\w/-]|\.\d)")),        # every British account number has 8 digits
    ("BIRTH_DATE", re.compile(r"(?i:birth|born|DOB)[^\d\n]{0,30}(\d{1,2}[ /.-](?:\d{1,2}|[A-Z][a-z]+)[ /.-]\d{2,4})")),
    ("PHONE", re.compile(r"(?<![\d.])(?:(?:\+|00) ?44[ -]?(?:\(0\) ?)?|\(?0)\d(?:[ )-]*\d){8,9}(?!\d)")),
    ("PERSON", re.compile(rf"(?i:{LABELS})[ :]*\n?({NAME})")),
    ("PERSON", re.compile(r"(?m)^(?:Hi|Hello|Dear|Thanks|Regards|Best|Kind regards|Best wishes|Many thanks),?\s([A-Z][\w'’-]+)(?=,|$)")),
    ("PERSON", re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr)\.? (?!or\b)({NAME}|[A-Z][\w'’-]+)")),
]
# Words that a name finder takes for people. With one of the first kind it is never a person; the others may be a surname (Joy Price)
NEVER = re.compile(r"\d|\b(?:ltd|limited|plc|energy|power|gas|electricity|supplier|customer|contract|agreement|meter|direct debit|climate|levy|vat|"
                   r"email|mobile|telephone|sort code|kwh|mpan|mprn|retail|shop)\b", re.I)
CONTRACT_WORDS = set("""
    account accepted address agreed all annual april august bill billing bills business change charge class clause commodity consumer
    contact contacts correspondence daily date day days december details each end ending expiry february fee fixed for from fuel hello
    january july june key large march may micro name no notice notices number october offer november our payment period please price
    prices rate reference registered schedule september signature signed site standing start subject supply term terms thank thanks the
    this to total unit units us we yes you your""".split())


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
    # rowena.castellano@... tells the name of a person, who may be somewhere else in capital letters
    names |= {f"{m[1]} {m[2]}" for page in pages for m in re.finditer(r"\b([A-Za-z-]{2,})[._]([A-Za-z-]{2,})@", page)}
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


def suspects(page: str) -> list[str]:
    """What is still visible and could be personal: words with capital letters and long numbers that a contract does not explain.

    The person who releases the text sees them marked. This list is allowed to be too long; the redaction is not.
    """
    keep = meters.positions(page)
    found = [m[0] for m in re.finditer(r"(?<![\w\[-])\d[\d /-]{4,}\d(?![\w-])", page)
             if len(meters.digits(m[0])) >= 6 and not any(m.start() < e and b < m.end() for b, e in keep) and not re.search(r"[/.]\d{4}$", m[0])]
    for m in re.finditer(r"(?<![\w\[@.-])[A-Z][\w'’-]+(?:[ ][A-Z][\w'’-]+)*(?![\w\]@])", page):
        words = m[0].split()
        starts_line = m.start() == 0 or page[m.start() - 1] == "\n" or page[max(0, m.start() - 2):m.start()] in (". ", ": ")
        alone = page[m.end():m.end() + 1] in ("", "\n", ",") and starts_line
        unknown = [w for w in words if w.lower().strip("'’-") not in CONTRACT_WORDS and not NEVER.search(w)]
        if unknown and not NEVER.search(m[0]) and (len(words) > 1 or not starts_line or alone):
            found.append(m[0])
    return list(dict.fromkeys(found))


def _is_name(text: str) -> bool:
    return not NEVER.search(text) and text.split()[0].lower() not in CONTRACT_WORDS


def _find(page: str) -> list[tuple[int, int, str]]:
    keep = meters.positions(page)
    spans = []
    for kind, pattern in PATTERNS:
        for m in pattern.finditer(page):
            start, end = _shorten(page, m.span(m.lastindex or 0))
            if start < end and (kind != "PERSON" or _is_name(page[start:end])):
                spans.append((start, end, kind))
    kinds = {"PERSON": "PERSON", "EMAIL_ADDRESS": "EMAIL", "PHONE_NUMBER": "PHONE"}
    # The name finder was trained on normal text, so it also gets a copy in which GRACE SUMMERS is Grace Summers
    calm = re.sub(r"\b[A-Z][A-Z'’-]+(?: [A-Z][A-Z'’-]+)+\b", lambda m: m[0].title(), page)
    for r in [r for text in {page, calm} for r in name_finder().analyze(text, language="en", entities=list(kinds))]:
        # A name does not continue on the next line
        start, end = _shorten(page, (r.start, r.start + len(page[r.start:r.end].split("\n")[0])))
        if start < end and (r.entity_type != "PERSON" or _is_name(page[start:end])):
            spans.append((start, end, kinds[r.entity_type]))
    return [s for s in spans if not any(s[0] < e and b < s[1] for b, e in keep)]


def _shorten(page: str, span: tuple[int, int]) -> tuple[int, int]:
    start, end = span
    while start < end and page[start] in " ,\n":
        start += 1
    return start, end


def _repeated(page: str, names: set[str]) -> list[tuple[int, int, str]]:
    """A name that was found once is hidden everywhere: in full also in capital letters, and its parts alone."""
    whole = [m for n in names if len(n.split()) > 1 for m in re.finditer(rf"(?<!\w){r'[ ]+'.join(map(re.escape, n.split()))}(?!\w)", page, re.I)]
    parts = {form for n in names for w in n.split() if len(w) > 1 and w.lower() not in CONTRACT_WORDS and not NEVER.search(w)
             for form in (w[0].upper() + w[1:], w.upper())}
    return [(m.start(), m.end(), "PERSON") for m in whole] + \
        [(m.start(), m.end(), "PERSON") for w in parts for m in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", page)]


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
