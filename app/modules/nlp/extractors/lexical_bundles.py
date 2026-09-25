import re
from collections import Counter

from app.modules.nlp.schemas.article_features import LexicalBundleItem, LexicalItem

_WORD_REGEX = re.compile(r"\b[a-zA-Z]+(?:-[a-zA-Z]+)?\b")

# Stopwords cơ bản để lọc các từ vựng lẻ (không mang nhiều ý nghĩa phong cách khi đứng một mình)
_COMMON_STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "but",
    "if",
    "then",
    "of",
    "to",
    "in",
    "on",
    "at",
    "by",
    "for",
    "with",
    "about",
    "against",
    "between",
    "into",
    "through",
    "during",
    "before",
    "after",
    "above",
    "below",
    "from",
    "up",
    "down",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "have",
    "has",
    "had",
    "do",
    "does",
    "did",
    "this",
    "that",
    "these",
    "those",
}


def extract_lexical_items(text: str, top_n: int = 10) -> list[LexicalItem]:
    """
    Trích xuất top từ vựng kèm tần suất trên 10,000 từ.
    """
    tokens = [t.lower() for t in _WORD_REGEX.findall(text)]
    total_tokens = len(tokens)
    if total_tokens == 0:
        return []

    # Lọc stopwords
    filtered = [t for t in tokens if t not in _COMMON_STOPWORDS and len(t) > 2]
    counts = Counter(filtered).most_common(top_n)

    result = []
    factor = 10000.0 / total_tokens
    for lemma, count in counts:
        result.append(LexicalItem(lemma=lemma, freq=count, per_10k=round(count * factor, 2)))
    return result


def extract_lexical_bundles(
    sentences: list[str], min_n: int = 3, max_n: int = 6, min_count: int = 2
) -> list[LexicalBundleItem]:
    """
    Trích xuất các cụm n-gram học thuật từ 3-gram đến 6-gram trong danh sách câu.
    """
    bundle_counts: Counter[str] = Counter()

    for s in sentences:
        words = [w.lower() for w in _WORD_REGEX.findall(s)]
        num_words = len(words)
        for n in range(min_n, min_n + 1 if min_n == max_n else max_n + 1):
            if num_words >= n:
                for i in range(num_words - n + 1):
                    ngram = " ".join(words[i : i + n])
                    bundle_counts[ngram] += 1

    bundles = []
    # Sắp xếp theo số lần xuất hiện giảm dần
    for bundle, count in bundle_counts.most_common(20):
        if count >= min_count or min_count == 1:
            bundles.append(LexicalBundleItem(bundle=bundle, count=count))

    return bundles
