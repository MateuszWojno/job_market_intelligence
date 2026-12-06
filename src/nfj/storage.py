import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config import ERROR_PATH, OUTPUT_PATH, URLS_PATH


def load_urls(urls_path: Path = URLS_PATH) -> list[str]:
    """Return unique, stripped URLs from the URL CSV."""
    if not urls_path.exists():
        raise FileNotFoundError(
            f"URL file not found:\n{urls_path}\n\nRun collect_job_urls() first."
        )

    df = pd.read_csv(urls_path)

    if "url" not in df.columns:
        raise ValueError("The CSV file must contain a 'url' column.")

    df = df.dropna(subset=["url"])

    df["url"] = df["url"].astype(str).str.strip()

    df = df.drop_duplicates(subset=["url"])

    return df["url"].tolist()


def load_existing_results(output_path: Path = OUTPUT_PATH) -> tuple[list[dict[str, Any]], set[str]]:
    """Return saved records and the set of already scraped URLs."""
    if not output_path.exists():
        return [], set()

    df = pd.read_csv(output_path)

    if "url" not in df.columns:
        return [], set()

    df = df.drop_duplicates(subset=["url"])

    records = df.to_dict("records")

    scraped_urls = set(df["url"].dropna().tolist())

    return records, scraped_urls


def atomic_csv(df: pd.DataFrame, output_path: str | Path) -> None:
    """Replace a CSV only after its complete contents have been written."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            dir=output_path.parent,
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            df.to_csv(handle, index=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, output_path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def save_results(results: list[dict[str, Any]], output_path: Path = OUTPUT_PATH) -> pd.DataFrame:
    """Save records atomically, keeping the latest record per URL."""
    df = pd.DataFrame(results)

    if not df.empty and "url" in df.columns:
        df = df.drop_duplicates(subset=["url"], keep="last")

    atomic_csv(df, output_path)

    return df


def save_errors(errors: list[dict[str, str]], error_path: Path = ERROR_PATH) -> None:
    if not errors:
        return

    df_errors = pd.DataFrame(errors)

    atomic_csv(df_errors, error_path)


def error_record(url: str, error: BaseException) -> dict[str, str]:
    """Describe one failed URL for the scraping-errors CSV."""
    return {
        "url": url,
        "error": str(error),
        "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
