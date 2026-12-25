import duckdb
import pytest
import requests

from pipeline import fetch
from pipeline.run import run
from pipeline.summarize import add_summaries, problem_with

TODAY = "2026-12-21"


def row(nct_id, **changes):
    base = dict(condition="ALS", nct_id=nct_id, title=f"Trial {nct_id}", status="COMPLETED",
                study_type="INTERVENTIONAL", phase="PHASE2", sponsor="Lab", enrollment=20,
                start_raw="2020-01-10", completion_raw="2022-01-10", updated_raw="2022-02-01",
                brief_summary="A study of drug X in 20 people.")
    return {**base, **changes}


def no_summaries(db):
    pass


def check(rows, folder, today=TODAY):
    """Run the pipeline and return the set of (trial, check) issues."""
    run(rows, folder, today, no_summaries)
    return set(duckdb.sql(f"SELECT nct_id, check_name FROM '{folder}/quality_issues.parquet'").fetchall())


def saved(folder, table):
    return duckdb.sql(f"SELECT * FROM '{folder}/{table}.parquet'").fetchall()


def test_clean_trial_has_no_issues(tmp_path):
    assert check([row("A")], tmp_path) == set()


def test_missing_dates(tmp_path):
    issues = check([row("A", start_raw=None), row("B", completion_raw=None)], tmp_path)
    assert issues == {("A", "Missing start date"), ("B", "Missing completion date")}


def test_expanded_access_needs_no_dates(tmp_path):
    rows = [row("A", study_type="EXPANDED_ACCESS", status="AVAILABLE", start_raw=None, completion_raw=None)]
    assert check(rows, tmp_path) == set()


def test_duplicate_is_flagged_and_removed(tmp_path):
    assert check([row("A"), row("A")], tmp_path) == {("A", "Duplicate ID")}
    assert len(saved(tmp_path, "trials")) == 1


def test_trial_in_two_conditions_is_not_a_duplicate(tmp_path):
    assert check([row("A"), row("A", condition="Parkinson's")], tmp_path) == set()
    assert len(saved(tmp_path, "trials")) == 1
    assert len(saved(tmp_path, "trial_conditions")) == 2


def test_same_title_and_sponsor(tmp_path):
    issues = check([row("A", title="Same"), row("B", title="same ")], tmp_path)
    assert issues == {("A", "Possible duplicate"), ("B", "Possible duplicate")}


def test_invalid_status_is_left_out(tmp_path):
    assert check([row("A", status="BANANA"), row("B", status=None), row("C")], tmp_path) == {
        ("A", "Invalid status"), ("B", "Invalid status")}
    assert [r[0] for r in duckdb.sql(f"SELECT nct_id FROM '{tmp_path}/trials.parquet'").fetchall()] == ["C"]


def test_dates_out_of_order_and_outdated_status(tmp_path):
    issues = check([row("A", completion_raw="2019-01-01"), row("B", status="RECRUITING")], tmp_path)
    assert issues == {("A", "Completion before start"), ("B", "Outdated status")}


def test_month_only_dates_get_the_benefit_of_the_doubt(tmp_path):
    rows = [row("A", start_raw="2020-01-10", completion_raw="2020-01"),
            row("B", status="RECRUITING", completion_raw="2026-12")]
    assert check(rows, tmp_path) == set()


def test_status_changes_between_runs(tmp_path):
    check([row("A", status="RECRUITING", completion_raw="2030-01")], tmp_path, "2026-12-14")
    assert saved(tmp_path, "status_changes") == []
    for _ in range(2):  # running twice on one day must not double count
        check([row("A", status="COMPLETED")], tmp_path)
    assert [r[1:] for r in saved(tmp_path, "status_changes")] == [("A", "RECRUITING", "COMPLETED")]
    assert len(saved(tmp_path, "status_history")) == 2


def test_summaries_are_checked_and_not_redone(tmp_path):
    calls = []

    def fake_model(prompt):
        calls.append(prompt)
        return "Doctors are testing drug X in 20 people to see if it is safe."

    summarize = lambda db: add_summaries(db, ask=fake_model)
    run([row("A")], tmp_path, TODAY, summarize)
    run([row("A")], tmp_path, TODAY, summarize)
    assert len(calls) == 1
    run([row("A", brief_summary="New text about 20 people.")], tmp_path, TODAY, summarize)
    assert len(calls) == 2


def test_pipeline_survives_without_ollama(tmp_path):
    def offline(prompt):
        raise requests.ConnectionError("offline")

    assert run([row("A")], tmp_path, TODAY, lambda db: add_summaries(db, ask=offline))["summaries"] == 0


def test_made_up_numbers_are_rejected():
    source = "The study enrolls 1,200 adults."
    assert problem_with("This study is testing a new drug in 1200 adults.", source) is None
    assert problem_with("This study is testing a new drug in 5000 adults.", source)


STUDY = {"protocolSection": {
    "identificationModule": {"nctId": "NCT1", "briefTitle": "T"},
    "statusModule": {"overallStatus": "RECRUITING", "startDateStruct": {"date": "2025-01"}},
    "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Lab"}},
    "designModule": {"studyType": "INTERVENTIONAL", "phases": ["PHASE1", "PHASE2"], "enrollmentInfo": {"count": 9}},
}}


def test_fetch_follows_pages(monkeypatch):
    pages = {None: {"totalCount": 2, "studies": [STUDY], "nextPageToken": "x"}, "x": {"studies": [STUDY]}}
    monkeypatch.setattr(fetch, "get_page", lambda params: pages[params.get("pageToken")])
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    rows = fetch.fetch_condition("ALS", "ALS")
    assert len(rows) == 2
    assert rows[0]["phase"] == "PHASE1/PHASE2" and rows[0]["completion_raw"] is None


def test_fetch_refuses_a_partial_download(monkeypatch):
    monkeypatch.setattr(fetch, "get_page", lambda params: {"totalCount": 500, "studies": [STUDY]})
    with pytest.raises(RuntimeError):
        fetch.fetch_condition("ALS", "ALS")
