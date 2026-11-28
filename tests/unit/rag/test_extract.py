from pathlib import Path

from application.rag.extract import PageText, extract_markdown, remove_boilerplate


def test_markdown_page_markers(tmp_path: Path):
    f = tmp_path / "doc.md"
    f.write_text("<!-- page 1 -->\nintro\n<!-- page 548 -->\nOil: 9.9 qt.\n")
    pages = extract_markdown(f)
    assert [p.page_number for p in pages] == [1, 548]
    assert pages[1].text == "Oil: 9.9 qt."


def test_boilerplate_lines_removed():
    pages = [PageText(i, f"CAMRY_U\n{i}\nunique content {i}") for i in range(1, 11)]
    cleaned = remove_boilerplate(pages)
    assert all("CAMRY_U" not in p.text for p in cleaned)
    assert cleaned[0].text == "unique content 1"


def test_synthetic_decoy_is_labelled():
    text = Path("data/manuals/synthetic/toyota-camry-2023-SYNTHETIC.md").read_text()
    assert "SYNTHETIC TEST DOCUMENT" in text and "NOT A REAL TOYOTA PUBLICATION" in text


def test_table_markdown_tidied():
    from application.rag.extract import _tidy_table

    raw = "|Col1|With filter|Without filter|\n|---|---|---|\n|2.5<br>L engine|4.8 qt.<br>(4.5 L)|4.4 qt.|"
    out = _tidy_table(raw)
    assert "<br>" not in out and "Col1" not in out
    assert "|2.5 L engine|4.8 qt. (4.5 L)|4.4 qt.|" in out
