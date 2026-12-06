"""Extract the hiring company and its profile fields from an offer page."""

import json
import logging
import re
from typing import Any

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from .models import CompanyInfo
from .utils import clean_text, get_text

logger = logging.getLogger(__name__)

# Normalized labels that NFJ shows near the company name but which are not companies.
BLOCKED_CANDIDATES = {
    "junior",
    "mid",
    "senior",
    "expert",
    "remote",
    "hybrid",
    "onsite",
    "zdalnie",
    "hybrydowo",
    "stacjonarnie",
    "data",
    "backend",
    "frontend",
    "fullstack",
    "devops",
    "security",
    "testing",
    "zobaczprofilfirmy",
    "zobaczprofilpracodawcy",
    "viewcompanyprofile",
    "companyprofile",
    "ofirmie",
    "aboutcompany",
    "aplikuj",
    "apply",
}
BLOCKED_PREFIXES = (
    "kategoria",
    "category",
    "lokalizacja",
    "lokalizacje",
    "location",
    "oferta ważna do",
)
COMPANY_SELECTORS = ["[data-testid='company-name']", "a[href*='/company/']"]
COMPANY_SECTION_PATTERNS = [
    r"(?:^|\n)O firmie\s*\n\s*([^\n]+)",
    (
        r"(?:^|\n)O firmie\s+(.+?)"
        r"(?=\s+Utworzona w:|\s+Wielkość firmy:|\s+Siedziba:|\s+Lokalizacje:|\n|\Z)"
    ),
]


def _normalize(value: str | None) -> str:
    """Lower-case and keep only letters and digits, for label comparisons."""
    if not value:
        return ""
    return re.sub(r"[^a-z0-9ąćęłńóśźż]+", "", (clean_text(value) or "").casefold())


def _is_company_candidate(value: str | None, normalized_title: str) -> bool:
    """Reject empty values, the job title, UI labels and salary ranges."""
    if not value:
        return False
    value = clean_text(value) or ""
    normalized = _normalize(value)
    if not normalized or normalized == normalized_title or normalized in BLOCKED_CANDIDATES:
        return False
    if value.casefold().startswith(BLOCKED_PREFIXES):
        return False
    return not re.search(r"\d[\d\s.]*\s*[–-]\s*\d", value)


def _company_from_dom(driver: WebDriver, normalized_title: str) -> str | None:
    for selector in COMPANY_SELECTORS:
        try:
            for element in driver.find_elements(By.CSS_SELECTOR, selector):
                candidate = clean_text(element.text)
                if _is_company_candidate(candidate, normalized_title):
                    return candidate
        except WebDriverException as error:
            logger.debug("Company selector %r failed: %s", selector, error)
    return None


def _hiring_organization_name(obj: Any, normalized_title: str) -> str | None:
    """Search JSON-LD recursively for hiringOrganization.name."""
    if isinstance(obj, dict):
        organization = obj.get("hiringOrganization")
        if isinstance(organization, dict):
            name = organization.get("name")
            if _is_company_candidate(name, normalized_title):
                return clean_text(name)
        children = obj.values()
    elif isinstance(obj, list):
        children = obj
    else:
        return None
    for child in children:
        result = _hiring_organization_name(child, normalized_title)
        if result:
            return result
    return None


def _company_from_json_ld(driver: WebDriver, normalized_title: str) -> str | None:
    try:
        scripts = driver.find_elements(By.CSS_SELECTOR, "script[type='application/ld+json']")
        for script in scripts:
            raw_json = script.get_attribute("innerHTML")
            if not raw_json:
                continue
            try:
                data = json.loads(raw_json)
            except json.JSONDecodeError as error:
                logger.debug("Skipping invalid JSON-LD block: %s", error)
                continue
            company = _hiring_organization_name(data, normalized_title)
            if company:
                return company
    except WebDriverException as error:
        logger.debug("JSON-LD scripts unavailable: %s", error)
    return None


def _company_from_header(body_text: str, normalized_title: str) -> str | None:
    """Take the first valid line shown under the job title, before the category label."""
    lines = [line for line in (clean_text(raw) for raw in body_text.splitlines()) if line]
    title_indexes = [i for i, line in enumerate(lines) if _normalize(line) == normalized_title]
    for title_index in title_indexes:
        for candidate in lines[title_index + 1 : title_index + 10]:
            if candidate.casefold().startswith(("kategoria", "category")):
                break
            if _is_company_candidate(candidate, normalized_title):
                return candidate
    return None


def _company_from_section(body_text: str, normalized_title: str) -> str | None:
    for pattern in COMPANY_SECTION_PATTERNS:
        match = re.search(pattern, body_text, re.IGNORECASE)
        if match:
            candidate = clean_text(match.group(1))
            if _is_company_candidate(candidate, normalized_title):
                return candidate
    return None


def _labelled_value(body_text: str, label: str, value_pattern: str = r"[^\n]+") -> str | None:
    """Return the value after a 'Label:' line start, e.g. 'Wielkość firmy: 100+'."""
    match = re.search(rf"(?:^|\n){label}:\s*({value_pattern})", body_text, re.IGNORECASE)
    return clean_text(match.group(1)) if match else None


def extract_company_info(driver: WebDriver, body_text: str) -> CompanyInfo:
    """Find the company name (DOM, JSON-LD, page header, 'O firmie') and profile fields."""
    normalized_title = _normalize(get_text(driver, ["h1", "[data-testid='job-title']"]))

    company = _company_from_dom(driver, normalized_title) or _company_from_json_ld(
        driver, normalized_title
    )
    if not company and body_text:
        company = _company_from_header(body_text, normalized_title)
    if not company:
        company = _company_from_section(body_text, normalized_title)

    founded = _labelled_value(body_text, "Utworzona w", r"\d{4}")
    return {
        "company": company,
        "company_size": _labelled_value(body_text, "Wielkość firmy"),
        "company_founded": int(founded) if founded else None,
        "company_locations": _labelled_value(body_text, "Lokalizacje")
        or _labelled_value(body_text, "Siedziba"),
    }
