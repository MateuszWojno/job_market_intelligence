import numpy as np
import pandas as pd
import pytest

from nfj.models import JobOffer
from nfj.transform import (
    PreparationConfig,
    SalaryConfig,
    add_company_size,
    check_quality,
    experience_from_title,
    extract_experience_years,
    filter_it_categories,
    fix_contradicted_levels,
    load_preparation_config,
    normalize_salary,
    parse_company_size,
    parse_dates,
    prepare,
    remove_expired_offers,
    standardize_experience,
    standardize_text,
)

SALARY = SalaryConfig(
    hours_per_month=168,
    days_per_month=21,
    months_per_year=12,
    monthly_min_pln=5000,
    monthly_max_pln=100000,
    exchange_rate_date="2026-08-21",
    exchange_rates_to_pln={"PLN": 1.0, "EUR": 4.0, "USD": 3.5},
)
CONFIG = PreparationConfig(
    category_labels=["Data", "Backend", "AI/ML"],
    category_aliases={"ai": "AI/ML"},
    expired_company_label="Zobacz profil firmy",
    company_aliases={"Allegro sp. z o.o.": "Allegro"},
    location_aliases={"Warsaw, Poland": "Warszawa"},
    salary=SALARY,
)


def raw_offer(number, **changes):
    record = dict.fromkeys(JobOffer.model_fields)
    record.update(
        job_id=f"job-{number}",
        url=f"https://nofluffjobs.com/pl/job/job-{number}",
        title="Data Engineer",
        category="Data",
        company="ACME",
        scraped_at="2026-08-24 10:00:00",
    )
    record.update(changes)
    return record


def test_shipped_config_is_valid():
    config = load_preparation_config()

    assert "Data" in config.category_labels
    assert config.salary.exchange_rates_to_pln["PLN"] == 1.0


def test_filter_it_categories_unifies_labels_and_reports_excluded_ids():
    df = pd.DataFrame(
        [
            raw_offer(1, category=" data "),
            raw_offer(2, category="AI"),
            raw_offer(3, category="Sales"),
        ]
    )

    result = filter_it_categories(df, CONFIG)

    assert result.offers["category"].tolist() == ["Data", "AI/ML"]
    assert result.excluded_job_ids == ["job-3"]


def test_remove_expired_offers_uses_profile_link_label():
    df = pd.DataFrame([raw_offer(1), raw_offer(2, company=" Zobacz profil firmy ")])

    assert remove_expired_offers(df, CONFIG)["job_id"].tolist() == ["job-1"]


def test_parse_dates_separates_asap_from_real_start_dates():
    df = pd.DataFrame(
        [
            raw_offer(1, start_date="ASAP", valid_until="31.12.2026"),
            raw_offer(2, start_date="2026-10-01", valid_until="bad"),
        ]
    )

    result = parse_dates(df)

    assert result["start_asap"].tolist() == [True, False]
    assert pd.isna(result.loc[0, "start_date_parsed"])
    assert result.loc[1, "start_date_parsed"] == pd.Timestamp("2026-10-01")
    assert result.loc[0, "valid_until"] == pd.Timestamp("2026-12-31")
    assert pd.isna(result.loc[1, "valid_until"])


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("50-249", (50, 249)),
        ("1 000+", (1000, None)),
        ("+500", (500, None)),
        (">1000", (1001, None)),
        ("120", (120, 120)),
        ("około 100", (None, None)),
        (None, (None, None)),
    ],
)
def test_parse_company_size(value, expected):
    result = tuple(None if pd.isna(number) else number for number in parse_company_size(value))

    assert result == expected


def test_add_company_size_assigns_segment_by_lower_bound():
    df = pd.DataFrame(
        [
            raw_offer(1, company_size="10-49"),
            raw_offer(2, company_size="50-249"),
            raw_offer(3, company_size="1000+"),
            raw_offer(4, company_size=None),
        ]
    )

    result = add_company_size(df)

    assert result["company_size_segment"].tolist() == ["Small", "Medium", "Enterprise", "Missing"]
    assert str(result["company_size_min"].dtype) == "Int64"


def test_standardize_text_trims_and_applies_aliases():
    df = pd.DataFrame(
        [
            raw_offer(1, company=" Allegro sp. z o.o. ", job_locations="Warsaw, Poland"),
            raw_offer(2, title="  ", job_locations=None, workplace="Remote"),
            raw_offer(3, job_locations=None, workplace="Hybrid"),
        ]
    )

    result = standardize_text(df, CONFIG)

    assert result.loc[0, "company"] == "Allegro"
    assert result["job_locations"].tolist() == ["Warszawa", "Remote", "Missing"]
    assert pd.isna(result.loc[1, "title"])


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Data Engineer", "Senior"),
        ("Jr. Python Developer", "Junior"),
        ("Head of Data", "Expert"),
        ("Data Analyst Intern", "Junior"),
        ("Stażysta w dziale IT", "Junior"),
        ("Junior/Mid Data Analyst", None),
        ("Data Engineer", None),
        (np.nan, None),
    ],
)
def test_experience_from_title(title, expected):
    assert experience_from_title(title) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Min. 3 lata doświadczenia w Pythonie", 3),
        ("At least 5+ years of experience with SQL", 5),
        ("Experience: 2 years in data engineering", 2),
        ("Znajomość SQL", None),
        (None, None),
    ],
)
def test_extract_experience_years(text, expected):
    assert extract_experience_years(text) == expected


def test_standardize_experience_prefers_title_and_keeps_only_confirmed_years():
    df = pd.DataFrame(
        [
            raw_offer(
                1,
                title="Senior Data Engineer",
                experience="Mid",
                experience_years_min=3,
                requirements="3 years of experience",
            ),
            raw_offer(
                2,
                title="Data Engineer",
                experience="Mid",
                experience_years_min=4,
                requirements="Python and SQL",
            ),
        ]
    )
    df["experience_years_min"] = df["experience_years_min"].astype("Int64")

    result = standardize_experience(df)

    assert result["experience"].tolist() == ["Senior", "Mid"]
    assert result.loc[0, "experience_years_min"] == 3
    assert pd.isna(result.loc[1, "experience_years_min"])
    assert list(result.columns[-2:]) == ["experience", "experience_years_min"]


@pytest.mark.parametrize(
    ("title", "level", "years", "expected"),
    [
        # Leads, architects and managers are at least Senior.
        ("One Identity Manager Architect", "Junior", None, "Senior"),
        ("Engineering Manager II", "Mid", None, "Senior"),
        ("Tech Lead", "Junior", None, "Senior"),
        ("Team Leader", "Mid", None, "Senior"),
        ("Solution Architect", "Expert", None, "Expert"),
        # A level in the title is trusted as it is.
        ("Junior Project Manager", "Junior", None, "Junior"),
        ("Junior Data Analyst", "Junior", 5, "Junior"),
        # A page-text Junior asking for many years gets no level.
        ("Data Scientist", "Junior", 3, None),
        ("Data Scientist", "Junior", 2, "Junior"),
        ("Data Scientist", "Junior", None, "Junior"),
        ("Data Scientist", "Mid", 5, "Mid"),
        # Words that only contain a role name are not roles.
        ("Leading Data Analyst", "Junior", None, "Junior"),
        (None, "Junior", None, "Junior"),
    ],
)
def test_fix_contradicted_levels(title, level, years, expected):
    result = fix_contradicted_levels(
        pd.Series([title], dtype="object"),
        pd.Series([level], dtype="object"),
        pd.Series([years], dtype="Int64"),
    )

    value = result.iloc[0]
    assert (pd.isna(value) and expected is None) or value == expected


def test_standardize_experience_fixes_a_junior_architect():
    df = pd.DataFrame(
        [
            raw_offer(
                1,
                title="Data Platform Architect",
                experience="Junior",
                experience_years_min=None,
                requirements="Python",
            )
        ]
    )
    df["experience_years_min"] = df["experience_years_min"].astype("Int64")

    assert standardize_experience(df).loc[0, "experience"] == "Senior"


def test_normalize_salary_converts_to_monthly_pln_and_sets_flags():
    df = pd.DataFrame(
        [
            raw_offer(
                1, salary_min=100, salary_max=150, salary_currency="EUR", salary_period="hour"
            ),
            raw_offer(
                2, salary_min=1000, salary_max=2000, salary_currency="PLN", salary_period="month"
            ),
            raw_offer(
                3, salary_min=9000, salary_max=9000, salary_currency="PLN", salary_period=None
            ),
        ]
    )

    result = normalize_salary(df, SALARY)

    assert result.loc[0, "salary_mid_pln_monthly"] == 125 * 4.0 * 168
    assert bool(result.loc[0, "salary_analysis_eligible"])
    assert result.loc[0, "salary_exchange_rate_date"] == pd.Timestamp("2026-08-21")
    assert bool(result.loc[1, "salary_normalization_eligible"])
    assert not bool(result.loc[1, "salary_analysis_eligible"])
    assert result.loc[2, ["salary_min", "salary_max", "salary_currency"]].isna().all()
    assert not bool(result.loc[2, "salary_normalization_eligible"])


def test_check_quality_reports_duplicate_job_ids():
    df = normalize_salary(pd.DataFrame([raw_offer(1), raw_offer(1)]), SALARY)

    with pytest.raises(ValueError, match="duplicate job_id"):
        check_quality(df)


def test_prepare_runs_all_steps():
    df = pd.DataFrame(
        [
            raw_offer(
                1,
                title="Senior Data Engineer",
                salary_min=20000,
                salary_max=28000,
                salary_currency="PLN",
                salary_period="month",
                company_size="250-999",
            ),
            raw_offer(2, category="Sales"),
        ]
    )

    result = prepare(df, CONFIG)

    assert result.excluded_job_ids == ["job-2"]
    assert len(result.offers) == 1
    offer = result.offers.iloc[0]
    assert offer["experience"] == "Senior"
    assert offer["company_size_segment"] == "Large"
    assert offer["salary_mid_pln_monthly"] == 24000
