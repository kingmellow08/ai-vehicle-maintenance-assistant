# 0013 — Table-aware PDF extraction with PyMuPDF

- Status: Accepted (2026-11-26)
- Date: 2026-11-26

## Context
Spec values in the manuals sit in vector-drawn tables. On 2020 Camry p.548, plain extraction (pypdf, or PyMuPDF `get_text`) keeps the numbers but loses the structure:
`With filter Without filter … 2.5 L … 4.8 qt. … 4.4 qt.` An LLM can easily attach 4.4 qt to "with filter".
PyMuPDF `find_tables()` recovers the grid: `| 2.5 L 4-cylinder | 4.8 qt. | 4.4 qt. |` under `| | With filter | Without filter |`.

## Decision
Use PyMuPDF: text blocks outside table regions, plus each detected table rendered as Markdown between `[TABLE]…[/TABLE]`. The structure-aware chunker never splits a table unless the table alone exceeds the chunk size. Repeating short lines (running headers such as `CAMRY_U`, page numbers) are removed if they appear on ≥ 30% of pages. Results are cached by file hash (`data/cache/`, gitignored) because table detection is slow.

## Alternatives
- **pypdf** (BSD): equivalent plain text, no table structure.
- **Amazon Textract or Bedrock Data Automation:** better layout and table understanding for scanned documents, at a per-page cost. Our PDFs are digital, not scans.
- **Bedrock KB advanced parsing (foundation-model parser):** evaluated in Phase 2b.

## Consequences
- PyMuPDF is **AGPL-3.0**. That's fine for a learning project; a closed-source commercial deployment would need a licence or a switch of extractor.
- Extraction of the 1,361 pages takes about 5 minutes uncached and about 1 second cached. Found 261 tables (Camry OM 159, W&M 4, Civic 98).
