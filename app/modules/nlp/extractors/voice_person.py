import re

from app.modules.nlp.extractors.spacy_manager import SpacyManager

# ── Heuristic Fallback Patterns ──────────────────────────────────────────
_PASSIVE_PATTERN = re.compile(
    r"\b(am|is|are|was|were|been|being|be)\b\s+([a-z]+ly\s+)?([a-z]+ed|shown|found|seen|given|made|done|built|chosen|written|known|drawn|taken|held|set|put)\b",
    re.IGNORECASE,
)

_WE_SUBJECT_PATTERN = re.compile(
    r"(^|[\.\,\;\:\!\?]\s*|\b(and|but|however|furthermore|moreover|specifically|here)\s*,?\s*)\b(we|our team|the authors)\b\s+([a-z]+ly\s+)?([a-z]+)",
    re.IGNORECASE,
)

_IMPERSONAL_PATTERN = re.compile(
    r"\bit\s+(is|was|has\s+been|seems|appears)\s+([a-z]+ly\s+)?(argued|assumed|believed|demonstrated|evident|found|known|noted|observed|reported|seen|shown|suggested)\s+that\b",
    re.IGNORECASE,
)


def _analyze_sentence_spacy(doc) -> tuple[bool, bool, bool]:
    """
    Phân tích một câu bằng spaCy Dependency Parsing:
    - is_we: Tìm nsubj/csubj có lemma là 'we' hoặc đại từ nhân xưng 'we'
    - is_passive: Tìm thẻ auxpass/nsubjpass trong dependency tree
    - is_impersonal: Tìm dummy expletive (expl) 'it' đi kèm mệnh đề that/ccomp
    """
    is_we = False
    is_passive = False
    is_impersonal = False

    for token in doc:
        dep = token.dep_.lower()
        token_lower = token.text.lower()

        # 1. We-subject via dependency parsing (nsubj/csubj là 'we')
        if dep in ("nsubj", "csubj") and token_lower in ("we", "our"):
            is_we = True

        # 2. Passive voice via dependency parsing (auxpass / nsubjpass)
        if dep in ("auxpass", "aux:pass", "nsubjpass", "nsubj:pass"):
            is_passive = True
        elif dep == "agent" and token.head.tag_ in ("VBN", "VBD"):
            is_passive = True

        # 3. Impersonal construction (expl: expletive 'it' or dummy subject 'it' with clausal complement)
        if token_lower == "it":
            if dep == "expl":
                is_impersonal = True
            elif dep in ("nsubj", "nsubjpass", "nsubj:pass"):
                # Kiểm tra clausal complement (ccomp/advcl) hoặc liên từ 'that' của head hoặc complement
                head = token.head
                head_children = list(head.children)
                has_clause = any(
                    c.dep_.lower() in ("ccomp", "advcl", "csubj") for c in head_children
                )
                has_that = any(c.text.lower() == "that" for c in head_children)

                # Trường hợp "It is [adjective] that ...": predicate adjective chứa ccomp
                for c in head_children:
                    if c.dep_.lower() in ("acomp", "attr", "oprd"):
                        for sub_c in c.children:
                            if (
                                sub_c.dep_.lower() in ("ccomp", "advcl")
                                or sub_c.text.lower() == "that"
                            ):
                                has_clause = True

                if has_clause or has_that:
                    is_impersonal = True
                elif head.lemma_ in ("seem", "appear", "remain", "follow"):
                    is_impersonal = True

    return is_we, is_passive, is_impersonal


def analyze_voice_and_person(sentences: list[str]) -> dict[str, float]:
    """
    Phân tích tỷ lệ:
    - we_subject_share
    - passive_share
    - active_share
    - impersonal_share
    Sử dụng spaCy Dependency Parsing làm công cụ chính, có fallback về Linguistic Rules.
    """
    total = len(sentences)
    if total == 0:
        return {
            "we_subject_share": 0.0,
            "passive_share": 0.0,
            "active_share": 0.0,
            "impersonal_share": 0.0,
        }

    nlp = SpacyManager.get_nlp()
    use_spacy = nlp is not None and "parser" in nlp.pipe_names

    we_count = 0
    passive_count = 0
    impersonal_count = 0

    if use_spacy:
        # Xử lý hàng loạt câu bằng nlp.pipe để đạt hiệu năng tối đa
        docs = list(nlp.pipe(sentences))
        for doc in docs:
            is_we, is_passive, is_impersonal = _analyze_sentence_spacy(doc)

            # Kết hợp thêm pattern nếu dependency tree chưa bắt hết các trường hợp liên từ
            if not is_we and _WE_SUBJECT_PATTERN.search(doc.text):
                is_we = True
            if not is_passive and _PASSIVE_PATTERN.search(doc.text):
                is_passive = True
            if not is_impersonal and _IMPERSONAL_PATTERN.search(doc.text):
                is_impersonal = True

            if is_we:
                we_count += 1
            if is_passive:
                passive_count += 1
            if is_impersonal:
                impersonal_count += 1
    else:
        # Fallback về Regex Heuristics
        for s in sentences:
            text = s.strip()
            if _WE_SUBJECT_PATTERN.search(text):
                we_count += 1
            if _PASSIVE_PATTERN.search(text):
                passive_count += 1
            if _IMPERSONAL_PATTERN.search(text):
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
