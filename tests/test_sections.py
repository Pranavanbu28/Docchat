from types import SimpleNamespace

from docchat import rag
from docchat.chunking import Chunk, chunk_pages
from docchat.loaders import Page
from docchat.rag import expand_sections, named_section, section_key, short_title
from docchat.store import add_document, get_collection, list_sections, search, section_chunks

SEP = " › "


def sec(*titles):
    return SEP.join(titles)


def lab_collection(tmp_path):
    """Title › Task 1 (3 chunks, one under Setup), Title › Task 2 (2 chunks), plus an intro."""
    col = get_collection(tmp_path)
    T = "Lab 2 – Memory"
    chunks = [
        Chunk("intro text", "lab.pdf", 1, section=sec(T)),
        Chunk("task one part A", "lab.pdf", 2, section=sec(T, "Task 1 – Short-term")),
        Chunk("task one setup", "lab.pdf", 2, section=sec(T, "Task 1 – Short-term", "Setup")),
        Chunk("task one part B", "lab.pdf", 3, section=sec(T, "Task 1 – Short-term")),
        Chunk("task two part A", "lab.pdf", 4, section=sec(T, "Task 2 – Long-term")),
        Chunk("task two part B", "lab.pdf", 4, section=sec(T, "Task 2 – Long-term")),
    ]
    add_document(col, "lab.pdf", b"lab", chunks)
    return col


# --- chunks carry their section ----------------------------------------------

def test_header_has_only_the_two_innermost_titles():
    page = Page("x" * 50, "f.md", 1, headings=[(0, 1, "Doc"), (0, 2, "Task 1"), (0, 3, "Setup")])
    chunk = chunk_pages([page])[0]
    assert chunk.text.startswith("[f.md › Task 1 › Setup]\n")
    assert chunk.section == "Doc › Task 1 › Setup"

def test_chunk_without_headings_has_empty_section():
    assert chunk_pages([Page("hello", "a.txt", 1)])[0].section == ""


# --- store -------------------------------------------------------------------

def test_search_returns_the_stored_section(tmp_path):
    col = lab_collection(tmp_path)
    assert search(col, "task two", k=1)[0].section.startswith("Lab 2 – Memory › Task 2")

def test_section_chunks_include_subsections_in_document_order(tmp_path):
    col = lab_collection(tmp_path)
    got = section_chunks(col, "lab.pdf", sec("Lab 2 – Memory", "Task 1 – Short-term"))
    assert [c.text for c in got] == ["task one part A", "task one setup", "task one part B"]

def test_section_chunks_do_not_match_a_longer_title_prefix(tmp_path):
    col = get_collection(tmp_path)
    add_document(col, "a.md", b"a", [
        Chunk("one", "a.md", 1, section="Task 1"),
        Chunk("ten", "a.md", 1, section="Task 10"),
    ])
    assert [c.text for c in section_chunks(col, "a.md", "Task 1")] == ["one"]

def test_list_sections_skips_chunks_without_one(tmp_path):
    col = lab_collection(tmp_path)
    add_document(col, "b.txt", b"b", [Chunk("plain", "b.txt", 1)])
    assert all(source == "lab.pdf" for source, _ in list_sections(col))


# --- helpers -----------------------------------------------------------------

def test_section_key_keeps_two_levels():
    assert section_key("A › B › C") == "A › B"
    assert section_key("A") == "A"

def test_short_title_is_what_a_person_would_type():
    assert short_title("Task 1 – Short-term memory: surviving") == "task 1"
    assert short_title("Task 4 (optional) – Agent types") == "task 4"
    assert short_title("Setup") == "setup"


# --- expansion ---------------------------------------------------------------

def test_named_section_beats_the_document_title(tmp_path):
    col = lab_collection(tmp_path)
    assert named_section(col, "explain task 1 of lab 2") == (
        "lab.pdf", sec("Lab 2 – Memory", "Task 1 – Short-term"),
    )

def test_task_1_does_not_match_task_10(tmp_path):
    col = get_collection(tmp_path)
    add_document(col, "a.md", b"a", [Chunk("ten", "a.md", 1, section=sec("Doc", "Task 10"))])
    assert named_section(col, "what is task 1?") is None

def test_named_section_returns_the_whole_section(tmp_path):
    col = lab_collection(tmp_path)
    hits = [Chunk("task two part A", "lab.pdf", 4, 0.8, section=sec("Lab 2 – Memory", "Task 2 – Long-term"))]
    got = expand_sections(col, "explain task 1", hits)
    assert [c.text for c in got] == ["task one part A", "task one setup", "task one part B"]

def test_shared_section_among_hits_is_expanded_and_hits_are_kept(tmp_path):
    col = lab_collection(tmp_path)
    T1 = sec("Lab 2 – Memory", "Task 1 – Short-term")
    hits = [
        Chunk("task one part A", "lab.pdf", 2, 0.5, section=T1),
        Chunk("task one part B", "lab.pdf", 3, 0.6, section=T1),
        Chunk("task one setup", "lab.pdf", 2, 0.7, section=T1 + SEP + "Setup"),
        Chunk("intro text", "lab.pdf", 1, 0.9, section="Lab 2 – Memory"),
    ]
    got = expand_sections(col, "how does it remember things?", hits)
    assert [c.text for c in got] == [
        "task one part A", "task one setup", "task one part B", "intro text",
    ]

def test_scattered_hits_are_left_alone(tmp_path):
    col = lab_collection(tmp_path)
    hits = [
        Chunk("intro text", "lab.pdf", 1, 0.5, section="Lab 2 – Memory"),
        Chunk("task two part A", "lab.pdf", 4, 0.6, section=sec("Lab 2 – Memory", "Task 2 – Long-term")),
        Chunk("task one part A", "lab.pdf", 2, 0.7, section=sec("Lab 2 – Memory", "Task 1 – Short-term")),
    ]
    assert expand_sections(col, "how does it remember things?", hits) == hits

def test_documents_without_headings_are_not_touched():
    hits = [Chunk("plain", "a.txt", 1, 0.4)]
    assert expand_sections(None, "anything", hits) is hits

def test_a_huge_section_is_capped(tmp_path):
    col = get_collection(tmp_path)
    many = [Chunk(f"part {i}", "a.md", 1, section=sec("Doc", "Task 1")) for i in range(30)]
    add_document(col, "a.md", b"a", many)
    hits = [Chunk("part 0", "a.md", 1, 0.5, section=sec("Doc", "Task 1"))]
    assert len(expand_sections(col, "explain task 1", hits)) == rag.MAX_SECTION_CHUNKS


# --- end to end through answer() ----------------------------------------------

def test_answer_sends_the_whole_section_to_the_model(tmp_path, monkeypatch):
    col = lab_collection(tmp_path)
    seen = {}

    def fake_chat(**kwargs):
        seen["prompt"] = kwargs["messages"][0]["content"]
        return SimpleNamespace(message=SimpleNamespace(content="ok"))

    monkeypatch.setattr(rag.ollama, "chat", fake_chat)
    monkeypatch.setattr(rag, "MAX_DISTANCE", 99)  # this test is about expansion, not refusal
    text, chunks = rag.answer(col, "explain task 1 of lab 2")
    assert text == "ok"
    for part in ("task one part A", "task one setup", "task one part B"):
        assert part in seen["prompt"]
    assert "task two" not in seen["prompt"]
