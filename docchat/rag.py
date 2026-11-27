import re
from collections import Counter

import ollama
from docchat.store import list_sections, search, section_chunks

MODEL = "llama3.2:3b"
NO_ANSWER = "I couldn't find that in the uploaded documents."
# Chroma's default metric is squared L2. relevant questions had a
# best distance of 0.38-1.11 and off-topic ones 1.82-2.08.
MAX_DISTANCE = 1.5

# A "section" for expansion is the first SECTION_DEPTH headings of a chunk's path
# (document title › Task 1), so its subsections (Setup, What to build) come along.
SECTION_DEPTH = 2
MAX_SECTION_CHUNKS = 12
# Without a named section, expand the one that most of the top hits share.
VOTE_MIN = 3


def section_key(section):
    return " › ".join(section.split(" › ")[:SECTION_DEPTH])


def short_title(title):
    """'Task 4 (optional) – Agent types' -> 'task 4': the part a person would type."""
    label = re.split(r"\s[–—-]\s|:", title, maxsplit=1)[0]
    return re.sub(r"\s*\(.*?\)", "", label).strip().lower()


def named_section(collection, question):
    """The (source, section) whose short title appears in the question, if any.

    "explain task 1 of lab 2" names "Task 1". Deeper sections beat shallower ones,
    so the document title ("Lab 2") does not win over "Task 1".
    """
    q = " ".join(question.lower().split())
    best = None
    for source, key in {(s, section_key(sec)) for s, sec in list_sections(collection)}:
        parts = key.split(" › ")
        label = short_title(parts[-1])
        if len(label) < 3 or not re.search(rf"\b{re.escape(label)}\b", q):
            continue
        rank = (len(parts), len(label))
        if best is None or rank > best[0]:
            best = (rank, source, key)
    return (best[1], best[2]) if best else None


def expand_sections(collection, question, hits):
    """Swap a few matching chunks for the whole section they belong to."""
    if not any(c.section for c in hits):
        return hits  # documents without headings: nothing to expand
    target = named_section(collection, question)
    named = target is not None
    if not named:
        votes = Counter((c.source, section_key(c.section)) for c in hits if c.section)
        top, count = votes.most_common(1)[0]
        if count < VOTE_MIN:
            return hits
        target = top
    whole = section_chunks(collection, *target)[:MAX_SECTION_CHUNKS]
    if named:
        return whole
    seen = {c.text for c in whole}
    return whole + [c for c in hits if c.text not in seen]


def build_prompt(question, chunks):
    context = "\n\n".join(f"[{c.source}, p. {c.page}]\n{c.text}" for c in chunks)
    return (
        "You answer questions using ONLY the context below. "
        f"If the context does not contain the answer, reply exactly: {NO_ANSWER} "
        "Cite sources like [file, p. N].\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {question}"
    )

def answer(collection, question, k=4):
    chunks = search(collection, question, k)
    if not chunks or (chunks[0].distance is not None and chunks[0].distance > MAX_DISTANCE):
        return NO_ANSWER, []
    chunks = expand_sections(collection, question, chunks)
    response = ollama.chat(
        model=MODEL,
        messages=[{"role": "user", "content": build_prompt(question, chunks)}],
        # A whole section is ~12 chunks; the default context window may cut it off.
        options={"num_ctx": 4096}, 
    )
    return response.message.content, chunks
