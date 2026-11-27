from docx import Document

from docchat.chunking import chunk_pages
from docchat.loaders import Page, find_pdf_headings, load_file, locate_headings


def line(text, size=11, bold=False):
    return {"y": 0, "text": text, "size": size, "bold": bold}


# --- finding headings -------------------------------------------------------

def test_pdf_headings_are_found_by_font_size_and_boldness():
    page = [
        line("Big Title", 20, True),
        line("Body text " * 5),
        line("Section", 14, True),
        line("more body text here"),
        line("Sub heading", 11, True),
    ]
    assert find_pdf_headings([page]) == [
        [("Big Title", 1), ("Section", 2), ("Sub heading", 3)]
    ]

def test_levels_are_shared_across_pages():
    page1 = [line("Title", 20, True), line("body " * 20)]
    page2 = [line("Section", 14, True), line("body " * 20)]
    assert find_pdf_headings([page1, page2]) == [[("Title", 1)], [("Section", 2)]]

def test_bold_sentences_and_small_print_are_not_headings():
    page = [
        line("A bold sentence.", 11, True),
        line("body " * 20),
        line("Page 3 of 9", 8),
    ]
    assert find_pdf_headings([page]) == [[]]

def test_unknown_font_sizes_give_no_headings():
    page = [line("An ordinary sentence of body text", 0), line("Another normal line here", 0)]
    assert find_pdf_headings([page]) == [[]]

def test_a_document_set_entirely_in_bold_gives_no_headings():
    page = [line(f"Bold line number {i}", 11, True) for i in range(25)]
    assert find_pdf_headings([page]) == [[]]

def test_locate_headings_ignores_whitespace_differences():
    text = "Intro\nSome text\nTask  1 –\nSetup\nmore"
    assert locate_headings(text, [("Task 1 – Setup", 2)]) == [
        (text.index("Task"), 2, "Task 1 – Setup")
    ]

def test_locate_headings_skips_titles_missing_from_the_text():
    assert locate_headings("nothing here", [("Ghost", 1)]) == []


# --- loaders record headings ------------------------------------------------

def test_txt_has_no_headings(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("# not a heading in a txt file")
    assert load_file(f)[0].headings == []

def test_markdown_headings_are_recorded(tmp_path):
    f = tmp_path / "a.md"
    text = "# Title\nbody\n## Part two ##\nmore\n"
    f.write_text(text)
    assert load_file(f)[0].headings == [
        (0, 1, "Title"),
        (text.index("## Part"), 2, "Part two"),
    ]

def test_docx_headings_are_recorded(tmp_path):
    f = tmp_path / "a.docx"
    doc = Document()
    doc.add_heading("Task 1", level=1)
    doc.add_paragraph("body")
    doc.add_heading("Setup", level=2)
    doc.save(f)

    page = load_file(f)[0]
    assert [(level, title) for _, level, title in page.headings] == [(1, "Task 1"), (2, "Setup")]
    for offset, _, title in page.headings:
        assert page.text[offset:].startswith(title)


# --- chunks carry their section path ---------------------------------------

def test_chunks_start_with_file_and_section_path():
    text = "Intro\n" + "a" * 600 + "\nSetup\n" + "b" * 600
    page = Page(text, "f.md", 1, headings=[(0, 1, "Intro"), (text.index("Setup"), 2, "Setup")])
    chunks = chunk_pages([page])
    assert chunks[0].text.startswith("[f.md › Intro]\n")
    assert chunks[-1].text.startswith("[f.md › Intro › Setup]\n")

def test_same_level_heading_replaces_the_previous_section():
    text = "A\n" + "x" * 500 + "\nB\n" + "y" * 500
    page = Page(text, "f.md", 1, headings=[(0, 1, "A"), (text.index("B"), 1, "B")])
    assert chunk_pages([page])[-1].text.startswith("[f.md › B]\n")

def test_section_path_carries_over_to_the_next_page():
    page1 = Page("Task 1\nbody", "f.pdf", 1, headings=[(0, 1, "Task 1")])
    page2 = Page("continued text", "f.pdf", 2)
    chunks = chunk_pages([page1, page2])
    assert chunks[1].text.startswith("[f.pdf › Task 1]\n")
    assert chunks[1].page == 2

def test_without_headings_only_the_file_name_is_added():
    assert chunk_pages([Page("hello", "a.txt", 1)])[0].text == "[a.txt]\nhello"

def test_sections_do_not_leak_between_files():
    a = Page("Title\nbody", "a.md", 1, headings=[(0, 1, "Title")])
    b = Page("plain text", "b.md", 1)
    assert chunk_pages([a, b])[1].text.startswith("[b.md]\n")
