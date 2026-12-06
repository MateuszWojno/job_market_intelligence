import logging
import re
from collections.abc import Iterable

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

logger = logging.getLogger(__name__)


def clean_text(text: str | None) -> str | None:
    """Collapse whitespace and non-breaking spaces; keep None as None."""
    if text is None:
        return None
    text = text.replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_body_text(driver: WebDriver) -> str:
    """Return the visible page text, or an empty string when the DOM is unavailable."""
    try:
        text = driver.find_element(By.TAG_NAME, "body").text
    except WebDriverException as error:
        logger.warning("Could not read page body: %s", error)
        return ""
    if not text:
        return ""
    return text.replace("\xa0", " ").strip()


def get_main_offer_text(body_text: str) -> str:
    """Cut off the 'similar offers' footer so it does not leak into parsed fields."""
    if not body_text:
        return ""
    markers = [r"ZOBACZ PODOBNE OFERTY", r"PODOBNE OFERTY", r"SIMILAR JOBS"]
    result = body_text
    for marker in markers:
        result = re.split(marker, result, maxsplit=1, flags=re.IGNORECASE)[0]
    return result.strip()


def get_text(driver: WebDriver, selectors: Iterable[str]) -> str | None:
    """Return the first non-empty element text matching any of the CSS selectors."""
    for selector in selectors:
        try:
            # Reading .text can also fail when the page re-renders (stale element).
            for element in driver.find_elements(By.CSS_SELECTOR, selector):
                text = clean_text(element.text)
                if text:
                    return text
        except WebDriverException as error:
            logger.debug("Selector %r failed: %s", selector, error)
    return None


def get_all_text(driver: WebDriver, selectors: Iterable[str]) -> list[str]:
    """Return all non-empty element texts matching the CSS selectors."""
    values: list[str] = []
    for selector in selectors:
        try:
            for element in driver.find_elements(By.CSS_SELECTOR, selector):
                text = clean_text(element.text)
                if text:
                    values.append(text)
        except WebDriverException as error:
            logger.debug("Selector %r failed: %s", selector, error)
    return values


def get_job_id(url: str | None) -> str | None:
    """Return the offer slug that follows '/job/' in an NFJ URL."""
    if not url:
        return None
    return url.rstrip("/").split("/job/")[-1]
