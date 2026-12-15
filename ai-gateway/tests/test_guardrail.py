"""The number guardrail: each statement against its cited activities plus the project-level summary."""
import pytest

from app import checks, guardrail
from tests.review_case import case

PROJECT = {"version": 3, "activity_id": None}


def _setup():
    project, compare, old, new = case()
    cs = checks.run_checks(compare, old, new)
    summary = checks.project_summary(project, compare, old, new, 2, 3)
    return summary, cs, {2: checks.by_id(old), 3: checks.by_id(new)}


def check(text, sources):
    summary, cs, acts = _setup()
    return guardrail.check_letter([{"section": "x", "text": text, "sources": sources}], summary, cs, acts)


def failures(result):
    return [(f["text"], f["reason"]) for f in result["failures"]]


# ---------------------------------------------------------------- pass

@pytest.mark.parametrize("text,sources", [
    ("The project finish moved 14 days later, from 2011-03-22 to 2011-04-05.", [PROJECT]),
    ("The finish moved from 22 March 2011 to 5 April 2011, fourteen days later.", [PROJECT]),
    ("The finish is now April 5, 2011 (data date 2010-06-27), compared with version 2.", [PROJECT]),
    ("A100 Form work for walls: original duration reduced from 56 hours to 40 hours, 16 hours shorter "
     "(2 working days).", [{"version": 3, "activity_id": "A100"}]),
    ("A100's duration was reduced by 16 hours.", [{"version": 3, "activity_id": "A100"}]),
    ("The link from A100 to A110 changed from SS with 16 hours lag to FS with 8 hours lag.",
     [{"version": 3, "activity_id": "A100"}, {"version": 3, "activity_id": "A110"}]),
    ("A110 now has a total float of -24 hours.", [{"version": 3, "activity_id": "A110"}]),
    ("A110 now has negative total float of 24 hours.", [{"version": 3, "activity_id": "A110"}]),
    ("3 activities now have negative float, 2 of them new.", [PROJECT]),
    ("Activity A120 was removed.", [{"version": 2, "activity_id": "A120"}]),
    ("Insufficient data.", [PROJECT]),
])
def test_right_values_pass(text, sources):
    result = check(text, sources)
    assert result["passed"], failures(result)


# ---------------------------------------------------------------- fail

def test_wrong_number_fails():
    r = check("A100's original duration was reduced from 56 hours to 36 hours.", [{"version": 3, "activity_id": "A100"}])
    assert not r["passed"]
    assert failures(r) == [("36", "number not in the cited data")]


def test_right_number_on_the_wrong_activity_fails():
    ok = check("A100 was shortened by 16 hours.", [{"version": 3, "activity_id": "A100"}])
    wrong = check("A130 was shortened by 16 hours.", [{"version": 3, "activity_id": "A130"}])
    assert ok["passed"]
    assert failures(wrong) == [("shortened by 16", "change not in the cited data")]


@pytest.mark.parametrize("text", [
    "The project finish moved 2 days later.",       # 2 is a version number and a count, not a change
    "The project finish moved 3 days later.",
    "A100 was shortened by 56 hours.",              # 56 is A100's old duration, not the change
])
def test_a_change_must_match_a_difference_not_any_value(text):
    r = check(text, [PROJECT, {"version": 3, "activity_id": "A100"}])
    assert not r["passed"]
    assert [f["reason"] for f in r["failures"]] == ["change not in the cited data"]


def test_unknown_activity_id_fails():
    r = check("A999 was added to the programme.", [{"version": 3, "activity_id": "A170"}])
    assert failures(r) == [("A999", "unknown activity ID (in neither version)")]


def test_known_id_that_is_not_cited_fails():
    r = check("A170 was added before A100.", [{"version": 3, "activity_id": "A100"}])
    assert failures(r) == [("A170", "activity ID mentioned but not cited")]


def test_citing_an_activity_in_neither_version_fails():
    r = check("This was added.", [{"version": 3, "activity_id": "A555"}])
    assert failures(r) == [("A555", "cited activity is in neither version")]


def test_citing_a_version_that_was_not_compared_fails():
    r = check("The finish moved.", [{"version": 1, "activity_id": None}])
    assert failures(r) == [("1", "cited version 1 is not one of the compared versions")]


@pytest.mark.parametrize("text,bad", [
    ("The finish moved to 2011-04-06.", "2011-04-06"),
    ("The finish moved to 6 April 2011.", "6 April 2011"),
    ("The finish moved fifteen days later.", "fifteen days later"),
    ("The finish moved 14 days earlier.", "14 days earlier"),   # data: +14, the text says -14
    ("The finish moved 15 days later.", "15 days later"),
    ("Finish at 17:00 on 2011-04-05.", "17:00"),
    ("The finish moved in June 2012.", "June 2012"),
])
def test_wrong_dates_words_and_signs_fail(text, bad):
    r = check(text, [PROJECT])
    assert not r["passed"]
    assert [f[0] for f in failures(r)] == [bad]


# ---------------------------------------------------------------- unverified

def test_statement_without_sources_is_unverified_but_passes_if_numbers_are_project_level():
    r = check("The current version has 7 activities.", [])
    assert r["passed"]
    assert r["statements_unverified"] == 1 and r["statements"][0]["unverified"] is True


def test_statement_without_sources_still_fails_on_a_wrong_number():
    r = check("The current version has 8 activities.", [])
    assert not r["passed"] and r["statements"][0]["unverified"] is True


def test_activity_numbers_need_a_citation():
    # 104 is A110's previous float; without citing A110 it isn't allowed.
    assert not check("Float fell from 104 hours.", [PROJECT])["passed"]
    assert check("Float fell from 104 hours.", [{"version": 2, "activity_id": "A110"}])["passed"]


# ---------------------------------------------------------------- MS Project and rounding

def _msp(text, sources):
    acts = {2: {"43": {"activity_id": "43", "task_id": 41, "name": "Lift manufacture and delivery",
                       "original_duration_hours": 320.0}},
            3: {"43": {"activity_id": "43", "task_id": 41, "name": "Lift manufacture and delivery",
                       "original_duration_hours": 344.0}}}
    return guardrail.check_letter([{"section": "x", "text": text, "sources": sources}],
                                  {"previous_version": 2, "current_version": 3}, [], acts)


def test_ms_project_task_id_and_unique_id_are_checked_as_numbers():
    src = [{"version": 3, "activity_id": "43"}]
    assert _msp("Task 41 (Unique ID 43) now takes 344 hours.", src)["passed"]
    r = _msp("Task 40 now takes 344 hours.", src)
    assert failures(r) == [("40", "number not in the cited data")]


def test_fewer_decimals_match_when_rounded_half_up():
    def run(text):
        return guardrail.check_letter([{"section": "x", "text": text, "sources": []}],
                                      {"overall_percent": 47.15}, [], {})["passed"]
    assert run("Progress is 47.2%.") and run("Progress is 47.15%.")
    assert not run("Progress is 47.1%.")


def test_years_must_belong_to_an_allowed_date():
    assert check("The programme runs into 2011.", [PROJECT])["passed"]
    assert not check("The programme runs into 2013.", [PROJECT])["passed"]


# ---------------------------------------------------------------- planner_edits values (step 3)

A130 = {"version": 3, "activity_id": "A130"}
A140 = {"version": 3, "activity_id": "A140"}


@pytest.mark.parametrize("text,sources", [
    ("The remaining duration of A130 was changed from 40 hours to 32 hours, reduced by 8 hours "
     "(1 working day).", [A130]),
    ("The actual start of A140 moved from 2010-06-21 to 2010-06-22, 1 day later.", [A140]),
    ("4 activities were edited by the planner; 2 had their remaining duration changed.", [PROJECT]),
])
def test_planner_edit_values_pass_on_the_cited_activity(text, sources):
    result = check(text, sources)
    assert result["passed"], failures(result)


def test_planner_edit_value_on_the_wrong_activity_fails():
    result = check("The remaining duration of A140 was changed from 40 hours to 32 hours.", [A140])
    assert ("32", "number not in the cited data") in failures(result)


def test_planner_edit_wrong_direction_fails():
    result = check("The actual start of A140 moved 1 day earlier.", [A140])
    assert failures(result) == [("1 day earlier", "change not in the cited data")]


# ---------------------------------------------------------------- the assistant's answers (step 4)

DATA = [{"activities": [{"activity_id": "A1050", "original_duration_hours": 160.0, "finish": "2011-04-05T16:00:00"}],
         "not_found_activity_ids": ["A1081"]},
        {"summary": {"project_finish_difference_calendar_days": 14, "current_activity_count": 92}}]


def test_answer_passes_on_values_from_any_tool_result():
    r = guardrail.check_answer("A1050 lasts 160 hours and finishes 2011-04-05; the finish moved 14 days later. "
                               "92 activities. A1081 is not in this version.", DATA)
    assert r["passed"], r["failures"]


def test_answer_fails_on_values_not_in_the_tool_results():
    r = guardrail.check_answer("A1050 lasts 150 hours; A2000 and XY-0123 are late; finish 2011-04-06.", DATA)
    assert [(f["text"], f["reason"]) for f in r["failures"]] == [
        ("2011-04-06", "date not in the cited data"), ("A2000", "activity ID not in the tool results"),
        ("XY-0123", "activity ID not in the tool results"), ("150", "number not in the cited data")]


def test_answer_typed_values_are_allowed_only_when_given():
    text = "Please resubmit by 2027-01-15, within 21 days."
    assert guardrail.check_answer(text, DATA)["passed"] is False
    assert guardrail.check_answer(text, DATA, typed="resubmit 15 January 2027, 21 days")["passed"] is True


def test_answer_sources_must_be_in_the_data_and_the_project():
    r = guardrail.check_answer("See below.", DATA, sources=[{"version": 2, "activity_id": "A1050"},
                                                             {"version": 5, "activity_id": "A3000"}], versions={1, 2})
    assert [(f["text"], f["reason"]) for f in r["failures"]] == [
        ("5", "cited version is not a version of this project"),
        ("A3000", "cited activity is not in the tool results")]


def test_malay_month_names_are_dates():
    assert guardrail.check_answer("Tarikh siap ialah 5 April 2011.", DATA)["passed"] is True
    r = guardrail.check_answer("Tarikh siap ialah 5 Ogos 2011.", DATA)
    assert [f["reason"] for f in r["failures"]] == ["date not in the cited data"]


@pytest.mark.parametrize("key", ["finish_slip_days", "slip_days", "finish_change_days", "difference_hours"])
def test_slip_and_change_day_fields_are_changes(key):
    data = [{"needs_attention": [{"activity_id": "A3020", key: 21}]}]
    assert guardrail.check_answer("A3020 finishes 21 days later.", data)["passed"] is True
    assert guardrail.check_answer("A3020 finishes 21 days earlier.", data)["passed"] is False


def test_a_plain_count_is_not_a_change():
    data = [{"kpis": {"delayed_count": 21}}]
    assert guardrail.check_answer("The finish moved 21 days later.", data)["passed"] is False
