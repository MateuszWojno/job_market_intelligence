import pytest

from nfj.experience_parser import parse_seniority
from nfj.parsers import parse_experience

# Shape of the page text: title, company, header fields, then the offer sections.
OFFER_PAGE = """Data Platform Architect
ACME
Kategoria: Data
{level}
100% współpraca zdalna
Warszawa
Oferta ważna do: 08.01.2027
Obowiązkowe
SQL
Opis wymagań
You will mentor junior engineers.
Junior
"""


@pytest.mark.parametrize(
    ("level_line", "expected"),
    [
        ("Senior", "Senior"),
        ("Junior", "Junior"),
        ("Trainee", "Junior"),
        ("Mid, Senior", "Senior"),
        ("Junior / Mid", "Mid"),
        ("Senior, Expert", "Expert"),
    ],
)
def test_parse_seniority_reads_the_header_line(level_line, expected):
    assert parse_seniority(OFFER_PAGE.format(level=level_line)) == expected


def test_parse_seniority_ignores_levels_below_the_header():
    # "junior" appears in the requirements, but the header shows no level.
    assert parse_seniority(OFFER_PAGE.format(level="Hybrydowo")) is None


def test_parse_seniority_ignores_levels_inside_longer_lines():
    page = "Junior Data Engineer\nKategoria: Data\nObowiązkowe\nSQL"

    assert parse_seniority(page) is None


@pytest.mark.parametrize("text", [None, ""])
def test_parse_seniority_without_text(text):
    assert parse_seniority(text) is None


@pytest.mark.parametrize(
    ("text", "expected_level"),
    [
        ("Junior Python Developer", "Junior"),
        ("Mid Java Engineer", "Mid"),
        ("Senior Data Engineer", "Senior"),
        ("Expert Cloud Architect", "Expert"),
        ("SENIOR backend developer", "Senior"),
    ],
)
def test_parse_experience_levels(text, expected_level):
    level, _ = parse_experience(text)

    assert level == expected_level


@pytest.mark.parametrize(
    ("text", "expected_years"),
    [
        ("Wymagane 3-5 lat doświadczenia", 3),
        ("At least 4 to 6 years of experience", 4),
        ("Minimum 5 years of experience", 5),
        ("Min. 2 lata doświadczenia", 2),
        ("3-letnie doświadczenie komercyjne", 3),
    ],
)
def test_parse_experience_minimum_years(text, expected_years):
    _, years = parse_experience(text)

    assert years == expected_years


@pytest.mark.parametrize("text", [None, "", "Experience is welcome"])
def test_parse_experience_returns_empty_result_without_match(text):
    assert parse_experience(text) == (None, None)


def test_parse_experience_returns_level_and_years_together():
    assert parse_experience("Senior role requiring 5+ years") == ("Senior", 5)
