import pytest
from pydantic import ValidationError

from nfj.models import JobOffer


def offer(**changes):
    record = dict.fromkeys(JobOffer.model_fields)
    record.update(
        url="https://nofluffjobs.com/pl/job/data-engineer", scraped_at="2026-08-24 10:00:00"
    )
    record.update(changes)
    return record


def test_job_offer_accepts_missing_optional_fields():
    result = JobOffer(**offer()).model_dump()

    assert result["url"].endswith("data-engineer")
    assert result["salary_min"] is None


def test_job_offer_keeps_raw_csv_column_order():
    columns = list(JobOffer.model_fields)

    assert columns[:3] == ["job_id", "url", "title"]
    assert columns[-1] == "scraped_at"
    assert len(columns) == 25


def test_job_offer_accepts_complete_salary():
    result = JobOffer(
        **offer(salary_min=20000, salary_max=28000, salary_currency="PLN", salary_period="month")
    )

    assert result.salary_period == "month"


@pytest.mark.parametrize(
    "changes",
    [
        {"salary_min": "20 000"},
        {"salary_currency": "GBP"},
        {"salary_period": "week"},
        {"experience": "Lead"},
        {"workplace": "Office"},
        {"experience_years_min": -1},
        {"valid_until": "2026-12-31"},
        {"scraped_at": "24.08.2026"},
        {"url": ""},
        {"unexpected_column": "value"},
    ],
)
def test_job_offer_rejects_invalid_values(changes):
    with pytest.raises(ValidationError):
        JobOffer(**offer(**changes))
