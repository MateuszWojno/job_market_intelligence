import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException

from .config import CHECKPOINT_EVERY, DEFAULT_DELAY, ERROR_PATH, OUTPUT_PATH, URLS_PATH
from .driver import create_driver
from .job_scraper import InvalidJobPageError, scrape_job
from .storage import load_existing_results, load_urls, save_errors, save_results

logger = logging.getLogger(__name__)


def _is_driver_session_error(error: WebDriverException) -> bool:
    """Return True when ChromeDriver can no longer use its browser session."""
    if isinstance(error, InvalidSessionIdException):
        return True
    message = str(error).casefold()
    return "invalid session id" in message or "session deleted" in message


def scrape_jobs(
    urls_path: Path = URLS_PATH,
    output_path: Path = OUTPUT_PATH,
    error_path: Path = ERROR_PATH,
    max_jobs: int | None = None,
    delay: float = DEFAULT_DELAY,
    checkpoint_every: int = CHECKPOINT_EVERY,
    headless: bool = False,
    max_consecutive_page_errors: int = 5,
) -> pd.DataFrame:
    """Scrape job URLs incrementally and persist checkpoints and errors."""
    urls = load_urls(urls_path)
    if max_jobs is not None:
        urls = urls[:max_jobs]
    logger.info("URLs to check: %d", len(urls))
    results, scraped_urls = load_existing_results(output_path)
    logger.info("Already scraped: %d", len(scraped_urls))
    driver = create_driver(headless=headless)
    errors: list[dict[str, str]] = []
    processed = 0
    consecutive_page_errors = 0

    try:
        for index, url in enumerate(urls, start=1):
            if url in scraped_urls:
                continue
            logger.info("Scraping job %d/%d: %s", index, len(urls), url)
            try:
                job = scrape_job(driver=driver, url=url, delay=delay)
                results.append(job)
                scraped_urls.add(url)
                processed += 1
                consecutive_page_errors = 0
                logger.info(
                    "Scraped job: %s | company=%s | category=%s",
                    job.get("title"),
                    job.get("company"),
                    job.get("category"),
                )
            except InvalidJobPageError as error:
                consecutive_page_errors += 1
                logger.warning("Invalid job page: %s", error)
                errors.append(_error_record(url, error))
                if consecutive_page_errors >= max_consecutive_page_errors:
                    logger.error(
                        "Too many invalid NFJ pages in a row. "
                        "Stopping the scraper to protect data quality."
                    )
                    break
            except (InvalidSessionIdException, WebDriverException) as error:
                if not _is_driver_session_error(error):
                    consecutive_page_errors = 0
                    logger.exception("Failed to scrape job: %s", url)
                    errors.append(_error_record(url, error))
                    continue

                logger.warning(
                    "Chrome session ended while scraping %s. "
                    "Restarting the browser and retrying once.",
                    url,
                )
                try:
                    driver.quit()
                except WebDriverException:
                    pass
                driver = create_driver(headless=headless)
                try:
                    job = scrape_job(driver=driver, url=url, delay=delay)
                    results.append(job)
                    scraped_urls.add(url)
                    processed += 1
                    consecutive_page_errors = 0
                    logger.info("Scraped job after browser restart: %s", job.get("title"))
                except Exception as retry_error:
                    consecutive_page_errors = 0
                    logger.exception("Retry failed after browser restart: %s", url)
                    errors.append(_error_record(url, retry_error))
            except Exception as error:
                consecutive_page_errors = 0
                logger.exception("Failed to scrape job: %s", url)
                errors.append(_error_record(url, error))

            if processed > 0 and processed % checkpoint_every == 0:
                df_checkpoint = save_results(results, output_path)
                save_errors(errors, error_path)
                logger.info("Checkpoint saved: %d jobs", len(df_checkpoint))
    finally:
        df_final = save_results(results, output_path)
        save_errors(errors, error_path)
        try:
            driver.quit()
        except WebDriverException:
            logger.warning("Chrome session was already closed during cleanup.")

    logger.info(
        "Scraping completed: total=%d | new=%d | errors=%d | output=%s",
        len(df_final),
        processed,
        len(errors),
        output_path,
    )
    return df_final


def _error_record(url: str, error: BaseException) -> dict[str, str]:
    return {
        "url": url,
        "error": str(error),
        "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
