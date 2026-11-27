from dataclasses import dataclass


def chunk_spans(text, size=400, overlap=100):
    """Return [(start offset, chunk text)] for overlapping windows over text."""
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    spans = []
    step = size - overlap
    start = 0
    while start < len(text):
        spans.append((start, text[start:start + size]))
        if start + size >= len(text):
            break
        start += step
    return spans


def chunk_text(text, size=400, overlap=100):
    return [piece for _, piece in chunk_spans(text, size, overlap)]


@dataclass
class Chunk:
    text: str
    source: str
    page: int
    distance: float | None = None
    section: str = ""  # full heading path without the file name, e.g. "Task 1 › Setup"


def chunk_pages(pages):
    """Chunk every page, prefixing each chunk with its document and section path.

    The prefix is part of the stored (and embedded) text, so a chunk deep inside
    "Task 1 > Setup" still contains the words "Task 1" for search to match.
    Only the two innermost headings go into the prefix: a document title repeated
    in every chunk would make all chunks look alike. The full path is kept in
    `Chunk.section`, which is what section expansion uses.
    """
    chunks = []
    stacks = {}  # source -> [(level, title)], carried over from page to page
    for page in pages:
        stack = stacks.setdefault(page.source, [])
        headings = sorted(page.headings)
        next_heading = 0
        for start, piece in chunk_spans(page.text):
            while next_heading < len(headings) and headings[next_heading][0] <= start:
                _, level, title = headings[next_heading]
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, title))
                next_heading += 1
            if not piece.strip():
                continue
            titles = [title for _, title in stack]
            path = " › ".join([page.source] + titles[-2:])
            chunks.append(
                Chunk(
                    text=f"[{path}]\n{piece}",
                    source=page.source,
                    page=page.page,
                    section=" › ".join(titles),
                )
            )
    return chunks
