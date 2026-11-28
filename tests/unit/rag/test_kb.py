import json

from application.rag.kb import kb_filter, s3_key, sidecar, to_hit
from tests.unit.rag.conftest import CAMRY_2020, CAMRY_2023_SYN


def test_sidecar_shape_and_size(camry_doc):
    md = sidecar(camry_doc)
    attrs = md["metadataAttributes"]
    assert attrs["make"] == "toyota" and attrs["model_year"] == 2020 and attrs["is_synthetic"] == "false"
    assert len(json.dumps(md).encode()) < 1024  # S3 Vectors KB limit: 1 KB custom metadata per vector


def test_s3_key_under_kb_prefix(camry_doc):
    assert s3_key(camry_doc) == "manuals/toyota-camry-2020/owners_manual.pdf"


def test_kb_filter_matches_trusted_vehicle():
    f = kb_filter(CAMRY_2020)
    assert {"equals": {"key": "model_year", "value": 2020}} in f["andAll"]
    assert {"equals": {"key": "is_synthetic", "value": "false"}} in f["andAll"]
    assert {"equals": {"key": "is_synthetic", "value": "false"}} not in kb_filter(CAMRY_2023_SYN)["andAll"]


def test_retrieve_result_maps_to_hit():
    r = {
        "score": 0.71,
        "content": {"text": "Oil: 4.8 qt."},
        "metadata": {
            "make": "toyota",
            "model": "camry",
            "model_year": 2020.0,
            "doc_type": "owners_manual",
            "is_synthetic": "false",
            "x-amz-bedrock-kb-document-page-number": 548.0,
            "x-amz-bedrock-kb-chunk-id": "abc",
            "source_url": "https://x",
        },
    }
    h = to_hit(r)
    assert abs(h.distance - 0.29) < 1e-9 and h.metadata["page_start"] == 548 and h.metadata["model_year"] == 2020
    assert h.citation == "2020 Toyota Camry owners manual, p.548"
