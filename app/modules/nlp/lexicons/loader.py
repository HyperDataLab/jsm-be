from pathlib import Path

_LEXICON_DIR = Path(__file__).parent


def _load_lexicon_file(filename: str) -> set[str]:
    filepath = _LEXICON_DIR / filename
    if not filepath.exists():
        return set()
    words = set()
    with open(filepath, encoding="utf-8") as f:
        for line in f:
            cleaned = line.strip().lower()
            if cleaned and not cleaned.startswith("#"):
                words.add(cleaned)
    return words


class LexiconRegistry:
    """
    Cache and provide access to academic lexicons.
    """

    _hedges: set[str] = set()
    _boosters: set[str] = set()
    _reporting_verbs: set[str] = set()

    @classmethod
    def get_hedges(cls) -> set[str]:
        if not cls._hedges:
            cls._hedges = _load_lexicon_file("hedges.txt")
        return cls._hedges

    @classmethod
    def get_boosters(cls) -> set[str]:
        if not cls._boosters:
            cls._boosters = _load_lexicon_file("boosters.txt")
        return cls._boosters

    @classmethod
    def get_reporting_verbs(cls) -> set[str]:
        if not cls._reporting_verbs:
            cls._reporting_verbs = _load_lexicon_file("reporting_verbs.txt")
        return cls._reporting_verbs
