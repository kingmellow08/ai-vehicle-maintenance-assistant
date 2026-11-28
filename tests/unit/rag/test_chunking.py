import pytest

from application.rag.chunking import CHARS_PER_TOKEN, chunk_document
from application.rag.config import CHUNK_CONFIGS, ChunkConfig


@pytest.mark.parametrize("name", list(CHUNK_CONFIGS))
def test_every_config_produces_bounded_nonempty_chunks(name, pages, camry_doc):
    cfg = CHUNK_CONFIGS[name]
    chunks = chunk_document(pages, camry_doc, cfg)
    assert chunks
    for c in chunks:
        assert c.text.strip()
        assert len(c.text) <= cfg.max_tokens * CHARS_PER_TOKEN + 200  # small slack for joiners
        assert 1 <= c.page_start <= c.page_end <= 3


def test_chunk_ids_are_unique_and_deterministic(pages, camry_doc):
    a = chunk_document(pages, camry_doc, CHUNK_CONFIGS["fixed-200"])
    b = chunk_document(pages, camry_doc, CHUNK_CONFIGS["fixed-200"])
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
    assert len({c.chunk_id for c in a}) == len(a)


def test_fixed_overlap_repeats_trailing_words(pages, camry_doc):
    cfg = ChunkConfig("t", "fixed", max_tokens=100, overlap_tokens=20)
    chunks = chunk_document(pages, camry_doc, cfg)
    first_tail = chunks[0].text.split()[-5:]
    assert " ".join(first_tail) in chunks[1].text


def test_fixed_without_overlap_does_not_repeat(pages, camry_doc):
    chunks = chunk_document(pages, camry_doc, ChunkConfig("t", "fixed", 100, 0))
    assert chunks[0].text.split()[-1] != chunks[1].text.split()[0]


def test_structure_keeps_table_intact(pages, camry_doc):
    chunks = chunk_document(pages, camry_doc, CHUNK_CONFIGS["structure-500"])
    with_table = [c for c in chunks if "[TABLE]" in c.text]
    assert len(with_table) == 1
    t = with_table[0].text
    assert "With filter" in t and "4.8 qt." in t and "[/TABLE]" in t


def test_structure_tracks_section_heading(pages, camry_doc):
    chunks = chunk_document(pages, camry_doc, CHUNK_CONFIGS["structure-500"])
    assert all(c.section == "8-1. Specifications" for c in chunks)


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        ChunkConfig("bad", "fixed", max_tokens=100, overlap_tokens=100)
    with pytest.raises(ValueError):
        ChunkConfig("bad", "semantic-magic", max_tokens=100)


def test_tiny_fragments_are_merged(camry_doc):
    from application.rag.chunking import MIN_CHUNK_TOKENS
    from application.rag.extract import PageText

    body = " ".join(f"w{i}" for i in range(150))
    pages = [PageText(1, body), PageText(2, "8-1. Specifications"), PageText(3, body)]
    chunks = chunk_document(pages, camry_doc, CHUNK_CONFIGS["structure-500"])
    assert all(c.est_tokens >= MIN_CHUNK_TOKENS for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
