import re

from .models import ExperienceLevel

# Seniority levels from lowest to highest, as NFJ shows them in the offer header.
LEVEL_ORDER: list[ExperienceLevel] = ["Junior", "Mid", "Senior", "Expert"]
LEVEL_WORDS: dict[str, ExperienceLevel] = {
    "trainee": "Junior",
    "intern": "Junior",
    "junior": "Junior",
    "mid": "Mid",
    "regular": "Mid",
    "senior": "Senior",
    "expert": "Expert",
}
# Headings of the first offer sections; the header with the level comes before them.
HEADER_END = re.compile(
    r"^[ \t]*(?:Obowiązkowe|Mile widziane|Opis wymagań|Opis oferty|Zakres obowiązków|"
    r"Szczegóły oferty|Must have|Nice to have|Requirements)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
LEVEL_LINE = re.compile(
    r"^[ \t]*(?:{words})(?:[ \t]*[,/|][ \t]*(?:{words}))*[ \t]*$".format(
        words="|".join(LEVEL_WORDS)
    ),
    re.IGNORECASE | re.MULTILINE,
)


def parse_seniority(main_text: str | None) -> ExperienceLevel | None:
    """Return the level from the offer header line, such as 'Junior' or 'Mid, Senior'.

    Only the header above the first section is searched, so words like "junior"
    in the description do not count. When the header lists several levels, the
    highest one is returned, because the salary range reaches up to it.
    """
    if not main_text:
        return None
    header_end = HEADER_END.search(main_text)
    header = main_text[: header_end.start()] if header_end else main_text
    match = LEVEL_LINE.search(header)
    if not match:
        return None
    words = re.findall(r"[a-z]+", match.group(0).lower())
    return max((LEVEL_WORDS[word] for word in words), key=LEVEL_ORDER.index)


def parse_experience(text: str | None) -> tuple[ExperienceLevel | None, int | None]:
    """Return the first seniority word and the minimum years of experience found.

    The scraper uses only the years, read from the requirements section. Use
    ``parse_seniority`` for the level, because this function searches the whole
    text and takes "junior" from a sentence such as "mentor junior engineers".
    """
    if not text:
        return None, None

    experience: ExperienceLevel | None = None
    experience_years_min: int | None = None

    levels: list[ExperienceLevel] = ["Junior", "Mid", "Senior", "Expert"]

    for level in levels:
        if re.search(rf"\b{level}\b", text, re.IGNORECASE):
            experience = level
            break

    range_patterns = [r"(\d+)\s*[–-]\s*(\d+)\s*(?:lat|lata|years?)", r"(\d+)\s*to\s*(\d+)\s*years?"]

    for pattern in range_patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            experience_years_min = int(match.group(1))
            break

    if experience_years_min is None:
        patterns = [
            r"(?:min(?:imum)?\.?\s*)?(\d+)\+?\s*(?:lat|lata|rok|roku)",
            r"(?:min(?:imum)?\.?\s*)?(\d+)\+?\s*years?",
            r"(?:min(?:imum)?\.?\s*)?(\d+)[-\s]*(?:letnie|letnia|letnim|letni)\s+doświadczenie",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)

            if match:
                experience_years_min = int(match.group(1))
                break

    return experience, experience_years_min
