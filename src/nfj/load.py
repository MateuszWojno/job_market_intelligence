"""Save prepared offers to PostgreSQL.

Everything happens in one transaction: create missing tables, remove offers
outside IT categories, insert or update offers by ``job_id`` and rebuild the
``offer_contract_types`` and ``offer_skills`` helper tables used by Power BI.
If any step fails, the database stays as it was.
"""

import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Table, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql.dml import Insert

from .config import PROJECT_ROOT

SCHEMA_PATH = PROJECT_ROOT / "sql" / "create_jobs_table.sql"
SKILLS_PATH = PROJECT_ROOT / "config" / "skill_candidates.txt"

CONTRACT_LABELS = {
    "Umowa o pracę": "Employment contract",
    "Umowa zlecenie": "Contract of mandate",
    "Umowa o dzieło": "Contract for specific work",
}

OFFER_SKILLS_DDL = """
    CREATE TABLE IF NOT EXISTS public.offer_skills (
        job_id text NOT NULL REFERENCES public.job_offers(job_id) ON DELETE CASCADE,
        skill text NOT NULL,
        PRIMARY KEY (job_id, skill)
    )
"""


class LoadResult(BaseModel):
    """Summary of one save, returned instead of printed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    offers_saved: int = Field(ge=0)
    offers_removed: int = Field(ge=0)
    offers_in_database: int = Field(ge=0)
    contract_rows: int = Field(ge=0)
    skill_rows: int = Field(ge=0)


def load_skill_candidates(path: Path = SKILLS_PATH) -> list[str]:
    """Read tracked skills, one per line, ignoring blank lines."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip()]


def validate_offers(offers: pd.DataFrame) -> None:
    """Refuse to save data without usable, unique job_id values."""
    if offers.empty:
        raise ValueError("No offers to save.")
    if "job_id" not in offers.columns:
        raise ValueError("Offers need a job_id column.")
    job_ids = offers["job_id"]
    if job_ids.isna().any() or job_ids.astype(str).str.strip().eq("").any():
        raise ValueError("Every offer needs a nonempty job_id.")
    if not job_ids.is_unique:
        raise ValueError("job_id values must be unique.")


def split_contract_types(offers: pd.DataFrame) -> pd.DataFrame:
    """One row per offer and contract type, with English labels.

    "Umowa o pracę, B2B" becomes two rows: Employment contract and B2B.
    """
    contracts = offers[["job_id", "contract_type"]].copy()
    contracts["contract_type"] = contracts["contract_type"].str.split(",")
    contracts = contracts.explode("contract_type").dropna(subset=["contract_type"])
    contracts["contract_type"] = contracts["contract_type"].str.strip().replace(CONTRACT_LABELS)
    contracts = contracts.loc[contracts["contract_type"].ne("")].drop_duplicates()
    return contracts.reset_index(drop=True)


def match_offer_skills(offers: pd.DataFrame, skills: Iterable[str]) -> pd.DataFrame:
    """One row per offer and tracked skill found in its required skills.

    A skill must stand alone, so "SQL" does not match "PostgreSQL" or "NoSQL".
    """
    required = offers["required_skills"].fillna("").astype(str)
    matches = [
        offers.loc[
            required.str.contains(rf"(?<!\w){re.escape(skill)}(?!\w)", case=False), ["job_id"]
        ].assign(skill=skill)
        for skill in skills
    ]
    if not matches:
        return pd.DataFrame({"job_id": pd.Series(dtype=str), "skill": pd.Series(dtype=str)})
    return pd.concat(matches, ignore_index=True)


def upsert_statement(table: Table, records: list[dict[str, Any]]) -> Insert:
    """INSERT that updates every other column when the job_id already exists."""
    statement = insert(table).values(records)
    columns = records[0].keys() if records else []
    return statement.on_conflict_do_update(
        index_elements=["job_id"],
        set_={column: statement.excluded[column] for column in columns if column != "job_id"},
    )


def _upsert_method(
    table: Any, connection: Connection, keys: Sequence[str], data_iter: Iterable[tuple]
) -> None:
    """Adapter so pandas.DataFrame.to_sql writes with upsert_statement."""
    records = [dict(zip(keys, row, strict=True)) for row in data_iter]
    if records:
        connection.execute(upsert_statement(table.table, records))


def _refresh_contract_types(connection: Connection) -> int:
    offers = pd.read_sql_query(
        text("SELECT job_id, contract_type FROM public.job_offers"), connection
    )
    contracts = split_contract_types(offers)
    connection.execute(text("DELETE FROM public.offer_contract_types"))
    contracts.to_sql(
        "offer_contract_types",
        connection,
        schema="public",
        if_exists="append",
        index=False,
        chunksize=1000,
    )
    return len(contracts)


def _refresh_offer_skills(connection: Connection, skills: Sequence[str]) -> int:
    offers = pd.read_sql_query(
        text("SELECT job_id, required_skills FROM public.job_offers"), connection
    )
    pairs = match_offer_skills(offers, skills)
    connection.execute(text(OFFER_SKILLS_DDL))
    connection.execute(text("LOCK TABLE public.offer_skills IN SHARE ROW EXCLUSIVE MODE"))
    connection.execute(text("DELETE FROM public.offer_skills"))
    pairs.to_sql(
        "offer_skills", connection, schema="public", if_exists="append", index=False, chunksize=1000
    )
    return len(pairs)


def save_offers(
    engine: Engine,
    offers: pd.DataFrame,
    excluded_job_ids: Sequence[str] = (),
    skills: Sequence[str] | None = None,
    schema_path: Path = SCHEMA_PATH,
) -> LoadResult:
    """Save prepared offers and rebuild helper tables in one transaction."""
    validate_offers(offers)
    skills = load_skill_candidates() if skills is None else list(skills)
    schema_sql = schema_path.read_text(encoding="utf-8")

    with engine.begin() as connection:
        connection.execute(text(schema_sql))
        removed = 0
        if excluded_job_ids:
            removed = connection.execute(
                text("DELETE FROM public.job_offers WHERE job_id = ANY(:excluded_ids)"),
                {"excluded_ids": list(excluded_job_ids)},
            ).rowcount
        offers.to_sql(
            name="job_offers",
            con=connection,
            schema="public",
            if_exists="append",
            index=False,
            chunksize=100,
            method=_upsert_method,
        )
        contract_rows = _refresh_contract_types(connection)
        skill_rows = _refresh_offer_skills(connection, skills)
        in_database = connection.execute(
            text("SELECT COUNT(*) FROM public.job_offers")
        ).scalar_one()

    return LoadResult(
        offers_saved=len(offers),
        offers_removed=removed,
        offers_in_database=in_database,
        contract_rows=contract_rows,
        skill_rows=skill_rows,
    )
