import json

from application.agent.citations import sources_footer


def msg(payload: dict) -> dict:
    return {"role": "user", "content": [{"toolResult": {"content": [{"text": json.dumps(payload)}]}}]}


SEARCH = {
    "found": True,
    "excerpts": [
        {"id": 1, "citation": "2020 Toyota Camry owners manual, p.548", "source_url": "https://example.test/om.pdf", "text": "..."},
        {"id": 2, "citation": "2020 Toyota Camry owners manual, p.549", "source_url": "", "text": "..."},
    ],
}
SCHEDULE = {"schedule_available": True, "found": True, "citation": "2020 Toyota Camry Warranty & Maintenance Guide, p.42", "items": []}


def test_lists_only_the_excerpts_the_answer_marked():
    out = sources_footer("It takes 4.8 qt [1].", [msg(SEARCH)])
    assert "[1] 2020 Toyota Camry owners manual, p.548 — https://example.test/om.pdf" in out and "p.549" not in out


def test_unmarked_answer_lists_everything_it_was_given():
    out = sources_footer("It takes 4.8 qt.", [msg(SEARCH)])
    assert "p.548" in out and "p.549" in out


def test_schedule_citation_always_shown():
    out = sources_footer("Due at 30,000 miles: cabin air filter.", [msg(SCHEDULE)])
    assert "Warranty & Maintenance Guide, p.42" in out


def test_no_sources_no_footer():
    assert sources_footer("Your mileage is 30,200.", [msg({"current_mileage": 30200})]) == ""
    assert sources_footer("Not in the manual.", [msg({"found": False, "message": "no docs"})]) == ""


def test_marker_without_matching_excerpt_is_not_invented():
    assert "[7]" not in sources_footer("See [7].", [msg(SEARCH)])
