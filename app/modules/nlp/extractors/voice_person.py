import re
from typing import Dict, List

# Các mẫu regex nhận diện cấu trúc bị động tiếng Anh học thuật:
# be + (adverb)? + past participle (V-ed hoặc bất quy tắc)
_PASSIVE_PATTERN = re.compile(
    r"\b(am|is|are|was|were|been|being|be)\b\s+([a-z]+ly\s+)?([a-z]+ed|shown|found|seen|given|made|done|built|chosen|written|known|drawn|taken|held|set|put)\b",
    re.IGNORECASE
)

# Mẫu câu chủ ngữ "We" (ở đầu câu hoặc sau liên từ/trạng từ)
_WE_SUBJECT_PATTERN = re.compile(
    r"(^|[\.\,\;\:\!\?]\s*|\b(and|but|however|furthermore|moreover|specifically|here)\s*,?\s*)\b(we|our team|the authors)\b\s+([a-z]+ly\s+)?([a-z]+)",
    re.IGNORECASE
)

# Mẫu câu vô nhân xưng (Impersonal constructions: It is/has been shown that...)
_IMPERSONAL_PATTERN = re.compile(
    r"\bit\s+(is|was|has\s+been|seems|appears)\s+([a-z]+ly\s+)?(argued|assumed|believed|demonstrated|evident|found|known|noted|observed|reported|seen|shown|suggested)\s+that\b",
    re.IGNORECASE
)


def analyze_voice_and_person(sentences: List[str]) -> Dict[str, float]:
    """
    Phân tích tỷ lệ:
    - we_subject_share
    - passive_share
    - active_share
    - impersonal_share
    """
    total = len(sentences)
    if total == 0:
        return {
            "we_subject_share": 0.0,
            "passive_share": 0.0,
            "active_share": 0.0,
            "impersonal_share": 0.0,
        }

    we_count = 0
    passive_count = 0
    impersonal_count = 0

    for s in sentences:
        text = s.strip()
        is_we = bool(_WE_SUBJECT_PATTERN.search(text))
        is_passive = bool(_PASSIVE_PATTERN.search(text))
        is_impersonal = bool(_IMPERSONAL_PATTERN.search(text))

        if is_we:
            we_count += 1
        if is_passive:
            passive_count += 1
        if is_impersonal:
            impersonal_count += 1

    passive_share = round(passive_count / total, 3)
    active_share = round(max(0.0, 1.0 - passive_share), 3)
    we_subject_share = round(we_count / total, 3)
    impersonal_share = round(impersonal_count / total, 3)

    return {
        "we_subject_share": we_subject_share,
        "passive_share": passive_share,
        "active_share": active_share,
        "impersonal_share": impersonal_share,
    }
