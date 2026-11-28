from pathlib import Path

import pytest

from application.rag.corpus import SourceDocument, Vehicle
from application.rag.extract import PageText

CAMRY_2020 = Vehicle("toyota-camry-2020", "toyota", "camry", 2020, "us", False)
CAMRY_2023_SYN = Vehicle("toyota-camry-2023-synthetic", "toyota", "camry", 2023, "us", True)
CIVIC_2020 = Vehicle("honda-civic-2020", "honda", "civic", 2020, "us", False)


@pytest.fixture
def camry_doc() -> SourceDocument:
    return SourceDocument(CAMRY_2020, "owners_manual", Path("x.pdf"), "https://example.test/om.pdf", "OM06158U")


@pytest.fixture
def pages() -> list[PageText]:
    body = " ".join(f"word{i}" for i in range(300))
    return [
        PageText(1, "8-1. Specifications\n\n■Oil capacity\n" + body),
        PageText(2, "[TABLE]\n| Engine | With filter | Without filter |\n|---|---|---|\n| 2.5 L | 4.8 qt. | 4.4 qt. |\n[/TABLE]"),
        PageText(3, "■Engine oil selection\nRecommended viscosity: SAE 0W-16\n\n" + body),
    ]
