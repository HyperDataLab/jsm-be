import re

from app.modules.nlp.schemas.article_features import RhetoricalMoveItem
from app.modules.nlp.schemas.normalized_article import SectionType, Sentence

# Heuristic patterns for Section: INTRO
_INTRO_PATTERNS: list[tuple[str, re.Pattern]] = [
    (
        "CONTRIBUTION",
        re.compile(
            r"\b(contributions?\s+(are|is)|specifically|threefold|firstly|first,\s+we|second,\s+we|third,\s+we)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OBJECTIVE",
        re.compile(
            r"\b(in this paper,?\s+we|this (study|paper|work) (aims|proposes|introduces|presents)|we (propose|introduce|present|develop))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "RESEARCH_GAP",
        re.compile(
            r"\b(however|although|despite|fail to|fails to|lack of|poorly understood|remains? (unclear|challenging|open)|limitation|bottleneck)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "BACKGROUND",
        re.compile(
            r"\b(increasingly|widely|essential for|has become|have achieved|in recent years|traditionally|standard practice)\b",
            re.IGNORECASE,
        ),
    ),
]

# Heuristic patterns for Section: DISC
_DISC_PATTERNS: list[tuple[str, re.Pattern]] = [
    (
        "LIMITATION",
        re.compile(
            r"\b(threats?\s+to\s+validity|nevertheless|limitations?|bias(ed)?|restricted to|caution|future work)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "COMPARISON",
        re.compile(
            r"\b(compared (with|to)|in contrast to|outperforms?|consistent with|better than|superior to)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "INTERPRETATION",
        re.compile(
            r"\b(this (finding|result) (clearly|strongly)?\s*(suggests|indicates|implies)|can be explained|suggests that)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "RESULT",
        re.compile(
            r"\b(results? (show|demonstrate|reveal|indicate)|we observed|achieves?|showed that|empirical results)\b",
            re.IGNORECASE,
        ),
    ),
]


def classify_rhetorical_moves(
    sentences: list[Sentence], section_type: SectionType
) -> list[RhetoricalMoveItem]:
    """
    Phân loại Rhetorical Move cho từng câu trong section.
    Hỗ trợ rule-based heuristics có độ chính xác cao và sẵn sàng tích hợp SciBERT/DeBERTa inference.
    """
    items = []

    patterns = []
    if section_type in (SectionType.INTRO, SectionType.ABS, SectionType.BG):
        patterns = _INTRO_PATTERNS
        default_move = "BACKGROUND"
    elif section_type in (SectionType.DISC, SectionType.RESULT):
        patterns = _DISC_PATTERNS
        default_move = "RESULT"
    else:
        default_move = "GENERAL_STATEMENT"

    for s in sentences:
        matched_move = None
        for move_name, pattern in patterns:
            if pattern.search(s.text):
                matched_move = move_name
                break

        if not matched_move:
            matched_move = default_move

        items.append(
            RhetoricalMoveItem(
                sentence_id=s.sentence_id,
                move=matched_move,
                confidence=0.90 if matched_move != default_move else 0.70,
            )
        )

    return items
