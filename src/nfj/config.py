import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Created on first write by storage.atomic_csv, not at import time.
DATA_DIR = PROJECT_ROOT / "data" / "raw"

URLS_PATH = DATA_DIR / "nofluff_it_urls.csv"
OUTPUT_PATH = DATA_DIR / "nofluff_it_jobs.csv"
ERROR_PATH = DATA_DIR / "nofluff_scraping_errors.csv"

DEFAULT_DELAY = 1.0
CHECKPOINT_EVERY = 25

CATEGORIES: list[str] = list(
    json.loads((PROJECT_ROOT / "config" / "it_categories.json").read_text(encoding="utf-8"))
)
