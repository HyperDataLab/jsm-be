import re

from app.modules.nlp.extractors.lexical_bundles import (
    extract_lexical_bundles,
    extract_lexical_items,
)
from app.modules.nlp.extractors.rhetorical_classifier import classify_rhetorical_moves
from app.modules.nlp.extractors.sentence_stats import compute_sentence_length_distribution
from app.modules.nlp.extractors.stance_analyzer import analyze_stance
from app.modules.nlp.extractors.voice_person import analyze_voice_and_person
from app.modules.nlp.schemas.article_features import ArticleFeatures, SectionFeatures
from app.modules.nlp.schemas.normalized_article import NormalizedArticle

_WORD_REGEX = re.compile(r"\b[a-zA-Z]+(?:-[a-zA-Z]+)?\b")


class FeatureExtractorService:
    """
    NLP Feature Extractor: biến NormalizedArticle thành ArticleFeatures.
    """

    @classmethod
    def extract_features(cls, article: NormalizedArticle) -> ArticleFeatures:
        sections_features: dict[str, SectionFeatures] = {}

        for section in article.sections:
            sec_type_key = (
                section.type.value if hasattr(section.type, "value") else str(section.type)
            )
            sentences = section.sentences
            raw_texts = [s.text for s in sentences]

            # 1. Tính độ dài câu và phân vị P10..P90
            lengths = []
            total_words = 0
            for s in sentences:
                if s.tokens:
                    w_count = len(s.tokens)
                else:
                    w_count = len(_WORD_REGEX.findall(s.text))
                lengths.append(w_count)
                total_words += w_count

            sentence_length_dist = compute_sentence_length_distribution(lengths)

            # 2. Phân tích Voice & Person
            voice_stats = analyze_voice_and_person(raw_texts)

            # 3. Phân tích Stance (Hedge & Booster rates)
            combined_text = " ".join(raw_texts)
            stance_stats = analyze_stance(combined_text, total_words)

            # 4. Trích xuất Lexical items & Bundles
            lex_items = extract_lexical_items(combined_text, top_n=10)
            bundles = extract_lexical_bundles(raw_texts, min_n=3, max_n=6, min_count=1)

            # 5. Phân loại Rhetorical moves
            moves = classify_rhetorical_moves(sentences, section.type)

            sec_feat = SectionFeatures(
                total_sentences=len(sentences),
                total_words=total_words,
                sentence_length=sentence_length_dist,
                we_subject_share=voice_stats["we_subject_share"],
                passive_share=voice_stats["passive_share"],
                active_share=voice_stats["active_share"],
                impersonal_share=voice_stats["impersonal_share"],
                hedge_rate_per_1k=stance_stats["hedge_rate_per_1k"],
                booster_rate_per_1k=stance_stats["booster_rate_per_1k"],
                reporting_verb_rate_per_1k=stance_stats["reporting_verb_rate_per_1k"],
                lexical_features=lex_items,
                bundles=bundles[:10],
                rhetorical_moves=moves,
            )

            sections_features[sec_type_key] = sec_feat

        return ArticleFeatures(
            article_id=article.article_id,
            doi=article.doi,
            sections=sections_features,
        )
