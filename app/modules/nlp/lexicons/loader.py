from pathlib import Path
from typing import Set

_LEXICON_DIR = Path(__file__).parent


def _load_lexicon_file(filename: str) -> Set[str]:
    filepath = _LEXICON_DIR / filename
    if not filepath.exists():
        return set()
    words = set()
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            cleaned = line.strip().lower()
            if cleaned and not cleaned.startswith("#"):
                words.add(cleaned)
    return words


class LexiconRegistry:
    """
    Cache and provide access to academic lexicons.
    """
    _hedges: Set[str] = set()
    _boosters: Set[str] = set()
    _reporting_verbs: Set[str] = set()

    @classmethod
    def get_hedges(cls) -> Set[str]:
        if not cls._hedges:
            cls._hedges = _load_lexicon_file("hedges.txt")
        return cls._hedges

    @classmethod
    def get_boosters(cls) -> Set[str]:
        if not cls._boosters:
            cls._boosters = _load_lexicon_file("boosters.txt")
        return cls._boosters

    @classmethod
    def get_reporting_verbs(cls) -> Set[str]:
        if not cls._reporting_verbs:
            cls._reporting_verbs = _load_lexicon_file("reporting_verbs.txt")
        return cls._reporting_verbs
