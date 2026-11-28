from application.rag.retrieval import Hit, guard, vehicle_filter
from tests.unit.rag.conftest import CAMRY_2020, CAMRY_2023_SYN, CIVIC_2020


def _hit(vehicle, distance, page=10):
    return Hit(
        f"k-{vehicle.vehicle_id}-{distance}",
        distance,
        {
            "make": vehicle.make,
            "model": vehicle.model,
            "model_year": vehicle.model_year,
            "doc_type": "owners_manual",
            "page_start": page,
            "page_end": page,
            "text": "t",
            "is_synthetic": vehicle.is_synthetic,
        },
    )


def test_filter_pins_make_model_year_and_excludes_synthetic():
    f = vehicle_filter(CAMRY_2020)
    assert f == {
        "$and": [
            {"make": {"$eq": "toyota"}},
            {"model": {"$eq": "camry"}},
            {"model_year": {"$eq": 2020}},
            {"is_synthetic": {"$eq": False}},
        ]
    }


def test_filter_for_synthetic_vehicle_does_not_exclude_itself():
    assert {"is_synthetic": {"$eq": False}} not in vehicle_filter(CAMRY_2023_SYN)["$and"]


def test_guard_drops_wrong_year_same_model():
    res = guard([_hit(CAMRY_2023_SYN, 0.1), _hit(CAMRY_2020, 0.2)], CAMRY_2020, max_distance=0.6)
    assert [h.metadata["model_year"] for h in res.kept] == [2020]
    assert "wrong vehicle" in res.dropped[0][1]


def test_guard_drops_other_make():
    res = guard([_hit(CIVIC_2020, 0.05)], CAMRY_2020, 0.6)
    assert not res.found


def test_guard_applies_distance_threshold():
    res = guard([_hit(CAMRY_2020, 0.59), _hit(CAMRY_2020, 0.61)], CAMRY_2020, 0.6)
    assert len(res.kept) == 1 and "threshold" in res.dropped[0][1]


def test_citation_format():
    h = _hit(CAMRY_2020, 0.1, page=548)
    assert h.citation == "2020 Toyota Camry owners manual, p.548"
    assert abs(h.similarity - 0.9) < 1e-9
