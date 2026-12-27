"""A very small PDF writer, so the summary builds with no browser and no network.

It writes pages of text, lines and grey boxes in the two standard fonts every
PDF reader has (Helvetica and Helvetica-Bold). The same input gives the same
bytes. Text is kept as plain strings in the file, so a test can read it back.
"""
from __future__ import annotations

LETTER = (612.0, 792.0)  # points

# Character widths in thousandths of the font size, for the characters 32 to 126.
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [278, 278, 584, 584, 584, 556, 1015] + [
    667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611] + [278, 278, 278, 469, 556, 333] + [
    556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500] + [334, 260, 334, 584]
_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [333, 333, 584, 584, 584, 611, 975] + [
    722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611] + [333, 278, 333, 584, 556, 333] + [
    556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500] + [389, 280, 389, 584]
WIDTHS = {"regular": _HELV, "bold": _BOLD}
FONT_NAME = {"regular": "F1", "bold": "F2"}
assert len(_HELV) == len(_BOLD) == 95


_NEAREST = {"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
            "\u00a0": " ", "\u2026": "...", "\u00df": "ss", "\u00e6": "ae", "\u00c6": "AE", "\u00f8": "o", "\u00d8": "O", "\u0142": "l", "\u0141": "L"}


def drawable(text: str) -> str:
    """The text in the letters the two standard fonts have. A letter with an accent becomes its plain letter.
    A letter with no plain form, such as one of another alphabet, becomes a question mark. Plain text stays as it is."""
    if text.isascii() and text.isprintable():
        return text
    import unicodedata

    out = []
    for ch in text:
        if 32 <= ord(ch) <= 126:
            out.append(ch)
        elif ch in _NEAREST:
            out.append(_NEAREST[ch])
        elif ch in "\t\n\r":
            out.append(" ")
        else:
            plain = "".join(c for c in unicodedata.normalize("NFKD", ch) if 32 <= ord(c) <= 126)
            out.append(plain or ("" if unicodedata.category(ch).startswith(("M", "C")) else "?"))
    return "".join(out)


def text_width(text: str, font: str, size: float) -> float:
    table = WIDTHS[font]
    return sum(table[ord(ch) - 32] for ch in drawable(text)) * size / 1000.0


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if text_width(trial, font, size) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Page:
    def __init__(self) -> None:
        self.ops: list[str] = []
        self.sizes: list[float] = []  # every font size used, for the tests

    def text(self, x: float, y: float, text: str, font: str = "regular", size: float = 11) -> None:
        text = drawable(text)  # a letter the fonts do not have is replaced, never refused
        self.sizes.append(size)
        self.ops.append(f"BT /{FONT_NAME[font]} {size:g} Tf {x:.2f} {y:.2f} Td ({_escape(text)}) Tj ET")

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 0.75) -> None:
        self.ops.append(f"{width:g} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def box(self, x: float, y: float, w: float, h: float, grey: float | None = None, border: float | None = 0.75) -> None:
        if grey is not None:
            self.ops.append(f"{grey:g} g {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f 0 g")
        if border:
            self.ops.append(f"{border:g} w {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")


def write_pdf(pages: list[Page], title: str) -> bytes:
    objects: list[bytes] = []

    def add(body: str | bytes) -> int:
        objects.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objects)

    font1 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font2 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    pages_id = len(objects) + 1 + 2 * len(pages)
    page_ids = []
    for p in pages:
        stream = "\n".join(p.ops).encode("latin-1")
        content = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        page_ids.append(add(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {LETTER[0]:g} {LETTER[1]:g}] "
            f"/Resources << /Font << /F1 {font1} 0 R /F2 {font2} 0 R >> >> /Contents {content} 0 R >>"
        ))
    assert add(f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(pages)} >>") == pages_id
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    info = add(f"<< /Title ({_escape(title)}) >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def read_text(pdf: bytes) -> list[list[str]]:
    """The text of each page of a PDF this module wrote, one string for each drawn line."""
    import re

    pages = []
    for stream in re.findall(rb"stream\n(.*?)\nendstream", pdf, flags=re.S):
        lines = []
        for m in re.finditer(rb"\((.*?)(?<!\\)\) Tj", stream, flags=re.S):
            raw = m.group(1).decode("latin-1")
            lines.append(raw.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\"))
        pages.append(lines)
    return pages
