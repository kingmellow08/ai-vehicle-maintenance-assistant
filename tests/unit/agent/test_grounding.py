from application.agent.grounding import numeric_claims, unsupported_numbers

BOB_TOOL = (
    '{"schedule_available": false, "guidance": "Maintenance Minder ... Do not estimate intervals.",'
    ' "citation": "p.549-553", "current_mileage": 41000}'
)


def test_invented_intervals_are_flagged():
    answer = "Oil change typically every 7,500–10,000 mi; rotate tires every 5,000 miles; filters every 2 years."
    assert unsupported_numbers(answer, [BOB_TOOL, "What should I do next?"]) == ["7500", "10000", "5000", "2"]


def test_values_from_tools_or_user_are_supported():
    tool = '{"due_soon":[{"at_miles":30000,"or_months":36,"miles_remaining":500,"citation":"p.42"}],"totals":{"USD":"214.00"}}'
    answer = "Due at 30,000 miles (or 36 months), 500 miles from now. You spent $214.00 this year. Recorded at 30,100 mi."
    assert unsupported_numbers(answer, [tool, "Record an oil change at 30,100 miles"]) == []


def test_money_and_units_detected():
    assert set(numeric_claims("Costs about $1,234.50 or 99 USD; 4.8 qt; 35 psi; 20%")) == {"1,234.50", "99", "4.8", "35", "20"}


def test_plain_numbers_without_units_are_not_claims():
    assert numeric_claims("Code B means service; see page 552 and step 3.") == []


def test_recall_overclaims_detected():
    from application.agent.grounding import recall_overclaims

    assert recall_overclaims("Your 2020 Toyota Camry is subject to three safety recalls:")
    assert recall_overclaims("Your car has an open recall for the fuel pump.")
    assert recall_overclaims("Your 2020 Honda Civic is subject to five NHTSA recall campaigns.")
    assert not recall_overclaims("NHTSA lists 3 recall campaigns for 2020 Toyota Camry vehicles; check your VIN.")
    assert not recall_overclaims("These may or may not apply to your car. Check your VIN at nhtsa.gov/recalls.")


def test_spelled_out_numbers_in_sources_count_as_evidence():
    from application.agent.grounding import unsupported_numbers

    src = ['{"notes": ["Repeated trips of less than five miles in temperatures below 32°F / 0°C"]}']
    assert unsupported_numbers("Short trips (<5 miles) need more frequent oil changes.", src) == []
    assert unsupported_numbers("Short trips (<6 miles) need more frequent oil changes.", src) == ["6"]


def test_conditional_recall_phrasing_is_not_an_overclaim():
    from application.agent.grounding import recall_overclaims

    assert recall_overclaims("To determine if your 2020 Toyota Camry is affected by the fuel pump recall, check your VIN.") == []
    assert recall_overclaims("Check your VIN to see whether your vehicle is included in any of these recalls.") == []
    assert recall_overclaims("Your Camry is affected by the fuel pump recall.") != []


def test_manual_citation_without_search_is_flagged():
    from application.agent.grounding import unbacked_manual_claims

    assert unbacked_manual_claims("Your manual states it can overheat [1].", tool_texts := []) != []
    assert unbacked_manual_claims("Stop safely and call a technician.", tool_texts) == []
    found = ['{"found": true, "excerpts": [{"id": 1, "citation": "x, p.1"}]}']
    assert unbacked_manual_claims("Your manual states it can overheat [1].", found) == []


def test_time_units_are_checked():
    from application.agent.grounding import unsupported_numbers

    assert unsupported_numbers("Let the engine cool for 30-45 minutes.", ['{"text": "Stop the engine."}']) == ["30", "45"]


def test_stalled_answers_detected():
    from application.agent.grounding import stalled

    assert stalled("The search didn't find it. I'll look again for the exact guidance.\n\n**Sources**\n- x, p.1")
    assert stalled("Let me try a more focused query.")
    assert not stalled("Stop safely and contact a qualified technician [1].")


def test_schedule_citation_counts_as_evidence():
    from application.agent.grounding import unbacked_manual_claims

    sched = ['{"found": true, "citation": "2020 Toyota Camry Warranty & Maintenance Guide, p.44", "items": []}']
    assert unbacked_manual_claims("At 45,000 miles: rotate tires [1].", sched) == []


def test_thinking_tags_removed():
    from application.agent.grounding import strip_thinking

    assert strip_thinking("<thinking>plan the answer</thinking>You spent $671.40.") == "You spent $671.40."
    assert strip_thinking("<thinking>unterminated reasoning") == ""
