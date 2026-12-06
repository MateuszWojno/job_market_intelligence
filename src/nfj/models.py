"""Typed contracts for scraped No Fluff Jobs records."""

from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

ExperienceLevel = Literal["Junior", "Mid", "Senior", "Expert"]
Workplace = Literal["Remote", "Hybrid", "Onsite"]
Currency = Literal["PLN", "EUR", "USD"]
SalaryPeriod = Literal["hour", "day", "month", "year"]


class CompanyInfo(TypedDict):
    """Company fields parsed from one offer page."""

    company: str | None
    company_size: str | None
    company_founded: int | None
    company_locations: str | None


class JobOffer(BaseModel):
    """One raw offer as written to ``data/raw/nofluff_it_jobs.csv``.

    Field names and their order define the raw CSV columns, so they must stay
    compatible with the preparation notebook and the PostgreSQL schema.
    Dates stay as source strings here; typing them belongs to data preparation.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    job_id: str | None
    url: str = Field(min_length=1)
    title: str | None
    category: str | None
    experience: ExperienceLevel | None
    experience_years_min: int | None = Field(ge=0)
    workplace: Workplace | None
    job_locations: str | None
    company: str | None
    company_size: str | None
    company_founded: int | None
    company_locations: str | None
    salary_min: int | None = Field(ge=0)
    salary_max: int | None = Field(ge=0)
    salary_currency: Currency | None
    salary_period: SalaryPeriod | None
    contract_type: str | None
    required_skills: str | None
    nice_to_have: str | None
    requirements: str | None
    offer_description: str | None
    responsibilities: str | None
    valid_until: str | None = Field(pattern=r"^\d{2}\.\d{2}\.\d{4}$")
    start_date: str | None
    scraped_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
