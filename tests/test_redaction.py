"""Uses the real name finder, so the first test takes some seconds."""
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import case, pdf

from energy_checker.reading import UnreadableFile, read_pdf
from energy_checker.redaction import hide, marks, redact


def hidden(text: str, known: tuple[str, ...] = ()) -> str:
    return redact([text], known)[0][0]


@pytest.mark.parametrize("value", [
    "07700 900123", "+44 7700 900123", "+44 (0)7700 900123", "+44.7700.900123", "(01632) 960123", "020 7946 0123",       # phones
    "wei.tan@shop.example", "00-00-28", "00001234", "14 Orchard Lane, Selwick, XQ1 2AB", "SAOIRSE NI BHRIAIN", "Marcus van der Berg",
    "Kiln Farm, Mossgate, XQ1 9EU",
])
def test_personal_data_is_hidden(value):
    text = hidden(f"The contact for this contract is {value}\nUnit rate 28.41 p/kWh")
    assert value not in text and value.split()[-1] not in text and "Unit rate 28.41 p/kWh" in text


@pytest.mark.parametrize("kept", [
    "Meter 9964953933243: 28.51 p/kWh", "Meter 99 6495 3933 243 costs 28.51p", "Gas meter 9991281691 6.14 p/kWh 61.85 p/day",
    "Gas meter 99 9128 1691",
    "Contract period 01.04.2025 - 31.03.2027", "from 1 April 2025 until 31 March 2027", "Agreement number QUO-2025-4137", "Quorvane Energy Ltd",
])
def test_the_terms_stay_readable(kept):
    assert kept in hidden(kept)


def test_the_same_value_has_the_same_code_on_every_page():
    pages, counts = redact(["Dear Rowena Castellano,", "Signed for the customer: ROWENA CASTELLANO", "Rowena agreed. rowena.castellano@shop.example"])
    assert "[PERSON_1]" in pages[0] and "[PERSON_1]" in pages[1] and "owena" not in "".join(pages)
    assert counts["EMAIL"] == 1


def test_a_name_that_is_also_a_word_of_contracts():
    text = hidden("Dear April Winters,\nThe start is 1 April 2025.\nApril, please sign.\napril.winters@shop.example")
    assert "Winters" not in text and "1 April 2025" in text and "April, please" not in text


def test_what_nobody_explains_is_hidden_unless_it_is_a_known_supplier():
    text = "Please ask for Wobbly Thornquist at the gate, reference 123 456 789. Your supplier is Zephyrine Utilities"
    assert "Thornquist" not in hidden(text) and "456" not in hidden(text) and "Zephyrine" not in hidden(text)
    assert "Zephyrine Utilities" in hidden(text, ("Zephyrine Utilities",))


def test_a_person_gets_marks_and_can_hide_more():
    assert marks("Contract number 1\nTinkerbell opens the door") == ["Tinkerbell"]
    pages, count = hide(["Ask jin  park or\nJIN PARK", "jin park"], "Jin Park", 1)
    assert count == 3 and pages == ["Ask [HIDDEN_1] or\n[HIDDEN_1]", "[HIDDEN_1]"]
    assert hide(["(a.b)"], "a.b", 2) == (["([HIDDEN_2])"], 1) and hide(["axb"], "a.b", 2)[1] == 0


def test_a_scanned_contract_is_read_and_hidden():
    pages = read_pdf(pdf("C04"))
    assert all(p.scanned for p in pages)
    text = "\n".join(redact([p.text for p in pages])[0])
    assert all(m["meter_number"] in text and m["unit_rate"] in text for m in case("C04")["terms"]["meters"])
    assert not [i for i in case("C04")["personal"] if i["text"] in text]


def test_several_scans_at_the_same_time():
    """Without a limit on its threads, Tesseract needed more than a minute for this."""
    start = time.perf_counter()
    with ThreadPoolExecutor(3) as pool:
        assert all(p.scanned and p.text for pages in pool.map(read_pdf, map(pdf, ("C04", "C06", "C10"))) for p in pages)
    assert time.perf_counter() - start < 45


def test_other_files_are_refused(monkeypatch):
    with pytest.raises(UnreadableFile):
        read_pdf(b"not a pdf")
    monkeypatch.setattr("energy_checker.config.MAX_PAGES", 1)
    with pytest.raises(UnreadableFile, match="page"):
        read_pdf(pdf("C01"))
