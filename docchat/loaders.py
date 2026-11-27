import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from pypdf import PdfReader


@dataclass
class Page:
    text: str
    source: str
    page: int
    # (offset in text, level, title); level 1 is the top-level heading
    headings: list = field(default_factory=list)


def pdf_lines(pdf_page):
    """Return the lines of a PDF page as dicts: text, size, bold."""
    fragments = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            y = round(tm[5] * (cm[3] or 1) + cm[5])
            font = str((font_dict or {}).get("/BaseFont", "")).lower()
            fragments.append((y, font_size or 0, "bold" in font, text))

    pdf_page.extract_text(visitor_text=visit)

    lines = []
    for y, size, bold, text in fragments:
        if lines and lines[-1]["y"] == y:
            line = lines[-1]
            line["text"] += text
            line["size"] = max(line["size"], size)
            line["bold"] = line["bold"] and bold
        else:
            lines.append({"y": y, "text": text, "size": size, "bold": bold})
    for line in lines:
        line["text"] = " ".join(line["text"].split())
    return lines


def find_pdf_headings(pages_lines):
    """Pick the heading lines of every page, as [(title, level)] per page.

    A heading is a line set in a larger font than the body text, or a short
    line that is entirely bold. Levels come from the whole document, so that
    the largest heading font is level 1 on every page.
    """
    weights = Counter()
    for lines in pages_lines:
        for line in lines:
            weights[round(line["size"], 1)] += len(line["text"])
    body = weights.most_common(1)[0][0] if weights else 0

    def kind(line):
        text = line["text"]
        if len(text) < 3 or len(text) > 100 or text[-1] in ".,;":
            return None
        if body > 0 and line["size"] >= body * 1.15:
            return round(line["size"], 1)
        if line["bold"] and len(text.split()) <= 12:
            return body
        return None

    big_sizes = sorted(
        {kind(l) for lines in pages_lines for l in lines if kind(l) and kind(l) > body},
        reverse=True,
    )
    bold_level = len(big_sizes) + 1

    result = []
    for lines in pages_lines:
        headings = []
        for line in lines:
            size = kind(line)
            if size is None:
                continue
            level = big_sizes.index(size) + 1 if size in big_sizes else bold_level
            headings.append((line["text"], level))
        result.append(headings)

    # In a real document most lines are body text. If most lines look like
    # headings (say, everything is set in bold), the font signal is unusable.
    total_lines = sum(len(lines) for lines in pages_lines)
    if total_lines >= 20 and sum(len(h) for h in result) > 0.3 * total_lines:
        return [[] for _ in pages_lines]
    return result


def locate_headings(text, headings):
    """Find each (title, level) in the page text, in order. Returns (offset, level, title)."""
    located = []
    pos = 0
    for title, level in headings:
        pattern = r"\s+".join(re.escape(word) for word in title.split())
        match = re.compile(pattern).search(text, pos)
        if match:
            located.append((match.start(), level, title))
            pos = match.end()
    return located


def load_file(path):
    p = Path(path)
    extension = p.suffix.lower()
    if extension == ".txt":
        return [Page(text=p.read_text(encoding="utf-8"), source=p.name, page=1)]
    elif extension == ".md":
        text = p.read_text(encoding="utf-8")
        headings = [
            (m.start(), len(m.group(1)), m.group(2))
            for m in re.finditer(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", text, re.M)
        ]
        return [Page(text=text, source=p.name, page=1, headings=headings)]
    elif extension == ".pdf":
        reader = PdfReader(p)
        texts = [pdf_page.extract_text() for pdf_page in reader.pages]
        try:
            found = find_pdf_headings([pdf_lines(pdf_page) for pdf_page in reader.pages])
        except Exception:
            # Headings are a bonus: a PDF we can't analyse still loads as plain text.
            found = [[] for _ in reader.pages]
        return [
            Page(
                text=text,
                source=p.name,
                page=page_number,
                headings=locate_headings(text, page_headings),
            )
            for page_number, (text, page_headings) in enumerate(zip(texts, found), start=1)
        ]
    elif extension == ".docx":
        doc = Document(p)
        headings = []
        offset = 0
        for paragraph in doc.paragraphs:
            style = paragraph.style.name if paragraph.style is not None else ""
            level = None
            if style == "Title":
                level = 1
            elif style.startswith("Heading ") and style[8:].isdigit():
                level = int(style[8:])
            if level and paragraph.text.strip():
                headings.append((offset, level, paragraph.text.strip()))
            offset += len(paragraph.text) + 1
        text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
        return [Page(text=text, source=p.name, page=1, headings=headings)]

    raise ValueError(f"Invalid extension provided: {extension}")
