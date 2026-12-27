"""Hides personal data before a language model sees a contract.

1. Presidio finds names, email addresses and phone numbers. The patterns below add what a British business contract needs:
   addresses, bank details and dates of birth.
2. Everything else that the words of a contract do not explain is hidden too. A list of things to hide is never complete, and
   prices, dates and meter numbers do not need the rest.

Each value becomes a code such as [PERSON_1]; the value itself is not kept.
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
    ("BIRTH_DATE", re.compile(r"(?i:birth|born|d\.?o\.?b\.?)[^\d\n]{0,30}(\d{1,2}[ /.-](?:\d{1,2}|[A-Z][a-z]+)[ /.-]\d{2,4})")),
    ("PHONE", re.compile(r"(?<![\d.])(?:(?:\+|00) ?44[ .-]?(?:\(0\) ?)?|\(?0)\d(?:[ ).-]*\d){8,9}(?!\d)")),
    ("PERSON", re.compile(rf"(?i:{LABELS})[ :]*\n?({NAME})")),
    ("PERSON", re.compile(r"(?m)^(?:Hi|Hello|Dear|Thanks|Regards|Best|Kind regards|Best wishes|Many thanks),?\s([A-Z][\w'’-]+)(?=,|$)")),
    ("PERSON", re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr)\.? (?!or\b)({NAME}|[A-Z][\w'’-]+)")),
]
# Words that a name finder takes for people. With one of the first kind it is never a person; the others may be a surname (Joy Price)
NEVER = re.compile(r"\d|\b(?:ltd|limited|plc|energy|power|gas|electricity|supplier|customer|contract|agreement|meter|direct debit|climate|levy|vat|"
                   r"email|mobile|telephone|sort code|kwh|mpan|mprn|retail|shop)\b", re.I)
CONTRACT_WORDS = set("""
    accepted account act address after agreed all amount amounts annual annually any apr april are as at aug august authority because
    before bill billing bills both british business buyer by cancellation ccl change charge class clause commencement commodity
    conditions confirmation consumer contact contacts correspondence credit currency daily data date day days dear debit dec december
    delivery details direct document documents duration during each either end ending england evening expiry faithfully feb february fee
    first fixed for friday from fuel gbp general hello here how if in is it its jan january jul july jun june key kwh large last length
    mar march may metering micro monday monthly mpan mprn mpxn name neither new next night no not notice notices nov november number oct
    october of offer ofgem old ombudsman on only order other our page part payment pence period please point points pounds price prices
    product quantity quarterly rate read readings reads reference regards registered renewal role saturday schedule scotland second
    section seller sep sept september signature signatures signed sincerely single site standard standing start subject subtotal sum
    sunday supplied supply table tax taxes term termination terms thank thanks the they this thursday to total tuesday type uk under
    unit units us valid value variable wales we wednesday weekend what when who with without yearly yes you your yours""".split())


DATE = re.compile(r"(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{4}(?!\d)")
PARTICLES = "ap|van|der|den|de|du|da|la|le|ni|al|bin|of|and|&"
CAPITALS = re.compile(rf"(?<![\w\[@.-])[A-Z][\w'’-]+(?: (?:(?:{PARTICLES}) ){{0,2}}[A-Z][\w'’-]+)*(?![\w\]@])")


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


def redact(pages: list[str], known: tuple[str, ...] = ()) -> tuple[list[str], dict[str, int]]:
    """The pages with codes in place of personal data, and how many different values of each type were hidden.

    known: names of suppliers, which stay visible."""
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
    allowed = {word.lower() for name in known for word in name.split()}
    for n, page in enumerate(result):
        for start, end in reversed(unexplained(page, allowed)):
            page = page[:start] + code("OTHER", page[start:end]) + page[end:]
        result[n] = page
    return result, counts


def hide(pages: list[str], words: str, number: int) -> tuple[list[str], int]:
    """Hides words that a person has marked. Returns how often they were found."""
    pattern = re.compile(r"\s+".join(map(re.escape, words.split())), re.I)
    changed = [pattern.subn(f"[HIDDEN_{number}]", page) for page in pages]
    return [text for text, _ in changed], sum(count for _, count in changed)


def unexplained(page: str, allowed: set[str] = frozenset(), first_words: bool = False) -> list[tuple[int, int]]:
    """Words with capital letters and long numbers that the vocabulary of a contract does not explain.

    A single word at the start of a sentence has a capital letter anyway. It is only listed with first_words, to mark it for a person.
    """
    keep = meters.positions(page) + [m.span() for m in DATE.finditer(page)]
    found = [m.span() for m in re.finditer(r"(?<![\w\[+-])\+?\d(?:[ ./()-]{0,2}\d){5,}(?![\w-])", page)
             if not any(m.start() < e and b < m.end() for b, e in keep) and not re.fullmatch(r"\d+\.\d+", m[0])]
    for m in CAPITALS.finditer(page):
        words = m[0].split()
        unknown = [w for w in words if w.lower().strip("'’-") not in CONTRACT_WORDS | allowed and not w.islower() and not NEVER.search(w)]
        if not unknown or NEVER.search(m[0]):
            continue
        first = m.start() == 0 or page[m.start() - 1] == "\n" or page[max(0, m.start() - 2):m.start()] in (". ", ": ", "- ")
        alone = page[m.end():m.end() + 1] in ("", "\n", ",")
        if len(words) > 1 or not first or alone or first_words:
            found.append(m.span())
    return sorted(found)


def marks(page: str) -> list[str]:
    """What a person should look at before the text is sent: words that could still be a name."""
    return list(dict.fromkeys(page[s:e] for s, e in unexplained(page, first_words=True)))


def _is_name(text: str) -> bool:
    return not NEVER.search(text) and text.split()[0].lower() not in CONTRACT_WORDS


def _find(page: str) -> list[tuple[int, int, str]]:
    keep = meters.positions(page)
    dates = [m.span() for m in DATE.finditer(page)]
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
        if r.entity_type == "PERSON" and (before := re.search(rf"[A-Z][\w'’-]+ (?:(?:{PARTICLES}) )+$", page[:start])):
            start = before.start()
        if start < end and (r.entity_type != "PERSON" or _is_name(page[start:end])):
            spans.append((start, end, kinds[r.entity_type]))
    return [s for s in spans if not any(s[0] < e and b < s[1] for b, e in (keep if s[2] == "BIRTH_DATE" else keep + dates))]


def _shorten(page: str, span: tuple[int, int]) -> tuple[int, int]:
    start, end = span
    while start < end and page[start] in " ,\n":
        start += 1
    return start, end


def _repeated(page: str, names: set[str]) -> list[tuple[int, int, str]]:
    """A name that was found once is hidden everywhere: in full also in capital letters, and its parts alone."""
    whole = [m for n in names if len(n.split()) > 1 for m in re.finditer(rf"(?<!\w){r'[ ]+'.join(map(re.escape, n.split()))}(?!\w)", page, re.I)]
    parts = {form for n in names for w in n.split() if len(w) > 1 and not NEVER.search(w) and w not in PARTICLES.split("|")
             for form in (w[0].upper() + w[1:], w.upper())}
    return [(m.start(), m.end(), "PERSON") for m in whole] + \
        [(m.start(), m.end(), "PERSON") for w in parts for m in re.finditer(rf"(?<!\w)(?<!\d ){re.escape(w)}(?!\w| \d)", page)]  # not 1 April 2025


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
