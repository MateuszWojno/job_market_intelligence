"""Clean raw No Fluff Jobs records for analysis and PostgreSQL.

Each step mirrors a section of ``notebooks/data_preparation.ipynb`` and keeps its
behaviour, column names and column order, because the PostgreSQL tables and the
Power BI report depend on them. ``prepare`` runs all steps in notebook order.
"""

import json
import logging
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from .config import PROJECT_ROOT

logger = logging.getLogger(__name__)

CATEGORIES_PATH = PROJECT_ROOT / "config" / "it_categories.json"
PREPARATION_CONFIG_PATH = PROJECT_ROOT / "config" / "preparation.json"

# Source ranges: Small < 50, Medium 50-249, Large 250-999, Enterprise 1000+ employees.
COMPANY_SIZE_BINS = [0, 50, 250, 1000, np.inf]
COMPANY_SIZE_SEGMENTS = ["Small", "Medium", "Large", "Enterprise"]

# A level is taken from the title only when exactly one of them is present.
TITLE_EXPERIENCE_PATTERNS = {
    "Junior": r"\b(junior|jr|intern|internship|trainee|stażysta|stażystka|praktykant)\b",
    "Mid": r"\b(mid|regular)\b",
    "Senior": r"\b(senior|sr)\b",
    "Expert": r"\b(expert|principal|head)\b",
}
# Leads, architects and managers are at least Senior when the title names no level.
SENIOR_ROLE_TITLE_PATTERN = r"\b(?:lead|leader|architect|manager)\b"
# A Junior level read from the page text is dropped when the offer asks for this many years.
DOUBTFUL_JUNIOR_MIN_YEARS = 3
EXPERIENCE_YEARS_PATTERNS = [
    (
        r"(?:minimum|min\.?|co najmniej|od)?\s*(\d{1,2})\s*(?:(?:[-–]|do)\s*\d{1,2}\+?)?"
        r"\s*\+?\s*(?:lat|lata|rok|roku)[^.!?\n]{0,50}doświadczen"
    ),
    (
        r"(?:minimum|min\.?|at least)?\s*(\d{1,2})\s*(?:(?:[-–]|to)\s*\d{1,2}\+?)?"
        r"\s*\+?\s*(?:years?|yrs?)[^.!?\n]{0,50}experience"
    ),
    r"experience[^.!?\n]{0,30}(\d{1,2})\s*\+?\s*(?:years?|yrs?)",
]
SALARY_SOURCE_COLUMNS = ["salary_min", "salary_max", "salary_currency"]
NORMALIZED_SALARY_COLUMNS = [
    "salary_min_pln_monthly",
    "salary_max_pln_monthly",
    "salary_mid_pln_monthly",
]


class SalaryConfig(BaseModel):
    """Assumptions used to convert salaries to monthly PLN."""

    model_config = ConfigDict(extra="forbid")

    hours_per_month: PositiveInt
    days_per_month: PositiveInt
    months_per_year: PositiveInt
    monthly_min_pln: PositiveFloat
    monthly_max_pln: PositiveFloat
    exchange_rate_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    exchange_rates_to_pln: dict[str, PositiveFloat]


class PreparationConfig(BaseModel):
    """Editable cleaning rules stored in ``config/preparation.json``."""

    model_config = ConfigDict(extra="forbid")

    category_labels: list[str] = Field(min_length=1)
    category_aliases: dict[str, str]
    expired_company_label: str
    company_aliases: dict[str, str]
    location_aliases: dict[str, str]
    salary: SalaryConfig


class PreparedData(NamedTuple):
    offers: pd.DataFrame
    # Offers outside IT categories; they are removed from PostgreSQL if present there.
    excluded_job_ids: list[str]


def load_preparation_config(
    path: Path = PREPARATION_CONFIG_PATH, categories_path: Path = CATEGORIES_PATH
) -> PreparationConfig:
    """Read and validate the cleaning rules and the IT category labels."""
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    labels = json.loads(Path(categories_path).read_text(encoding="utf-8")).values()
    return PreparationConfig(category_labels=list(labels), **rules)


def filter_it_categories(df: pd.DataFrame, config: PreparationConfig) -> PreparedData:
    """Keep offers in known IT categories and unify category labels."""
    lookup = {label.casefold(): label for label in config.category_labels}
    lookup.update(config.category_aliases)
    normalized = df["category"].str.strip().str.casefold().map(lookup)
    excluded = df.loc[normalized.isna(), "job_id"].dropna().unique().tolist()
    df = df.loc[normalized.notna()].copy()
    df["category"] = normalized.loc[df.index]
    logger.info("Rows outside IT categories: %d", len(excluded))
    return PreparedData(df, excluded)


def remove_expired_offers(df: pd.DataFrame, config: PreparationConfig) -> pd.DataFrame:
    """Drop offers whose company field shows the expired-offer profile link."""
    expired = df["company"].fillna("").str.strip().eq(config.expired_company_label)
    logger.info("Expired offers removed: %d", int(expired.sum()))
    return df.loc[~expired].copy().reset_index(drop=True)


def parse_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Convert date columns and keep 'ASAP' start dates as a separate flag."""
    df = df.copy()
    df["valid_until"] = pd.to_datetime(df["valid_until"], format="%d.%m.%Y", errors="coerce")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], errors="coerce")
    df["start_asap"] = df["start_date"].eq("ASAP")
    df["start_date_parsed"] = pd.to_datetime(
        df["start_date"].where(df["start_date"] != "ASAP"), format="%Y-%m-%d", errors="coerce"
    )
    return df


def parse_company_size(value: object) -> tuple[float, float]:
    """Return (min, max) employees; open-ended sizes such as '1000+' have no max."""
    if pd.isna(value):
        return np.nan, np.nan
    text = str(value).strip().replace(",", "").replace(" ", "")
    if match := re.fullmatch(r"(\d+)-(\d+)", text):
        return int(match.group(1)), int(match.group(2))
    if match := re.fullmatch(r"(\d+)\+", text):
        return int(match.group(1)), np.nan
    if match := re.fullmatch(r"\+(\d+)", text):
        return int(match.group(1)), np.nan
    if match := re.fullmatch(r">(\d+)", text):
        return int(match.group(1)) + 1, np.nan
    if re.fullmatch(r"\d+", text):
        return int(text), int(text)
    return np.nan, np.nan


def add_company_size(df: pd.DataFrame) -> pd.DataFrame:
    """Add employee-count bounds and a size segment based on the lower bound."""
    df = df.copy()
    df[["company_size_min", "company_size_max"]] = df["company_size"].apply(
        lambda value: pd.Series(parse_company_size(value))
    )
    segment = pd.cut(
        df["company_size_min"], bins=COMPANY_SIZE_BINS, labels=COMPANY_SIZE_SEGMENTS, right=False
    )
    df["company_size_segment"] = segment.cat.add_categories(["Missing"]).fillna("Missing")
    for column in [
        "experience_years_min",
        "company_founded",
        "company_size_min",
        "company_size_max",
    ]:
        df[column] = df[column].astype("Int64")
    return df


def standardize_text(df: pd.DataFrame, config: PreparationConfig) -> pd.DataFrame:
    """Trim text, turn empty strings into missing values and apply known aliases."""
    df = df.copy()
    for column in df.select_dtypes(include="object").columns:
        df[column] = df[column].str.strip().replace("", pd.NA)
    df["company"] = df["company"].replace(config.company_aliases)
    df["job_locations"] = df["job_locations"].replace(config.location_aliases)
    # A missing location means 'Remote' only when the workplace says so explicitly.
    remote_without_location = df["job_locations"].isna() & df["workplace"].eq("Remote")
    df.loc[remote_without_location, "job_locations"] = "Remote"
    df["job_locations"] = df["job_locations"].fillna("Missing")
    logger.info("Remote locations inferred: %d", int(remote_without_location.sum()))
    return df


def experience_from_title(title: object) -> str | None:
    """Return the only seniority level named in a job title, or None."""
    text = str(title).lower()
    levels = {
        level for level, pattern in TITLE_EXPERIENCE_PATTERNS.items() if re.search(pattern, text)
    }
    return levels.pop() if len(levels) == 1 else None


def extract_experience_years(text: object) -> int | None:
    """Return years of experience stated next to the word 'experience'/'doświadczenie'."""
    if pd.isna(text):
        return None
    lowered = str(text).lower()
    for pattern in EXPERIENCE_YEARS_PATTERNS:
        if match := re.search(pattern, lowered, re.IGNORECASE):
            return int(match.group(1))
    return None


def fix_contradicted_levels(titles: pd.Series, levels: pd.Series, years: pd.Series) -> pd.Series:
    """Correct page-text levels that the job title or required years contradict.

    Older offers got their level from the whole page text, so a word such as
    "junior" in the description could mislabel an architect. Only offers whose
    title names no level are touched: leads, architects and managers become
    Senior instead of Junior or Mid, and a Junior asking for
    ``DOUBTFUL_JUNIOR_MIN_YEARS`` or more years of experience gets no level.
    """
    no_title_level = titles.map(experience_from_title).isna()
    senior_role = (
        no_title_level
        & titles.str.contains(SENIOR_ROLE_TITLE_PATTERN, case=False, regex=True, na=False)
        & levels.isin(["Junior", "Mid"])
    )
    fixed = levels.mask(senior_role, "Senior")
    many_years = years.astype("Int64").ge(DOUBTFUL_JUNIOR_MIN_YEARS).fillna(False).astype(bool)
    doubtful_junior = no_title_level & fixed.eq("Junior") & many_years
    fixed = fixed.mask(doubtful_junior)
    logger.info("Lead/architect/manager levels raised to Senior: %d", int(senior_role.sum()))
    logger.info(
        "Junior levels dropped for %d+ years: %d",
        DOUBTFUL_JUNIOR_MIN_YEARS,
        int(doubtful_junior.sum()),
    )
    return fixed


def standardize_experience(df: pd.DataFrame) -> pd.DataFrame:
    """Prefer the level named in the title; keep years only when two parsers agree."""
    df = df.copy()
    from_title = df["title"].map(experience_from_title)
    level = from_title.where(from_title.notna(), df["experience"])
    extracted = df["requirements"].apply(extract_experience_years).astype("Int64")
    years_agree = extracted.notna() & (df["experience_years_min"] == extracted)
    years = df["experience_years_min"].where(years_agree).astype("Int64")

    df["experience_clean"] = fix_contradicted_levels(df["title"], level, years)
    df["experience_years_confident"] = years
    # Renaming keeps the notebook's column order, which the PostgreSQL table follows.
    return df.drop(columns=["experience", "experience_years_min"]).rename(
        columns={
            "experience_clean": "experience",
            "experience_years_confident": "experience_years_min",
        }
    )


def normalize_salary(df: pd.DataFrame, config: SalaryConfig) -> pd.DataFrame:
    """Add monthly PLN salaries and eligibility flags; source salary columns stay."""
    df = df.copy()
    missing_period = df["salary_period"].isna()
    cleared = (missing_period & df[SALARY_SOURCE_COLUMNS].notna().any(axis=1)).sum()
    df.loc[missing_period, SALARY_SOURCE_COLUMNS] = pd.NA
    logger.info("Salary rows cleared because period is missing: %d", int(cleared))
    df["salary_min"] = df["salary_min"].astype("Int64")
    df["salary_max"] = df["salary_max"].astype("Int64")

    period_to_monthly = {
        "hour": config.hours_per_month,
        "day": config.days_per_month,
        "month": 1.0,
        "year": 1 / config.months_per_year,
    }
    df["salary_exchange_rate_to_pln"] = df["salary_currency"].map(config.exchange_rates_to_pln)
    factor = df["salary_exchange_rate_to_pln"] * df["salary_period"].map(period_to_monthly)
    df["salary_mid"] = (df["salary_min"] + df["salary_max"]) / 2
    df["salary_min_pln_monthly"] = df["salary_min"] * factor
    df["salary_max_pln_monthly"] = df["salary_max"] * factor
    df["salary_mid_pln_monthly"] = df["salary_mid"] * factor
    df[NORMALIZED_SALARY_COLUMNS] = df[NORMALIZED_SALARY_COLUMNS].round(2)

    df["salary_normalization_eligible"] = df[NORMALIZED_SALARY_COLUMNS].notna().all(axis=1)
    df["salary_analysis_eligible"] = df["salary_normalization_eligible"] & df[
        "salary_mid_pln_monthly"
    ].between(config.monthly_min_pln, config.monthly_max_pln)

    df["salary_exchange_rate_date"] = pd.NaT
    foreign_currency = df["salary_currency"].isin(["EUR", "USD"])
    df.loc[foreign_currency, "salary_exchange_rate_date"] = pd.Timestamp(config.exchange_rate_date)
    return df


def check_quality(df: pd.DataFrame) -> None:
    """Raise ValueError when the prepared data breaks a rule the database relies on."""
    problems = []
    if df.empty:
        problems.append("no offers left after cleaning")
    job_ids = df["job_id"]
    if job_ids.isna().any() or job_ids.astype(str).str.strip().eq("").any():
        problems.append("missing job_id")
    if not job_ids.is_unique:
        problems.append("duplicate job_id")
    if not df["url"].is_unique:
        problems.append("duplicate url")
    if (df["salary_min_pln_monthly"] > df["salary_max_pln_monthly"]).fillna(False).any():
        problems.append("monthly salary min above max")
    if not df.loc[df["salary_period"].isna(), SALARY_SOURCE_COLUMNS].isna().all().all():
        problems.append("salary values without a salary period")
    if (df["salary_analysis_eligible"] & ~df["salary_normalization_eligible"]).any():
        problems.append("salary analysis flag without normalization")
    if problems:
        raise ValueError("Prepared data failed quality checks: " + "; ".join(problems))


def prepare(raw: pd.DataFrame, config: PreparationConfig | None = None) -> PreparedData:
    """Run every cleaning step in notebook order and validate the result."""
    config = config or load_preparation_config()
    df, excluded_job_ids = filter_it_categories(raw, config)
    df = remove_expired_offers(df, config)
    df = parse_dates(df)
    df = add_company_size(df)
    df = standardize_text(df, config)
    df = standardize_experience(df)
    df = normalize_salary(df, config.salary)
    check_quality(df)
    logger.info("Prepared offers: %d", len(df))
    return PreparedData(df, excluded_job_ids)
