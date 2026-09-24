import re
from typing import Dict, List, Tuple
from app.modules.nlp.lexicons.loader import LexiconRegistry

_WORD_REGEX = re.compile(r"\b[a-zA-Z]+(?:-[a-zA-Z]+)?\b")


def analyze_stance(text: str, total_words: int) -> Dict[str, float]:
    """
    Tính toán mật độ:
    - hedge_rate_per_1k: số từ cẩn trọng / 1,000 từ
    - booster_rate_per_1k: số từ khẳng định / 1,000 từ
    - reporting_verb_rate_per_1k: số động từ trích dẫn / 1,000 từ
    """
    if total_words == 0:
        return {
            "hedge_rate_per_1k": 0.0,
            "booster_rate_per_1k": 0.0,
            "reporting_verb_rate_per_1k": 0.0,
            "hedge_count": 0,
            "booster_count": 0,
            "reporting_verb_count": 0,
        }

    hedges = LexiconRegistry.get_hedges()
    boosters = LexiconRegistry.get_boosters()
    reporting_verbs = LexiconRegistry.get_reporting_verbs()

    tokens = [t.lower() for t in _WORD_REGEX.findall(text)]
    actual_words = len(tokens) if total_words is None else total_words
    if actual_words == 0:
        actual_words = 1

    # Đếm từ đơn và cụm 2 từ trong lexicons
    hedge_count = 0
    booster_count = 0
    reporting_verb_count = 0

    text_lower = f" {text.lower()} "

    for h in hedges:
        if " " in h:
            hedge_count += text_lower.count(f" {h} ")
        else:
            hedge_count += sum(1 for t in tokens if t == h)

    for b in boosters:
        if " " in b:
            booster_count += text_lower.count(f" {b} ")
        else:
            booster_count += sum(1 for t in tokens if t == b)

    for rv in reporting_verbs:
        if " " in rv:
            reporting_verb_count += text_lower.count(f" {rv} ")
        else:
            reporting_verb_count += sum(1 for t in tokens if t == rv)

    factor = 1000.0 / actual_words

    return {
        "hedge_rate_per_1k": round(hedge_count * factor, 2),
        "booster_rate_per_1k": round(booster_count * factor, 2),
        "reporting_verb_rate_per_1k": round(reporting_verb_count * factor, 2),
        "hedge_count": hedge_count,
        "booster_count": booster_count,
        "reporting_verb_count": reporting_verb_count,
    }
