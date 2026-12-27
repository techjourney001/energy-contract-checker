"""Text from a PDF file. A page without text is a scan, and is read on this computer with Tesseract."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from threading import Lock

import pypdfium2 as pdfium

from energy_checker import config

# Tesseract starts several threads for each page. With several uploads at once they block each other, and pages take minutes
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
_lock = Lock()          # PDFium is not safe for several threads
OCR_DPI = 200
FEWEST_CHARACTERS = 20  # a scan can still have a stamp or a page number as text


class UnreadableFile(ValueError):
    """The person sees this message."""


@dataclass
class Page:
    text: str
    scanned: bool


def read_pdf(content: bytes) -> list[Page]:
    if len(content) > config.MAX_FILE_BYTES:
        raise UnreadableFile(f"The file is larger than {config.MAX_FILE_BYTES // 1_000_000} MB")
    images = {}
    with _lock:
        try:
            document = pdfium.PdfDocument(content)
        except pdfium.PdfiumError as error:
            raise UnreadableFile("This is not a PDF file, or it has a password") from error
        try:
            if not 0 < len(document) <= config.MAX_PAGES:
                raise UnreadableFile(f"A contract can have 1 to {config.MAX_PAGES} pages")
            pages = []
            for number, page in enumerate(document):
                text = tidy(page.get_textpage().get_text_range())
                if len(text) < FEWEST_CHARACTERS:
                    scale = min(OCR_DPI / 72, 4000 / max(page.get_size()))      # a huge page must not fill the memory
                    images[number] = page.render(scale=scale).to_pil().convert("L")
                pages.append(Page(text, number in images))
        finally:
            document.close()
    for number, image in images.items():
        pages[number].text = tidy(recognise(image))
    if not any(p.text for p in pages):
        raise UnreadableFile("No text was found in this file")
    return pages


def recognise(image) -> str:
    import pytesseract
    try:
        return pytesseract.image_to_string(image, lang="eng", config="--psm 6", timeout=60)
    except pytesseract.TesseractNotFoundError as error:
        raise UnreadableFile("This is a scan. Install Tesseract to read it, or use Docker, which includes it") from error
    except RuntimeError as error:
        raise UnreadableFile("Reading the scan took too long") from error


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\x00", "").replace("’", "'").replace("‘", "'")
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
