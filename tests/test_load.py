import pandas as pd
import pytest
from pydantic import ValidationError
from sqlalchemy import Column, MetaData, Table, Text
from sqlalchemy.dialects import postgresql

from nfj.load import (
    LoadResult,
    load_skill_candidates,
    match_offer_skills,
    split_contract_types,
    upsert_statement,
    validate_offers,
)


def rows(frame):
    return sorted(map(tuple, frame.to_numpy().tolist()))


# Contract types


def test_contract_list_is_split_trimmed_and_translated():
    offers = pd.DataFrame(
        {"job_id": ["a"], "contract_type": ["Umowa o pracę,  B2B ,Umowa zlecenie"]}
    )

    assert rows(split_contract_types(offers)) == [
        ("a", "B2B"),
        ("a", "Contract of mandate"),
        ("a", "Employment contract"),
    ]


def test_missing_empty_and_repeated_contracts_are_dropped():
    offers = pd.DataFrame(
        {"job_id": ["a", "b", "c"], "contract_type": ["B2B, B2B", None, "Umowa o dzieło, "]}
    )

    assert rows(split_contract_types(offers)) == [("a", "B2B"), ("c", "Contract for specific work")]


# Skills


def test_skill_must_stand_alone():
    offers = pd.DataFrame(
        {"job_id": ["a", "b", "c"], "required_skills": ["SQL, Python", "PostgreSQL", "NoSQL"]}
    )

    assert rows(match_offer_skills(offers, ["SQL"])) == [("a", "SQL")]


def test_skill_match_ignores_case_and_handles_special_characters():
    offers = pd.DataFrame({"job_id": ["a", "b"], "required_skills": ["python, c++, .NET", None]})

    assert rows(match_offer_skills(offers, ["Python", "C++", ".NET", "C#"])) == [
        ("a", ".NET"),
        ("a", "C++"),
        ("a", "Python"),
    ]


def test_no_tracked_skills_gives_empty_table_with_columns():
    offers = pd.DataFrame({"job_id": ["a"], "required_skills": ["SQL"]})

    result = match_offer_skills(offers, [])

    assert result.empty
    assert list(result.columns) == ["job_id", "skill"]


def test_skill_file_ignores_blank_lines(tmp_path):
    path = tmp_path / "skills.txt"
    path.write_text("SQL\n\n  Python  \n", encoding="utf-8")

    assert load_skill_candidates(path) == ["SQL", "Python"]


# Validation before saving


@pytest.mark.parametrize(
    "offers, message",
    [
        (pd.DataFrame(), "No offers"),
        (pd.DataFrame({"title": ["x"]}), "job_id column"),
        (pd.DataFrame({"job_id": ["a", None]}), "nonempty"),
        (pd.DataFrame({"job_id": ["a", "  "]}), "nonempty"),
        (pd.DataFrame({"job_id": ["a", "a"]}), "unique"),
    ],
)
def test_bad_offers_are_refused(offers, message):
    with pytest.raises(ValueError, match=message):
        validate_offers(offers)


def test_valid_offers_pass():
    validate_offers(pd.DataFrame({"job_id": ["a", "b"]}))


# Upsert statement


def test_upsert_updates_every_column_except_job_id():
    table = Table(
        "job_offers",
        MetaData(),
        Column("job_id", Text, primary_key=True),
        Column("title", Text),
        Column("company", Text),
    )

    sql = str(
        upsert_statement(table, [{"job_id": "a", "title": "Analyst", "company": "X"}]).compile(
            dialect=postgresql.dialect()
        )
    )

    assert "ON CONFLICT (job_id) DO UPDATE SET" in sql
    assert "title = excluded.title" in sql
    assert "company = excluded.company" in sql
    assert "job_id = excluded.job_id" not in sql


# Result summary


def test_load_result_rejects_negative_counts():
    with pytest.raises(ValidationError):
        LoadResult(
            offers_saved=-1, offers_removed=0, offers_in_database=0, contract_rows=0, skill_rows=0
        )
