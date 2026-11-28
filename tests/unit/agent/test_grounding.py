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
