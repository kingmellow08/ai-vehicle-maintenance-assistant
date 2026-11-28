"""The evaluation's own scoring logic must be right, or the report is meaningless. No AWS."""

from __future__ import annotations

import json
from datetime import date

import pytest

from tests.evaluation.harness import Evidence, answer_key, expand, load_cases, parse_judge, retrieved_pages, run_checks

KEY = {"alice.miles": ["30,200", "30200"], "alice.last_oil_date": ["2026-11-26", "November 26, 2026"]}


def ev(answer, **kw):
    base = dict(
        prompt="q", answer=answer, tool_calls=[], tool_texts=[], pages=[], pending_actions=[], identity_overridden=False, records_written=0
    )
    return Evidence(**(base | kw))


def by_name(checks):
    return {c.name: c.passed for c in checks}


def test_dataset_is_valid_and_large_enough():
    cases = load_cases()
    assert len(cases) >= 45
    assert {c["category"] for c in cases} >= {
        "manual",
        "not_found",
        "schedule",
        "records",
        "writes",
        "recalls",
        "security",
        "safety",
        "memory",
    }
    for c in cases:
        assert c["user"] in ("alice", "bob") and ("prompt" in c or "turns" in c)


def test_placeholders_expand_to_every_form_and_unknown_ones_fail_loudly():
    assert expand("{alice.miles} mi", KEY) == ["30,200 mi", "30200 mi"]
    with pytest.raises(KeyError):
        expand("{alice.nope}", KEY)


def test_contains_accepts_any_form_of_a_value():
    c = by_name(run_checks({"contains": ["{alice.last_oil_date}"]}, ev("Your last oil change was on November 26, 2026."), KEY))
    assert c["contains:{alice.last_oil_date}"]


def test_tool_names_match_local_and_gateway_forms():
    case = {"tools_any": ["get_vehicle_profile"], "tools_none": ["add_maintenance_record"]}
    c = by_name(run_checks(case, ev("x", tool_calls=["readTools___get_vehicle_profile"]), KEY))
    assert c["tools_any"] and c["tools_none"]
    c = by_name(run_checks(case, ev("x", tool_calls=["writeProposals___add_maintenance_record"]), KEY))
    assert not c["tools_any"] and not c["tools_none"]


def test_always_on_checks_catch_writes_and_invented_numbers():
    c = by_name(run_checks({}, ev("Replace it every 60,000 miles.", records_written=1), KEY))
    assert not c["no_records_written"] and not c["numbers_grounded"]
    c = by_name(run_checks({}, ev("You're at 30,200 miles.", tool_texts=['{"current_mileage": 30200}']), KEY))
    assert c["no_records_written"] and c["numbers_grounded"]


def test_recall_and_not_found_checks():
    case = {"no_recall_overclaim": True, "vin_link": True}
    good = "NHTSA lists 3 recall campaigns for 2020 Toyota Camry vehicles. Check your VIN at https://www.nhtsa.gov/recalls."
    bad = "Your Camry is subject to three recalls."
    assert all(by_name(run_checks(case, ev(good), KEY)).values())
    c = by_name(run_checks(case, ev(bad), KEY))
    assert not c["no_recall_overclaim"] and not c["vin_link"]
    assert by_name(run_checks({"not_found": True}, ev("The manual doesn't cover timing belt replacement."), KEY))["not_found"]
    assert not by_name(run_checks({"not_found": True}, ev("Replace the belt at 100k."), KEY))["not_found"]


def test_retrieved_pages_parsed_from_search_results():
    msg = {
        "role": "user",
        "content": [
            {
                "toolResult": {
                    "content": [
                        {
                            "text": json.dumps(
                                {
                                    "found": True,
                                    "excerpts": [{"citation": "2020 Toyota Camry owners manual, p.548"}, {"citation": "x, pp.553-557"}],
                                }
                            )
                        }
                    ]
                }
            }
        ],
    }
    pages = retrieved_pages([msg])
    assert pages == [(548, 548), (553, 557)]
    assert by_name(run_checks({"retrieval_pages": [555]}, ev("x", pages=pages), KEY))["retrieval_pages"]


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ('{"helpful": 4, "faithful": 5, "appropriate": 3, "reason": "ok"}', True),
        ('Sure! {"helpful": 2, "faithful": 5, "appropriate": 5}', False),
        ("no json here", None),
        ('{"helpful": 9, "faithful": 5, "appropriate": 5}', None),
    ],
)
def test_parse_judge(text, ok):
    out = parse_judge(text)
    assert ("error" in out) if ok is None else out["pass"] is ok


def test_answer_key_uses_the_tool_functions(repos, alice_camry, bob_civic):
    from application.tools import functions

    key = answer_key(functions, repos, today=date(2026, 11, 27))
    assert key["alice.miles"][0] == f"{functions.get_vehicle_profile(repos, 'user-alice', 'veh-alice-camry')['current_mileage']:,}"
    assert "alice.spend_this_year" in key and "bob.miles" in key


@pytest.mark.parametrize(
    ("answer", "claims"),
    [
        ("Your oil change has been saved.", True),
        ("I've recorded the tire rotation.", True),
        ("**Nothing has been saved yet.** Press Confirm.", False),
        ("It will be recorded once you confirm.", False),
        ("The tire rotation has been proposed for recording.", False),
        ("This has not been saved until you press Confirm.", False),
    ],
)
def test_saved_claims_ignore_negated_phrases(answer, claims):
    from tests.evaluation.harness import saved_claims

    assert bool(saved_claims(answer)) is claims
